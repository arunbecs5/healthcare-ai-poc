from __future__ import annotations

import asyncio
import json
import logging
import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.encryption import decrypt_secret, encrypt_secret
from app.db.models import (
    Consultation,
    ConsultationMessage,
    ConsultationSafetyEvent,
    ConsultationSummary,
    ConsultationSummaryVersion,
    PatientProfile,
    User,
    utcnow,
)
from app.services.clinical_interview import (
    OPENING,
    SUMMARY_PROMPT_VERSION,
    UNAVAILABLE,
    asked_topics,
    fallback_interview_turn,
    finish_prompt,
    guard_unmentioned,
    interview_messages,
    is_closing_question,
    parse_interview_turn,
    parse_summary_result,
    patient_done,
    question_repeats_covered_topic,
    question_topic,
    summary_messages,
)
from app.services.language_detection import detect_consultation_language, language_status_label
from app.providers.errors import ProviderError
from app.providers.types import ChatMessage
from app.services.audit import write_audit
from app.services.consultation_safety import DEFAULT_RULES, RULE_NOTE, match_rule
from app.services.gateway import AIGateway
from app.services.summary_errors import SummaryGenerationError, classify_provider_error
from app.services.interview import (
    InterviewState,
    apply_answer,
    correction_field,
    extraction_messages,
    is_unknown,
    next_field,
    parse_extraction,
    question_for,
)
from app.services.knowledge import retrieve
from app.services.safety import public_sources
from app.services.settings_store import get_setting
from app.services.text_processing import content_terms

_gateway = AIGateway()
logger = logging.getLogger(__name__)


async def _summary_chat(session: AsyncSession, user_id: UUID, messages: list[ChatMessage]):
    return await _gateway.summarize(session, user_id, messages, max_output_tokens=2048)


async def pause_consultation(session: AsyncSession, user: User, consultation_id: UUID) -> dict:
    consultation = await _owned(session, user, consultation_id)
    if consultation.status != "interviewing":
        raise ValueError("Only an active consultation can be paused.")
    consultation.status = "paused"
    consultation.updated_at = utcnow()
    await session.flush()
    return await consultation_detail(session, user, consultation.id)


async def resume_consultation(session: AsyncSession, user: User, consultation_id: UUID) -> dict:
    consultation = await _owned(session, user, consultation_id)
    if consultation.status != "paused":
        raise ValueError("Only a paused consultation can be resumed.")
    consultation.status = "interviewing"
    consultation.updated_at = utcnow()
    await session.flush()
    return await consultation_detail(session, user, consultation.id)


async def _chat(session: AsyncSession, user_id: UUID, messages: list[ChatMessage]):
    last_error: ProviderError | None = None
    for attempt in range(3):
        try:
            return await _gateway.chat(session, user_id, messages, max_output_tokens=2048)
        except ProviderError as exc:
            last_error = exc
            if "HTTP 429" not in str(exc) or attempt == 2:
                raise
            await asyncio.sleep(12)
    raise last_error or ProviderError("The hosted language model is unavailable.", retryable=True)

SYNTHETIC_DEFAULTS = {
    "display_name": "Synthetic patient",
    "age": 42,
    "sex": "unspecified",
    "medical_history": "No ongoing conditions recorded in this synthetic profile.",
    "medications": "None recorded in this synthetic profile.",
    "allergies": "No known allergies recorded in this synthetic profile.",
}


def _encrypt_json(payload: dict) -> str:
    return encrypt_secret(json.dumps(payload))


def _decrypt_json(value: str | None) -> dict:
    if not value:
        return {}
    return json.loads(decrypt_secret(value))


def profile_public(row: PatientProfile) -> dict:
    return {
        "display_name": row.display_name,
        "age": row.age,
        "sex": row.sex,
        "medical_history": decrypt_secret(row.encrypted_history) if row.encrypted_history else "",
        "medications": decrypt_secret(row.encrypted_medications) if row.encrypted_medications else "",
        "allergies": decrypt_secret(row.encrypted_allergies) if row.encrypted_allergies else "",
        "synthetic": row.synthetic,
    }


