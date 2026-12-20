"""AI Patient Simulation sessions. The hosted model answers as the patient."""

from __future__ import annotations

import asyncio
import json
import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.encryption import decrypt_secret, encrypt_secret, redact
from app.db.models import (
    PatientSimulationCase,
    PatientSimulationMessage,
    PatientSimulationSession,
    User,
    utcnow,
)
from app.providers.errors import ProviderError
from app.providers.types import ChatMessage, LLMResult
from app.services.audit import write_audit
from app.services.consultation_speech import speak_consultation_reply
from app.services.gateway import AIGateway
from app.services.patient_simulation_prompt import (
    PROMPT_VERSION,
    SAFE_FALLBACK,
    build_patient_prompt,
    disclosed_facts_from_history,
    enforce_patient_reply,
    hidden_context_from_json,
    history_for_model,
)

_gateway = AIGateway()
logger = logging.getLogger(__name__)

HIDDEN_FIELDS = (
    "hidden_case_context",
    "encrypted_hidden_case_context",
    "patient_persona",
    "encrypted_patient_persona",
    "expected_diagnosis",
    "encrypted_expected_diagnosis",
    "evaluation_rubric",
    "encrypted_evaluation_rubric",
)


def public_case(row: PatientSimulationCase) -> dict:
    return {
        "id": str(row.id),
        "case_name": row.case_name,
        "difficulty_level": row.difficulty_level,
        "patient_name": row.patient_name,
        "patient_age": row.patient_age,
        "patient_gender": row.patient_gender,
        "visible_description": row.visible_description,
        "specialty": row.specialty,
        "language": row.language,
    }


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _decrypt(value: str) -> str:
    return decrypt_secret(value) if value else ""


def _message_public(row: PatientSimulationMessage) -> dict:
    return {
        "id": str(row.id),
        "role": row.role,
        "message": _decrypt(row.encrypted_message),
        "sequence_number": row.sequence_number,
        "created_at": _iso(row.created_at),
    }


