from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Conversation, ConversationMessage, utcnow
from app.providers.errors import ProviderError
from app.services.gateway import AIGateway
from app.services.knowledge import retrieve
from app.services.text_processing import sources_used_by_answer
from app.services.safety import (
    EMERGENCY_TEXT,
    SMALLTALK_TEXT,
    UNGROUNDED_REFUSAL,
    build_messages,
    demo_answer,
    is_emergency,
    is_smalltalk,
    needs_grounding,
    clean_model_text,
    is_prescribing,
    public_sources,
    with_education_notice,
)
from app.services.settings_store import get_setting

_gateway = AIGateway()


@dataclass
class TurnResult:
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID | None
    content: str
    demo_mode: bool
    provider_name: str | None
    model_name: str | None
    sources: list[dict]
    retrieval_mode: str | None
    retrieval_notice: str | None
    input_tokens: int | None
    output_tokens: int | None
    estimated_cost_usd: float | None
    cost_basis: str | None
    latency_ms: int | None
    used_fallback: bool
    kind: str


async def run_turn(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    message: str,
    conversation_id: uuid.UUID | None,
    channel: str,
    use_rag: bool,
    top_k: int | None,
    document_ids: list[uuid.UUID] | None,
    regenerate: bool = False,
) -> TurnResult:
    text = message.strip()
    if not text:
        raise ValueError("Enter a question.")
    conversation, user_message, history = await _prepare_conversation(
        session,
        user_id=user_id,
        text=text,
        conversation_id=conversation_id,
        channel=channel,
        regenerate=regenerate,
    )
    return await _answer(
        session,
        user_id=user_id,
        conversation=conversation,
        user_message=user_message,
        history=history,
        text=text,
        use_rag=use_rag,
        top_k=top_k,
        document_ids=document_ids,
    )


async def begin_stream(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    message: str,
    conversation_id: uuid.UUID | None,
    use_rag: bool,
    top_k: int | None,
    document_ids: list[uuid.UUID] | None,
    regenerate: bool = False,
) -> dict:
    """Prepare a turn and, when the answer is already determined, return it without a model call."""
    text = message.strip()
    if not text:
        raise ValueError("Enter a question.")
    conversation, user_message, history = await _prepare_conversation(
        session,
        user_id=user_id,
        text=text,
        conversation_id=conversation_id,
        channel="text",
        regenerate=regenerate,
    )
    decision = await _decide(
        session,
        text=text,
        history=history,
        use_rag=use_rag,
        top_k=top_k,
        document_ids=document_ids,
    )
    if decision["kind"] != "llm":
        result = await _store_assistant(session, conversation, user_message, decision, history_text=text)
        return {"stream": False, "result": result}
    return {
        "stream": True,
        "conversation_id": conversation.id,
        "user_message_id": user_message.id,
        "messages": decision["messages"],
        "sources": decision["sources"],
        "retrieval_mode": decision["retrieval_mode"],
        "retrieval_notice": decision["retrieval_notice"],
        "education": bool(decision.get("education")),
        "question": text,
    }