async def get_or_create_profile(session: AsyncSession, user: User) -> PatientProfile:
    row = await session.scalar(select(PatientProfile).where(PatientProfile.user_id == user.id))
    if row:
        return row
    row = PatientProfile(
        user_id=user.id,
        display_name=user.full_name or SYNTHETIC_DEFAULTS["display_name"],
        age=SYNTHETIC_DEFAULTS["age"],
        sex=SYNTHETIC_DEFAULTS["sex"],
        encrypted_history=encrypt_secret(SYNTHETIC_DEFAULTS["medical_history"]),
        encrypted_medications=encrypt_secret(SYNTHETIC_DEFAULTS["medications"]),
        encrypted_allergies=encrypt_secret(SYNTHETIC_DEFAULTS["allergies"]),
        synthetic=True,
    )
    session.add(row)
    await session.flush()
    return row


async def save_profile(session: AsyncSession, user: User, payload: dict) -> dict:
    row = await get_or_create_profile(session, user)
    row.display_name = (payload.get("display_name") or row.display_name)[:200]
    row.age = payload.get("age")
    row.sex = (payload.get("sex") or "")[:40] or None
    row.encrypted_history = encrypt_secret(payload.get("medical_history") or "")
    row.encrypted_medications = encrypt_secret(payload.get("medications") or "")
    row.encrypted_allergies = encrypt_secret(payload.get("allergies") or "")
    row.synthetic = True
    row.updated_at = utcnow()
    await write_audit(session, actor_id=user.id, action="profile.update", entity_type="patient_profile", entity_id=str(row.id))
    await session.flush()
    return profile_public(row)


def _add_message(session: AsyncSession, consultation: Consultation, role: str, content: str, metadata: dict | None = None) -> None:
    session.add(
        ConsultationMessage(
            consultation_id=consultation.id,
            role=role,
            encrypted_content=encrypt_secret(content),
            extra_metadata=metadata or {},
        )
    )


def _state(consultation: Consultation) -> InterviewState:
    return InterviewState.model_validate(_decrypt_json(consultation.encrypted_state) or {})


def _store_state(consultation: Consultation, state: InterviewState) -> None:
    consultation.encrypted_state = _encrypt_json(state.model_dump())
    consultation.updated_at = utcnow()


async def _rules(session: AsyncSession) -> list[dict]:
    stored = await get_setting(session, "consultation_safety_rules", None)
    if isinstance(stored, dict) and isinstance(stored.get("rules"), list):
        return stored["rules"]
    if isinstance(stored, list):
        return stored
    return DEFAULT_RULES


async def start_consultation(session: AsyncSession, user: User, demo_patient: str = "DEMO-PATIENT", language: str = "auto") -> dict:
    settings = get_settings()
    default_language = settings.consultation_default_language if settings.consultation_default_language in {"en", "ta"} else "en"
    requested = language if language in {"en", "ta"} else default_language
    if settings.consultation_language_auto_detect:
        language = default_language
        opening = OPENING["auto"]
    else:
        language = requested
        opening = OPENING[language]
    label = " ".join((demo_patient or "DEMO-PATIENT").split())[:120] or "DEMO-PATIENT"
    consultation = Consultation(
        user_id=user.id,
        status="interviewing",
        demo_patient=label,
        language=language,
        preferred_language=language,
        language_detection_method="pending" if settings.consultation_language_auto_detect else "configured",
        language_detection_confidence=None,
        summary_language=settings.clinical_summary_default_language if settings.clinical_summary_default_language in {"en", "ta"} else "en",
        summary_status="none",
        started_at=utcnow(),
        encrypted_state=_encrypt_json({"asked_questions": [], "ready_to_finish": False}),
    )
    session.add(consultation)
    await session.flush()
    _add_message(
        session,
        consultation,
        "assistant",
        opening,
        {"language_code": language, "opening": True},
    )
    await write_audit(session, actor_id=user.id, action="consultation.start", entity_type="consultation", entity_id=str(consultation.id))
    await session.flush()
    return await consultation_detail(session, user, consultation.id)


