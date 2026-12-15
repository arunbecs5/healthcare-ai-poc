import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import require_roles
from app.core.rate_limit import enforce_rate_limit
from app.db.models import Conversation, User
from app.db.session import get_db, get_session_factory
from app.providers.errors import FallbackNotPermitted, ProviderError
from app.schemas import ChatRequest
from app.services.assistant import TurnResult, begin_stream, run_turn, stream_model
from app.services.settings_store import get_setting

router = APIRouter()


def _turn(result: TurnResult) -> dict:
    return {
        "conversation_id": str(result.conversation_id),
        "message_id": str(result.assistant_message_id) if result.assistant_message_id else None,
        "content": result.content,
        "demo_mode": result.demo_mode,
        "provider_name": result.provider_name,
        "model_name": result.model_name,
        "sources": result.sources,
        "retrieved_chunk_count": len(result.sources),
        "retrieval_mode": result.retrieval_mode,
        "retrieval_notice": result.retrieval_notice,
        "usage": {
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "estimated_cost_usd": result.estimated_cost_usd,
            "cost_basis": result.cost_basis,
            "cost_label": _cost_label(result.cost_basis),
        },
        "latency_ms": result.latency_ms,
        "used_fallback": result.used_fallback,
        "kind": result.kind,
    }


def _cost_label(basis: str | None) -> str:
    if basis == "configured_list_price":
        return "Estimated from the configured list price. This is not an invoice."
    if basis == "configured_list_price_partial":
        return "Partial estimate. A usage metric or list price was missing, so this is not a full price."
    return "Cost unavailable. The provider did not return usage, or no list price is configured."


def _conversation(row: Conversation) -> dict:
    return {
        "id": str(row.id),
        "title": row.title,
        "channel": row.channel,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "messages": [
            {
                "id": str(message.id),
                "role": message.role,
                "content": message.content,
                "sources": message.sources or [],
                "provider_name": message.provider_name,
                "model_name": message.model_name,
                "demo_mode": message.demo_mode,
                "retrieval_mode": message.retrieval_mode,
                "input_tokens": message.input_tokens,
                "output_tokens": message.output_tokens,
                "estimated_cost_usd": float(message.estimated_cost_usd) if message.estimated_cost_usd is not None else None,
                "cost_basis": message.cost_basis,
                "latency_ms": message.latency_ms,
                "used_fallback": message.used_fallback,
                "created_at": message.created_at.isoformat() if message.created_at else None,
            }
            for message in row.messages
        ],
    }


@router.post("/chat")
async def chat(
    body: ChatRequest,
    request: Request,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    await _limit(request, session, user)
    try:
        result = await run_turn(
            session,
            user_id=user.id,
            message=body.message,
            conversation_id=body.conversation_id,
            channel="text",
            use_rag=body.use_rag,
            top_k=body.top_k,
            document_ids=body.document_ids,
            regenerate=body.regenerate,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FallbackNotPermitted as exc:
        await session.commit()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProviderError as exc:
        await session.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    await session.commit()
    return _turn(result)


@router.post("/chat/stream")
async def chat_stream(
    body: ChatRequest,
    request: Request,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    await _limit(request, session, user)
    try:
        prepared = await begin_stream(
            session,
            user_id=user.id,
            message=body.message,
            conversation_id=body.conversation_id,
            use_rag=body.use_rag,
            top_k=body.top_k,
            document_ids=body.document_ids,
            regenerate=body.regenerate,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not prepared["stream"]:
        await session.commit()
        return _turn(prepared["result"])
    await session.commit()

    async def events():
        factory = get_session_factory()
        async with factory() as stream_session:
            try:
                async for event in stream_model(stream_session, user.id, prepared):
                    if await request.is_disconnected():
                        break
                    yield f"event: {event['event']}\ndata: {json.dumps(event['data'])}\n\n"
                await stream_session.commit()
            except FallbackNotPermitted as exc:
                await stream_session.commit()
                yield f"event: error\ndata: {json.dumps({'message': str(exc)})}\n\n"
            except ProviderError as exc:
                await stream_session.commit()
                yield f"event: error\ndata: {json.dumps({'message': str(exc)})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/conversations")
async def list_conversations(
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    rows = (
        await session.scalars(
            select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc()).limit(100)
        )
    ).all()
    return [
        {
            "id": str(row.id),
            "title": row.title,
            "channel": row.channel,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in rows
    ]


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    row = await session.scalar(
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation was not found.")
    return _conversation(row)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    row = await session.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation was not found.")
    await session.delete(row)
    await session.commit()
    return {"ok": True}


async def _limit(request: Request, session: AsyncSession, user: User) -> None:
    raw = await get_setting(session, "requests_per_minute", 60)
    try:
        limit = int(raw or 60)
    except (TypeError, ValueError):
        limit = 60
    await enforce_rate_limit(request, str(user.id), limit)