async def stream_model(session: AsyncSession, user_id: uuid.UUID, prepared: dict):
    primary, fallback, privacy = await _gateway.resolve(session, "llm")
    if primary is None:
        decision = {
            "kind": "demo",
            "content": demo_answer(prepared["sources"]),
            "demo_mode": True,
            "provider_name": None,
            "model_name": None,
            "sources": prepared["sources"],
            "retrieval_mode": prepared["retrieval_mode"],
            "retrieval_notice": prepared["retrieval_notice"],
            "input_tokens": None,
            "output_tokens": None,
            "estimated_cost_usd": None,
            "cost_basis": "unavailable",
            "latency_ms": None,
            "used_fallback": False,
        }
        yield {"event": "meta", "data": _meta(decision)}
        yield {"event": "token", "data": {"text": decision["content"]}}
        await _store_from_prepared(session, prepared, decision)
        yield {"event": "done", "data": decision_public(decision, prepared)}
        return

    from app.providers.errors import FallbackNotPermitted
    from app.providers.factory import build_adapter

    adapter = build_adapter(primary)
    provider = primary
    used_fallback = False
    yield {
        "event": "meta",
        "data": {
            "demo_mode": False,
            "provider_name": provider.name,
            "model_name": provider.model,
            "retrieval_mode": prepared["retrieval_mode"],
            "used_fallback": False,
            "conversation_id": str(prepared["conversation_id"]),
        },
    }
    parts: list[str] = []
    usage: dict | None = None
    latency = None
    try:
        emitted = False
        try:
            async for text, chunk_usage, latency in adapter.generate_stream(prepared["messages"]):
                if chunk_usage:
                    usage = chunk_usage
                if text:
                    emitted = True
                    parts.append(text)
                    yield {"event": "token", "data": {"text": text}}
        except Exception as exc:
            if emitted or fallback is None or not getattr(exc, "retryable", False):
                raise
            if not privacy:
                raise FallbackNotPermitted(
                    "The primary provider failed before any text was returned. A fallback provider is configured, "
                    "but administrator policy does not allow switching providers for this workload."
                ) from exc
            await _gateway._log(
                session,
                capability="llm",
                operation="chat_stream",
                provider=primary,
                status="failed",
                error=exc,
                user_id=user_id,
                result=None,
            )
            provider = fallback
            used_fallback = True
            adapter = build_adapter(fallback)
            yield {"event": "meta", "data": {"provider_name": provider.name, "model_name": provider.model, "used_fallback": True, "fallback_from": primary.name, "demo_mode": False}}
            async for text, chunk_usage, latency in adapter.generate_stream(prepared["messages"]):
                if chunk_usage:
                    usage = chunk_usage
                if text:
                    parts.append(text)
                    yield {"event": "token", "data": {"text": text}}
        content = clean_model_text("".join(parts))
        if prepared.get("education"):
            content = with_education_notice(content)
        input_tokens = _usage_int(usage, "prompt_tokens")
        output_tokens = _usage_int(usage, "completion_tokens")
        from app.providers.types import LLMResult

        result = LLMResult(
            text=content,
            model=provider.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency or 0,
        )
        cost, basis = await _gateway._log(
            session,
            capability="llm",
            operation="chat_stream",
            provider=provider,
            status="success",
            error=None,
            user_id=user_id,
            result=result,
            used_fallback=used_fallback,
            fallback_from_name=primary.name if used_fallback else None,
        )
        decision = {
            "kind": "llm",
            "content": content or "The model returned an empty response.",
            "demo_mode": False,
            "provider_name": provider.name,
            "model_name": result.model,
            "sources": prepared["sources"],
            "retrieval_mode": prepared["retrieval_mode"],
            "retrieval_notice": prepared["retrieval_notice"],
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "estimated_cost_usd": cost,
            "cost_basis": basis,
            "latency_ms": latency,
            "used_fallback": used_fallback,
            "question": prepared.get("question") or "",
        }
        _drop_unmatched_sources(decision)
        await _store_from_prepared(session, prepared, decision)
        yield {"event": "done", "data": decision_public(decision, prepared)}
    except Exception as exc:
        message = str(exc)
        yield {"event": "error", "data": {"message": message}}


def decision_public(decision: dict, prepared: dict) -> dict:
    return {
        "conversation_id": str(prepared["conversation_id"]),
        "content": decision["content"],
        "demo_mode": decision["demo_mode"],
        "provider_name": decision["provider_name"],
        "model_name": decision["model_name"],
        "sources": public_sources(decision["sources"]),
        "retrieved_chunk_count": len(decision["sources"]),
        "retrieval_mode": decision["retrieval_mode"],
        "retrieval_notice": decision["retrieval_notice"],
        "input_tokens": decision["input_tokens"],
        "output_tokens": decision["output_tokens"],
        "estimated_cost_usd": decision["estimated_cost_usd"],
        "cost_basis": decision["cost_basis"],
        "latency_ms": decision["latency_ms"],
        "used_fallback": decision["used_fallback"],
    }