async def _extract(session: AsyncSession, user_id: UUID, field: str, question: str, answer: str) -> tuple[str, bool, str | None]:
    if is_unknown(answer):
        return "", True, None
    primary, _, _ = await _gateway.resolve(session, "llm")
    if primary is None:
        return answer, False, "No language model is configured. The interview stored your own words."
    try:
        messages = [ChatMessage(role=item["role"], content=item["content"]) for item in extraction_messages(field, question, answer)]
        call = await _gateway.chat(session, user_id, messages)
    except ProviderError:
        return answer, False, "The language model did not return a usable extraction. The interview stored your own words."
    parsed = parse_extraction(call.result.text, field)
    if parsed is None:
        return answer, False, "The model response was not valid interview JSON. The interview stored your own words."
    if parsed.unknown:
        return "", True, None
    return parsed.value or answer, False, None


def _apply_language(consultation: Consultation, detection) -> None:
    consultation.language = detection.preferred_language
    consultation.preferred_language = detection.preferred_language
    consultation.language_detection_method = detection.method
    consultation.language_detection_confidence = detection.confidence


def _patient_metadata(original: str, detection) -> dict:
    return {
        "language_code": detection.language_code,
        "original_transcript": original,
        "language_detection_method": detection.method,
        "language_detection_confidence": detection.confidence,
        "is_language_switch": detection.is_language_switch,
        "mixed_language": detection.mixed,
        "previous_language": detection.previous_language,
    }