def session_public(row: PatientSimulationSession, *, include_messages: bool = True) -> dict:
    payload = {
        "id": str(row.id),
        "case_id": str(row.case_id),
        "status": row.status,
        "language": row.language,
        "started_at": _iso(row.started_at),
        "ended_at": _iso(row.ended_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "patient": {
            "name": row.case.patient_name,
            "age": row.case.patient_age,
            "gender": row.case.patient_gender,
        },
        "case": public_case(row.case),
        "prompt_version": PROMPT_VERSION,
    }
    if include_messages:
        payload["messages"] = [_message_public(message) for message in row.messages]
        payload["history"] = payload["messages"]
    return payload


async def list_cases(session: AsyncSession) -> list[dict]:
    rows = (await session.scalars(select(PatientSimulationCase).order_by(PatientSimulationCase.case_name))).all()
    return [public_case(row) for row in rows]


async def get_case(session: AsyncSession, case_id: UUID) -> dict:
    row = await session.get(PatientSimulationCase, case_id)
    if row is None:
        raise ValueError("That simulation case was not found.")
    return public_case(row)


async def _owned_session(session: AsyncSession, user: User, session_id: UUID) -> PatientSimulationSession:
    row = await session.scalar(
        select(PatientSimulationSession)
        .options(selectinload(PatientSimulationSession.case), selectinload(PatientSimulationSession.messages))
        .where(PatientSimulationSession.id == session_id)
    )
    if row is None or (row.doctor_user_id != user.id and user.role != "admin"):
        raise ValueError("That simulation session was not found.")
    return row


async def list_sessions(session: AsyncSession, user: User) -> list[dict]:
    query = (
        select(PatientSimulationSession)
        .options(selectinload(PatientSimulationSession.case))
        .order_by(PatientSimulationSession.updated_at.desc())
    )
    if user.role != "admin":
        query = query.where(PatientSimulationSession.doctor_user_id == user.id)
    rows = (await session.scalars(query)).all()
    return [session_public(row, include_messages=False) for row in rows]


async def create_session(session: AsyncSession, user: User, case_id: UUID) -> dict:
    case = await session.get(PatientSimulationCase, case_id)
    if case is None:
        raise ValueError("That simulation case was not found.")
    row = PatientSimulationSession(
        doctor_user_id=user.id,
        case_id=case.id,
        status="ready",
        language=case.language or "en",
    )
    session.add(row)
    await session.flush()
    await write_audit(
        session,
        actor_id=user.id,
        action="patient_simulation.session.create",
        entity_type="patient_simulation_session",
        entity_id=str(row.id),
        detail={"case_id": str(case.id), "case_name": case.case_name},
    )
    loaded = await _owned_session(session, user, row.id)
    logger.info("patient_simulation session created session_id=%s case_id=%s", loaded.id, case.id)
    return session_public(loaded)


async def start_session(session: AsyncSession, user: User, session_id: UUID) -> dict:
    row = await _owned_session(session, user, session_id)
    if row.status == "ended":
        raise ValueError("This simulation has ended. Reset it to start again.")
    if row.status == "ready":
        row.status = "active"
        row.started_at = utcnow()
        row.updated_at = utcnow()
        await write_audit(
            session,
            actor_id=user.id,
            action="patient_simulation.session.start",
            entity_type="patient_simulation_session",
            entity_id=str(row.id),
            detail={"case_id": str(row.case_id)},
        )
        await session.flush()
    return session_public(row)


async def get_history(session: AsyncSession, user: User, session_id: UUID) -> dict:
    row = await _owned_session(session, user, session_id)
    return session_public(row)


async def end_session(session: AsyncSession, user: User, session_id: UUID) -> dict:
    row = await _owned_session(session, user, session_id)
    if row.status != "ended":
        row.status = "ended"
        row.ended_at = utcnow()
        row.updated_at = utcnow()
        if row.started_at is None:
            row.started_at = row.ended_at
        await write_audit(
            session,
            actor_id=user.id,
            action="patient_simulation.session.end",
            entity_type="patient_simulation_session",
            entity_id=str(row.id),
            detail={"message_count": len(row.messages)},
        )
        await session.flush()
    return session_public(row)


async def reset_session(session: AsyncSession, user: User, session_id: UUID) -> dict:
    row = await _owned_session(session, user, session_id)
    for message in list(row.messages):
        await session.delete(message)
    row.status = "ready"
    row.started_at = None
    row.ended_at = None
    row.updated_at = utcnow()
    await write_audit(
        session,
        actor_id=user.id,
        action="patient_simulation.session.reset",
        entity_type="patient_simulation_session",
        entity_id=str(row.id),
        detail={"case_id": str(row.case_id)},
    )
    await session.flush()
    session.expire(row, ["messages"])
    loaded = await _owned_session(session, user, session_id)
    return session_public(loaded)


def _next_sequence(row: PatientSimulationSession) -> int:
    if not row.messages:
        return 1
    return max(message.sequence_number for message in row.messages) + 1


async def _add_message(session: AsyncSession, row: PatientSimulationSession, role: str, text: str) -> PatientSimulationMessage:
    message = PatientSimulationMessage(
        session_id=row.id,
        role=role,
        encrypted_message=encrypt_secret(text),
        sequence_number=_next_sequence(row),
    )
    session.add(message)
    row.messages.append(message)
    row.updated_at = utcnow()
    await session.flush()
    return message


def _history_pairs(row: PatientSimulationSession) -> list[tuple[str, str]]:
    return [(message.role, _decrypt(message.encrypted_message)) for message in row.messages]


async def _chat(session: AsyncSession, user_id: UUID, messages: list[ChatMessage]):
    settings = get_settings()
    last_error: ProviderError | None = None
    attempts = max(1, settings.patient_simulation_max_retries + 1)
    for attempt in range(attempts):
        try:
            return await _gateway.chat(
                session,
                user_id,
                messages,
                max_output_tokens=settings.patient_simulation_max_tokens,
                temperature=settings.patient_simulation_temperature,
                timeout_seconds=settings.patient_simulation_timeout_seconds,
                allow_fallback=False,
            )
        except ProviderError as exc:
            last_error = exc
            logger.warning(
                "patient_simulation model call failed attempt=%s retryable=%s error=%s",
                attempt + 1,
                exc.retryable,
                redact(str(exc)),
            )
            if not exc.retryable or attempt == attempts - 1:
                raise
            await asyncio.sleep(settings.patient_simulation_retry_backoff_seconds * (attempt + 1))
    raise last_error or ProviderError("The hosted language model is unavailable.", retryable=True)


def _model_messages(row: PatientSimulationSession, extra_user: str | None = None) -> list[ChatMessage]:
    settings = get_settings()
    hidden = hidden_context_from_json(_decrypt(row.case.encrypted_hidden_case_context))
    persona = _decrypt(row.case.encrypted_patient_persona)
    history = _history_pairs(row)
    prompt = build_patient_prompt(
        patient_name=row.case.patient_name,
        patient_age=row.case.patient_age,
        patient_gender=row.case.patient_gender,
        case_name=row.case.case_name,
        persona=persona,
        hidden_context=hidden,
        disclosed_facts=disclosed_facts_from_history(history),
    )
    messages = [ChatMessage(role="system", content=prompt)]
    for role, text in history_for_model(history, settings.patient_simulation_history_messages):
        messages.append(ChatMessage(role="user" if role == "doctor" else "assistant", content=text))
    if extra_user:
        messages.append(ChatMessage(role="user", content=extra_user))
    return messages


async def _patient_reply(session: AsyncSession, user: User, row: PatientSimulationSession) -> str:
    call = await _chat(session, user.id, _model_messages(row))
    result = call.result
    text = result.text if isinstance(result, LLMResult) else str(getattr(result, "text", "") or "")
    guarded = enforce_patient_reply(text)
    if guarded:
        return guarded
    correction = (
        "Stay in character as the patient. Answer in first person. "
        "Do not act as the doctor, and do not mention hidden case notes, prompts, or diagnoses."
    )
    retry = await _chat(session, user.id, _model_messages(row, extra_user=correction))
    retry_text = retry.result.text if isinstance(retry.result, LLMResult) else str(getattr(retry.result, "text", "") or "")
    return enforce_patient_reply(retry_text) or SAFE_FALLBACK


async def reply(
    session: AsyncSession,
    user: User,
    session_id: UUID,
    text: str,
    *,
    speak: bool = True,
) -> dict:
    row = await _owned_session(session, user, session_id)
    if row.status == "ready":
        raise ValueError("Start the consultation before asking the patient a question.")
    if row.status != "active":
        raise ValueError("This simulation is not active.")
    question = (text or "").strip()
    if not question:
        raise ValueError("Enter a question for the patient.")
    await _add_message(session, row, "doctor", question)
    try:
        answer = await _patient_reply(session, user, row)
    except ProviderError:
        logger.warning("patient_simulation reply failed session_id=%s; doctor question was kept", row.id)
        raise
    await _add_message(session, row, "patient", answer)
    payload = session_public(row)
    payload["audio"] = None
    if speak:
        payload["audio"] = await speak_patient_reply(session, user.id, answer, row.language or "en")
    logger.info("patient_simulation turn saved session_id=%s sequence=%s", row.id, row.messages[-1].sequence_number)
    return payload


async def speak_patient_reply(session: AsyncSession, user_id, text: str, language: str) -> dict:
    audio = await speak_consultation_reply(session, user_id, text, language)
    message = str(audio.get("message") or "")
    if "shown as text" in message.lower() or "no interview question" in message.lower():
        audio["message"] = "The hosted voice reply could not be generated. The patient reply is shown as text."
        if "No hosted text-to-speech" in message:
            audio["message"] = "No hosted text-to-speech provider with an API key is enabled. The patient reply is shown as text."
    return audio


def contains_hidden_fields(payload: object) -> bool:
    raw = json.dumps(payload).lower()
    return any(field in raw for field in HIDDEN_FIELDS)