def _meta(decision: dict) -> dict:
    return {
        "demo_mode": decision["demo_mode"],
        "provider_name": decision.get("provider_name"),
        "model_name": decision.get("model_name"),
        "retrieval_mode": decision.get("retrieval_mode"),
        "retrieval_notice": decision.get("retrieval_notice"),
        "used_fallback": decision.get("used_fallback", False),
    }


def _usage_int(usage: dict | None, key: str) -> int | None:
    if not usage:
        return None
    value = usage.get(key)
    if value is None and key == "prompt_tokens":
        value = usage.get("input_tokens")
    if value is None and key == "completion_tokens":
        value = usage.get("output_tokens")
    if isinstance(value, int):
        return value
    return None


async def _answer(session, *, user_id, conversation, user_message, history, text, use_rag, top_k, document_ids) -> TurnResult:
    decision = await _decide(
        session,
        text=text,
        history=history,
        use_rag=use_rag,
        top_k=top_k,
        document_ids=document_ids,
    )
    if decision["kind"] == "llm":
        try:
            call = await _gateway.chat(session, user_id, decision["messages"])
        except ProviderError as exc:
            if "No enabled llm" in str(exc):
                decision = _demo_decision(decision)
            else:
                raise
        else:
            result = call.result
            decision.update(
                {
                    "content": with_education_notice(clean_model_text(result.text)) if decision.get("education") else clean_model_text(result.text),
                    "demo_mode": False,
                    "provider_name": call.provider.name,
                    "model_name": result.model,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                    "estimated_cost_usd": call.estimated_cost_usd,
                    "cost_basis": call.cost_basis,
                    "latency_ms": result.latency_ms,
                    "used_fallback": call.used_fallback,
                }
            )
            _drop_unmatched_sources(decision)
    return await _store_assistant(session, conversation, user_message, decision, history_text=text)


def _drop_unmatched_sources(decision: dict) -> None:
    """Hide retrieved excerpts when the written answer does not use them."""
    if decision.get("kind") != "llm":
        return
    matched = sources_used_by_answer(
        decision.get("content") or "",
        decision.get("sources") or [],
        decision.get("question") or "",
    )
    decision["sources"] = matched
    if matched:
        return
    decision["retrieval_notice"] = None
    decision["retrieval_mode"] = None


async def _decide(session, *, text, history, use_rag, top_k, document_ids) -> dict:
    if is_emergency(text):
        return _local_decision("emergency", EMERGENCY_TEXT, "local-safety")
    if is_smalltalk(text):
        return _local_decision("smalltalk", SMALLTALK_TEXT, "local-assistant")
    limit = top_k if top_k is not None else int(await get_setting(session, "top_k", 5) or 5)
    limit = min(max(limit, 1), 10)
    sources: list[dict] = []
    retrieval_mode = None
    notice = None
    if use_rag:
        sources, retrieval_mode, notice = await retrieve(session, text, top_k=limit, document_ids=document_ids)
    education = needs_grounding(text)
    if is_prescribing(text) and not sources:
        decision = _local_decision("refusal", UNGROUNDED_REFUSAL, "local-safety")
        decision["retrieval_mode"] = retrieval_mode
        decision["retrieval_notice"] = notice
        return decision
    primary, _, _ = await _gateway.resolve(session, "llm")
    if primary is None:
        decision = _demo_decision({"sources": sources, "retrieval_mode": retrieval_mode, "retrieval_notice": notice})
        return decision
    messages = build_messages(history, text, sources, retrieval_mode, education=education)
    return {
        "kind": "llm",
        "content": None,
        "demo_mode": False,
        "provider_name": None,
        "model_name": None,
        "sources": sources,
        "retrieval_mode": retrieval_mode,
        "retrieval_notice": notice,
        "education": education,
        "input_tokens": None,
        "output_tokens": None,
        "estimated_cost_usd": None,
        "cost_basis": None,
        "latency_ms": None,
        "used_fallback": False,
        "messages": messages,
        "question": text,
    }