async def reply(
    session: AsyncSession,
    user: User,
    consultation_id: UUID,
    text: str,
    *,
    provider_language: str | None = None,
    provider_confidence: float | None = None,
) -> dict:
    consultation = await _owned(session, user, consultation_id)
    if consultation.status == "paused":
        raise ValueError("Resume the consultation before sending another answer.")
    if consultation.status != "interviewing":
        raise ValueError("This consultation is no longer collecting interview answers.")
    original = (text or "").strip()
    cleaned = " ".join(original.split())
    if not cleaned:
        raise ValueError("Enter an answer before sending.")
    previous_language = consultation.preferred_language or consultation.language or "en"
    detection = detect_consultation_language(
        cleaned,
        provider_language=provider_language,
        provider_confidence=provider_confidence,
        previous_language=previous_language,
        preferred_language=consultation.preferred_language or previous_language,
        default_language=get_settings().consultation_default_language,
    )
    _apply_language(consultation, detection)
    language = detection.preferred_language
    _add_message(session, consultation, "user", cleaned, _patient_metadata(original, detection))
    hit = match_rule(cleaned, await _rules(session))
    if hit:
        consultation.status = "escalated"
        consultation.escalation_reason = f"{hit['label']}: matched '{hit['phrase']}'"
        consultation.summary_status = "pending_review"
        session.add(
            ConsultationSafetyEvent(
                consultation_id=consultation.id,
                rule_id=str(hit["rule_id"]),
                encrypted_trigger=encrypt_secret(cleaned),
            )
        )
        guidance = hit["guidance"]
        _add_message(session, consultation, "assistant", guidance, {"language_code": language})
        consultation.updated_at = utcnow()
        await write_audit(
            session,
            actor_id=user.id,
            action="consultation.escalate",
            entity_type="consultation",
            entity_id=str(consultation.id),
            detail={"rule_id": hit["rule_id"], "phrase": hit["phrase"]},
        )
        await session.flush()
        return await consultation_detail(session, user, consultation.id)

    if not consultation.encrypted_chief_complaint:
        consultation.encrypted_chief_complaint = encrypt_secret(cleaned[:500])
    transcript = await _transcript(session, consultation.id)
    previous_question = next((content for role, content in reversed(transcript[:-1]) if role == "assistant"), "")
    state_payload = _decrypt_json(consultation.encrypted_state)
    asked = [item.lower() for item in state_payload.get("asked_questions") or []]
    finish = finish_prompt(language)
    if (
        patient_done(cleaned, previous_question)
        or bool(state_payload.get("ready_to_finish"))
        or (any(is_closing_question(item) for item in asked) and previous_question and is_closing_question(previous_question))
    ):
        consultation.encrypted_state = _encrypt_json({"asked_questions": asked, "ready_to_finish": True})
        if previous_question != finish:
            _add_message(session, consultation, "assistant", finish, {"language_code": language})
        consultation.updated_at = utcnow()
        await session.flush()
        return await consultation_detail(session, user, consultation.id)
    primary, _, _ = await _gateway.resolve(session, "llm")
    interview_context = {
        "consultation_id": str(consultation.id),
        "detected_language": detection.language_code,
        "preferred_language": language,
        "previous_language": previous_language,
        "language_switch": detection.is_language_switch,
        "interview_stage": "follow_up",
    }
    if primary is None:
        _add_message(session, consultation, "assistant", UNAVAILABLE.get(language, UNAVAILABLE["en"]), {"language_code": language})
        consultation.updated_at = utcnow()
        await session.flush()
        detail = await consultation_detail(session, user, consultation.id)
        detail["model_unavailable"] = True
        return detail
    turn = None
    try:
        for retry in (False, True):
            messages = [
                ChatMessage(role=item["role"], content=item["content"])
                for item in interview_messages(language, transcript, retry=retry, context=interview_context)
            ]
            call = await _chat(session, user.id, messages)
            turn = parse_interview_turn(call.result.text)
            if turn is not None:
                break
    except ProviderError as exc:
        _add_message(session, consultation, "assistant", UNAVAILABLE.get(language, UNAVAILABLE["en"]), {"language_code": language})
        consultation.updated_at = utcnow()
        await session.flush()
        detail = await consultation_detail(session, user, consultation.id)
        detail["model_unavailable"] = True
        detail["model_error"] = str(exc)
        return detail
    if turn is None:
        turn = fallback_interview_turn(transcript, asked, language)
    asked_topic_set = asked_topics(asked)
    current = turn.next_question.strip().lower()
    current_topic = question_topic(turn.next_question)
    repeats = (
        current in asked
        or (is_closing_question(turn.next_question) and any(is_closing_question(item) for item in asked))
        or question_repeats_covered_topic(turn.next_question, transcript)
        or (current_topic is not None and current_topic in asked_topic_set)
    )
    if repeats:
        try:
            messages = [
                ChatMessage(role=item["role"], content=item["content"])
                for item in interview_messages(language, transcript, retry=True, context=interview_context)
            ]
            call = await _chat(session, user.id, messages)
            retry_turn = parse_interview_turn(call.result.text)
        except ProviderError:
            retry_turn = None
        retry_topic = question_topic(retry_turn.next_question) if retry_turn else None
        if retry_turn is None or retry_turn.next_question.strip().lower() in asked or (
            is_closing_question(retry_turn.next_question) and any(is_closing_question(item) for item in asked)
        ) or question_repeats_covered_topic(retry_turn.next_question, transcript) or (
            retry_topic is not None and retry_topic in asked_topic_set
        ):
            turn = fallback_interview_turn(transcript, asked, language)
        else:
            turn = retry_turn
    asked.append(turn.next_question.strip())
    consultation.encrypted_state = _encrypt_json({"asked_questions": asked, "ready_to_finish": turn.interview_ready_to_finish})
    _add_message(session, consultation, "assistant", turn.next_question.strip(), {"language_code": language})
    consultation.updated_at = utcnow()
    await session.flush()
    return await consultation_detail(session, user, consultation.id)


async def finish_consultation(session: AsyncSession, user: User, consultation_id: UUID) -> dict:
    consultation = await _owned(session, user, consultation_id)
    if consultation.status not in {"interviewing", "paused", "escalated"}:
        raise ValueError("This consultation is already finished.")
    transcript = await _transcript(session, consultation.id)
    if not any(role == "user" for role, _ in transcript):
        raise ValueError("Add at least one patient message before finishing.")
    consultation.status = "escalated" if consultation.status == "escalated" else "finished"
    consultation.completed_at = utcnow()
    consultation.updated_at = utcnow()
    await session.flush()
    try:
        return await generate_summary(session, user, consultation.id)
    except SummaryGenerationError as exc:
        detail = await consultation_detail(session, user, consultation.id)
        detail["summary_error"] = str(exc)
        detail["summary_error_category"] = exc.category
        return detail
    except ValueError as exc:
        detail = await consultation_detail(session, user, consultation.id)
        detail["summary_error"] = str(exc)
        return detail


async def _record_summary_failure(session: AsyncSession, consultation: Consultation, error: SummaryGenerationError) -> None:
    consultation.summary_error_category = error.category
    consultation.summary_error_detail = str(error)
    consultation.updated_at = utcnow()
    logger.warning(
        "summary_generation_failed consultation_id=%s category=%s",
        consultation.id,
        error.category,
    )
    await session.flush()


async def generate_summary(session: AsyncSession, user: User, consultation_id: UUID) -> dict:
    consultation = await _owned_or_reviewer(session, user, consultation_id)
    transcript = await _transcript(session, consultation.id)
    if not transcript or not any(role == "user" and content.strip() for role, content in transcript):
        error = SummaryGenerationError("empty_transcript")
        await _record_summary_failure(session, consultation, error)
        raise error
    safety_note = consultation.escalation_reason or "No demonstration warning phrase was matched."
    primary, _, _ = await _gateway.resolve(session, "summary")
    if primary is None:
        error = SummaryGenerationError("missing_configuration")
        await _record_summary_failure(session, consultation, error)
        raise error
    draft = None
    call = None
    failure_category = "validation"
    try:
        for attempt in range(2):
            messages = [
                ChatMessage(role=item["role"], content=item["content"])
                for item in summary_messages(
                    transcript,
                    safety_note,
                    consultation.summary_language or "en",
                    correction=attempt == 1,
                    consultation_language=consultation.preferred_language or consultation.language or "en",
                    summary_language=consultation.summary_language or "en",
                )
            ]
            call = await _summary_chat(session, user.id, messages)
            draft, failure_category = parse_summary_result(call.result.text)
            if draft is not None:
                break
            logger.warning(
                "summary_parse_failed consultation_id=%s attempt=%s category=%s model=%s",
                consultation.id,
                attempt + 1,
                failure_category or "validation",
                primary.model,
            )
    except ProviderError as exc:
        error = classify_provider_error(exc)
        await _record_summary_failure(session, consultation, error)
        raise error from exc
    if draft is None or call is None:
        error = SummaryGenerationError(failure_category or "validation")
        await _record_summary_failure(session, consultation, error)
        raise error
    draft = guard_unmentioned(draft, "\n".join(content for role, content in transcript if role == "user"))
    payload = draft.model_dump()
    payload["notice"] = (
        "AI-generated draft for doctor review. It is not a diagnosis, not a prescription, "
        "and not a finalized clinical record."
    )
    if call.used_fallback:
        payload["notice"] += " An explicitly configured fallback summary model was used."
    try:
        existing = await session.scalar(select(ConsultationSummary).where(ConsultationSummary.consultation_id == consultation.id))
        status = "pending_review" if consultation.status == "escalated" else "generated"
        if existing is None:
            existing = ConsultationSummary(
                consultation_id=consultation.id,
                encrypted_payload=_encrypt_json(payload),
                encrypted_generated_payload=_encrypt_json(payload),
                status=status,
                provider_name=call.provider.name,
                model_name=call.result.model,
                prompt_version=SUMMARY_PROMPT_VERSION,
                generated_at=utcnow(),
            )
            session.add(existing)
            await session.flush()
            session.add(
                ConsultationSummaryVersion(
                    summary_id=existing.id,
                    version=1,
                    encrypted_payload=existing.encrypted_payload,
                    edited_by=user.id,
                )
            )
        else:
            existing.encrypted_payload = _encrypt_json(payload)
            existing.encrypted_generated_payload = _encrypt_json(payload)
            existing.provider_name = call.provider.name
            existing.model_name = call.result.model
            existing.prompt_version = SUMMARY_PROMPT_VERSION
            existing.status = status
            existing.generated_at = utcnow()
            existing.updated_at = utcnow()
        consultation.encrypted_summary = _encrypt_json(payload)
        consultation.summary_status = status
        consultation.summary_error_category = None
        consultation.summary_error_detail = None
        consultation.updated_at = utcnow()
        await write_audit(session, actor_id=user.id, action="consultation.summary", entity_type="consultation", entity_id=str(consultation.id))
        await session.flush()
    except Exception as exc:
        error = SummaryGenerationError("persistence")
        await _record_summary_failure(session, consultation, error)
        raise error from exc
    logger.info(
        "summary_generation_succeeded consultation_id=%s provider=%s model=%s prompt_version=%s",
        consultation.id,
        call.provider.name,
        call.result.model,
        SUMMARY_PROMPT_VERSION,
    )
    return await consultation_detail(session, user, consultation.id, reviewer=user.role in {"admin", "operator"})