def _local_decision(kind: str, content: str, provider_name: str) -> dict:
    return {
        "kind": kind,
        "content": content,
        "demo_mode": False,
        "provider_name": provider_name,
        "model_name": None,
        "sources": [],
        "retrieval_mode": None,
        "retrieval_notice": None,
        "input_tokens": None,
        "output_tokens": None,
        "estimated_cost_usd": None,
        "cost_basis": None,
        "latency_ms": None,
        "used_fallback": False,
    }


def _demo_decision(base: dict) -> dict:
    sources = base.get("sources") or []
    return {
        "kind": "demo",
        "content": demo_answer(sources),
        "demo_mode": True,
        "provider_name": None,
        "model_name": None,
        "sources": sources,
        "retrieval_mode": base.get("retrieval_mode"),
        "retrieval_notice": base.get("retrieval_notice"),
        "input_tokens": None,
        "output_tokens": None,
        "estimated_cost_usd": None,
        "cost_basis": "unavailable",
        "latency_ms": None,
        "used_fallback": False,
    }


async def _store_assistant(session, conversation, user_message, decision, history_text: str) -> TurnResult:
    assistant = ConversationMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=decision["content"],
        sources=public_sources(decision["sources"]),
        provider_name=decision["provider_name"],
        model_name=decision["model_name"],
        demo_mode=decision["demo_mode"],
        retrieval_mode=decision["retrieval_mode"],
        input_tokens=decision["input_tokens"],
        output_tokens=decision["output_tokens"],
        estimated_cost_usd=decision["estimated_cost_usd"],
        cost_basis=decision["cost_basis"],
        latency_ms=decision["latency_ms"],
        used_fallback=decision["used_fallback"],
    )
    session.add(assistant)
    if conversation.title == "New conversation":
        conversation.title = history_text[:80]
    conversation.updated_at = utcnow()
    await session.flush()
    return TurnResult(
        conversation_id=conversation.id,
        user_message_id=user_message.id,
        assistant_message_id=assistant.id,
        content=decision["content"],
        demo_mode=decision["demo_mode"],
        provider_name=decision["provider_name"],
        model_name=decision["model_name"],
        sources=public_sources(decision["sources"]),
        retrieval_mode=decision["retrieval_mode"],
        retrieval_notice=decision["retrieval_notice"],
        input_tokens=decision["input_tokens"],
        output_tokens=decision["output_tokens"],
        estimated_cost_usd=decision["estimated_cost_usd"],
        cost_basis=decision["cost_basis"],
        latency_ms=decision["latency_ms"],
        used_fallback=decision["used_fallback"],
        kind=decision["kind"],
    )


async def _store_from_prepared(session, prepared: dict, decision: dict) -> None:
    conversation = await session.get(Conversation, prepared["conversation_id"])
    user_message = await session.get(ConversationMessage, prepared["user_message_id"])
    if conversation is None or user_message is None:
        return
    await _store_assistant(session, conversation, user_message, decision, history_text=user_message.content)


async def _prepare_conversation(session, *, user_id, text, conversation_id, channel, regenerate):
    created = conversation_id is None
    if conversation_id:
        conversation = await session.scalar(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(Conversation.id == conversation_id, Conversation.user_id == user_id)
        )
        if conversation is None:
            raise ValueError("That conversation was not found.")
    else:
        conversation = Conversation(user_id=user_id, title="New conversation", channel=channel)
        session.add(conversation)
        await session.flush()
    if regenerate:
        if conversation.messages and conversation.messages[-1].role == "assistant":
            await session.delete(conversation.messages[-1])
            conversation.messages.pop()
        if not conversation.messages or conversation.messages[-1].role != "user":
            raise ValueError("There is no previous question to regenerate.")
        user_message = conversation.messages[-1]
        text = user_message.content
        history = [(item.role, item.content) for item in conversation.messages[:-1]]
        return conversation, user_message, history
    user_message = ConversationMessage(conversation_id=conversation.id, role="user", content=text, sources=[])
    session.add(user_message)
    await session.flush()
    if created:
        history = []
    else:
        history = [(item.role, item.content) for item in conversation.messages if item.id != user_message.id]
    return conversation, user_message, history