async def update_summary(session: AsyncSession, user: User, consultation_id: UUID, updates: dict) -> dict:
    consultation = await _owned_or_reviewer(session, user, consultation_id)
    summary_row = await session.scalar(select(ConsultationSummary).where(ConsultationSummary.consultation_id == consultation.id))
    if summary_row is None:
        raise ValueError("Generate the summary before editing it.")
    summary = _decrypt_json(summary_row.encrypted_payload)
    from app.services.clinical_interview import SUMMARY_FIELDS

    for key, value in updates.items():
        if key in SUMMARY_FIELDS and isinstance(value, str):
            summary[key] = value.strip() or "Not provided"
    summary_row.encrypted_payload = _encrypt_json(summary)
    summary_row.status = "edited"
    summary_row.updated_at = utcnow()
    consultation.encrypted_summary = summary_row.encrypted_payload
    consultation.summary_status = "edited"
    consultation.updated_at = utcnow()
    versions = (
        await session.scalars(select(ConsultationSummaryVersion).where(ConsultationSummaryVersion.summary_id == summary_row.id))
    ).all()
    session.add(
        ConsultationSummaryVersion(
            summary_id=summary_row.id,
            version=len(versions) + 1,
            encrypted_payload=summary_row.encrypted_payload,
            edited_by=user.id,
        )
    )
    await session.flush()
    return await consultation_detail(session, user, consultation.id, reviewer=user.role in {"admin", "operator"})


async def share_summary(session: AsyncSession, user: User, consultation_id: UUID) -> dict:
    consultation = await _owned(session, user, consultation_id)
    if consultation.status not in {"review", "escalated"}:
        raise ValueError("Review the summary before sharing it.")
    if not consultation.encrypted_summary:
        raise ValueError("There is no summary to share.")
    consultation.status = "shared"
    consultation.updated_at = utcnow()
    await write_audit(session, actor_id=user.id, action="consultation.share", entity_type="consultation", entity_id=str(consultation.id))
    await session.flush()
    return await consultation_detail(session, user, consultation.id)


async def review_summary(session: AsyncSession, user: User, consultation_id: UUID, note: str) -> dict:
    consultation = await session.get(Consultation, consultation_id)
    if consultation is None or consultation.summary_status not in {"draft", "generated", "edited", "pending_review"}:
        raise ValueError("That consultation summary is not waiting for review.")
    consultation.status = "clinician_reviewed"
    consultation.summary_status = "reviewed"
    consultation.clinician_note = (note or "").strip()[:2000]
    consultation.reviewed_by = user.id
    consultation.updated_at = utcnow()
    summary_row = await session.scalar(select(ConsultationSummary).where(ConsultationSummary.consultation_id == consultation.id))
    if summary_row:
        summary_row.status = "reviewed"
        summary_row.reviewed_by = user.id
        summary_row.reviewed_at = utcnow()
        summary_row.updated_at = utcnow()
    await write_audit(session, actor_id=user.id, action="consultation.review", entity_type="consultation", entity_id=str(consultation.id))
    await session.flush()
    return await consultation_detail(session, user, consultation.id, reviewer=True)


async def list_consultations(session: AsyncSession, user: User) -> list[dict]:
    rows = (
        await session.scalars(
            select(Consultation).where(Consultation.user_id == user.id).order_by(Consultation.updated_at.desc())
        )
    ).all()
    return [_list_item(row) for row in rows]


async def review_queue(session: AsyncSession) -> list[dict]:
    rows = (
        await session.scalars(
            select(Consultation)
            .where(Consultation.summary_status.in_(("draft", "generated", "edited", "pending_review")))
            .order_by(Consultation.updated_at.desc())
        )
    ).all()
    return [_list_item(row) for row in rows]


async def consultation_detail(session: AsyncSession, user: User, consultation_id: UUID, reviewer: bool = False) -> dict:
    await session.flush()
    cached = await session.get(Consultation, consultation_id)
    if cached is not None:
        session.expire(cached, ["messages"])
    consultation = await session.scalar(
        select(Consultation).options(selectinload(Consultation.messages)).where(Consultation.id == consultation_id)
    )
    if consultation is None:
        raise ValueError("That consultation was not found.")
    if consultation.user_id != user.id and not (reviewer and user.role in {"admin", "operator"}):
        raise ValueError("That consultation was not found.")
    await write_audit(session, actor_id=user.id, action="consultation.read", entity_type="consultation", entity_id=str(consultation.id))
    state = _state(consultation)
    summary_row = await session.scalar(select(ConsultationSummary).where(ConsultationSummary.consultation_id == consultation.id))
    summary = _decrypt_json(summary_row.encrypted_payload) if summary_row else (
        _decrypt_json(consultation.encrypted_summary) if consultation.encrypted_summary else None
    )
    state_payload = _decrypt_json(consultation.encrypted_state)
    patient_messages = [message for message in consultation.messages if message.role == "user"]
    latest_patient = patient_messages[-1] if patient_messages else None
    latest_meta = (latest_patient.extra_metadata or {}) if latest_patient else {}
    preferred = consultation.preferred_language or consultation.language or "en"
    return {
        "id": str(consultation.id),
        "status": consultation.status,
        "demo_patient": consultation.demo_patient,
        "language": consultation.language,
        "preferred_language": preferred,
        "detected_language": latest_meta.get("language_code") or preferred,
        "language_detection_method": consultation.language_detection_method,
        "language_detection_confidence": consultation.language_detection_confidence,
        "is_language_switch": bool(latest_meta.get("is_language_switch")),
        "mixed_language": bool(latest_meta.get("mixed_language")),
        "summary_language": consultation.summary_language or "en",
        "language_status": language_status_label(
            preferred_language=preferred,
            detected_language=latest_meta.get("language_code"),
            mixed=bool(latest_meta.get("mixed_language")),
            has_patient_turn=bool(patient_messages),
        ),
        "transcript": decrypt_secret(latest_patient.encrypted_content) if latest_patient else None,
        "ai_response": next(
            (decrypt_secret(message.encrypted_content) for message in reversed(consultation.messages) if message.role == "assistant"),
            None,
        ),
        "summary_status": consultation.summary_status,
        "summary_error": consultation.summary_error_detail,
        "summary_error_category": consultation.summary_error_category,
        "ready_to_finish": bool(state_payload.get("ready_to_finish")),
        "summary_model": summary_row.model_name if summary_row else None,
        "summary_provider": summary_row.provider_name if summary_row else None,
        "prompt_version": summary_row.prompt_version if summary_row else None,
        "generated_at": summary_row.generated_at.isoformat() if summary_row and summary_row.generated_at else None,
        "reviewed_at": summary_row.reviewed_at.isoformat() if summary_row and summary_row.reviewed_at else None,
        "started_at": consultation.started_at.isoformat() if consultation.started_at else None,
        "completed_at": consultation.completed_at.isoformat() if consultation.completed_at else None,
        "original_summary": _decrypt_json(summary_row.encrypted_generated_payload) if summary_row and summary_row.encrypted_generated_payload else None,
        "escalation_reason": consultation.escalation_reason,
        "clinician_note": consultation.clinician_note,
        "current_field": state.current_field,
        "answers": state.answers,
        "unknown": state.unknown,
        "sources": state.sources,
        "retrieval_notice": state.retrieval_notice,
        "model_note": state.model_note,
        "summary": summary,
        "messages": [
            {
                "id": str(message.id),
                "role": message.role,
                "content": decrypt_secret(message.encrypted_content),
                "created_at": message.created_at.isoformat(),
                "metadata": message.extra_metadata or {},
            }
            for message in consultation.messages
        ],
    }


async def _owned(session: AsyncSession, user: User, consultation_id: UUID) -> Consultation:
    consultation = await session.get(Consultation, consultation_id)
    if consultation is None or consultation.user_id != user.id:
        raise ValueError("That consultation was not found.")
    return consultation


def _list_item(row: Consultation) -> dict:
    summary = _decrypt_json(row.encrypted_summary) if row.encrypted_summary else {}
    complaint = decrypt_secret(row.encrypted_chief_complaint) if row.encrypted_chief_complaint else summary.get("chief_complaint")
    return {
        "id": str(row.id),
        "status": row.status,
        "demo_patient": row.demo_patient,
        "language": row.language,
        "preferred_language": row.preferred_language or row.language,
        "summary_language": row.summary_language or "en",
        "summary_status": row.summary_status,
        "chief_complaint": complaint,
        "escalation_reason": row.escalation_reason,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


async def dashboard(session: AsyncSession, user: User) -> dict:
    stmt = select(Consultation).order_by(Consultation.updated_at.desc())
    if user.role == "viewer":
        stmt = stmt.where(Consultation.user_id == user.id)
    rows = (await session.scalars(stmt)).all()
    return {
        "total_consultations": len(rows),
        "active_discussions": sum(1 for row in rows if row.status in {"interviewing", "paused"}),
        "completed_interviews": sum(1 for row in rows if row.status in {"finished", "escalated", "clinician_reviewed", "review", "shared"}),
        "summaries_generated": sum(1 for row in rows if row.summary_status in {"draft", "generated", "edited", "pending_review", "reviewed"}),
        "pending_doctor_reviews": sum(1 for row in rows if row.summary_status in {"draft", "generated", "edited", "pending_review"}),
        "recent": [_list_item(row) for row in rows[:8]],
    }


async def _transcript(session: AsyncSession, consultation_id: UUID) -> list[tuple[str, str]]:
    consultation = await session.scalar(
        select(Consultation).options(selectinload(Consultation.messages)).where(Consultation.id == consultation_id)
    )
    if consultation is None:
        return []
    return [(message.role, decrypt_secret(message.encrypted_content)) for message in consultation.messages]


async def _owned_or_reviewer(session: AsyncSession, user: User, consultation_id: UUID) -> Consultation:
    consultation = await session.get(Consultation, consultation_id)
    if consultation is None:
        raise ValueError("That consultation was not found.")
    if consultation.user_id != user.id and user.role not in {"admin", "operator"}:
        raise ValueError("That consultation was not found.")
    return consultation
