from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import require_roles
from app.db.models import User
from app.db.session import get_db
from app.providers.errors import ProviderError
from app.services import consultation as consult
from app.services.consultation_safety import DEFAULT_RULES, RULE_NOTE
from app.services.consultation_speech import speak_consultation_reply
from app.services.gateway import AIGateway
from app.services.language_detection import normalize_language

_gateway = AIGateway()

router = APIRouter()


class ProfileBody(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
    age: int | None = Field(default=None, ge=0, le=120)
    sex: str | None = None
    medical_history: str = ""
    medications: str = ""
    allergies: str = ""


class StartBody(BaseModel):
    demo_patient: str = Field(default="DEMO-PATIENT", min_length=1, max_length=120)
    language: str = Field(default="auto", pattern="^(en|ta|auto)$")



class MessageBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class SummaryBody(BaseModel):
    updates: dict[str, str]


class ReviewBody(BaseModel):
    note: str = ""


@router.get("/profile")
async def read_profile(
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    row = await consult.get_or_create_profile(session, user)
    await session.commit()
    return consult.profile_public(row)


@router.put("/profile")
async def write_profile(
    body: ProfileBody,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    saved = await consult.save_profile(session, user, body.model_dump())
    await session.commit()
    return saved


@router.get("/safety-rules")
async def safety_rules(_user: User = Depends(require_roles("admin", "operator", "viewer"))):
    return {"note": RULE_NOTE, "rules": DEFAULT_RULES}


@router.get("/dashboard")
async def dashboard(
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    payload = await consult.dashboard(session, user)
    await session.commit()
    return payload


@router.get("")
async def list_consultations(
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    rows = await consult.list_consultations(session, user)
    await session.commit()
    return rows


@router.post("")
async def start(
    body: StartBody | None = None,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    payload = body or StartBody()
    detail = await consult.start_consultation(session, user, payload.demo_patient, payload.language)
    await session.commit()
    return detail


@router.get("/review-queue")
async def queue(
    _user: User = Depends(require_roles("admin", "operator")),
    session: AsyncSession = Depends(get_db),
):
    rows = await consult.review_queue(session)
    await session.commit()
    return rows


@router.get("/{consultation_id}")
async def detail(
    consultation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.consultation_detail(
            session, user, consultation_id, reviewer=user.role in {"admin", "operator"}
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await session.commit()
    return payload


@router.post("/{consultation_id}/messages")
async def message(
    consultation_id: UUID,
    body: MessageBody,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.reply(session, user, consultation_id, body.text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    payload["audio"] = await _speak_reply(session, user.id, payload)
    await session.commit()
    return payload


@router.post("/{consultation_id}/voice-turn")
async def voice_turn(
    consultation_id: UUID,
    file: UploadFile = File(...),
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="The recording was empty.")
    settings = get_settings()
    stt_language = None
    if not (settings.stt_auto_language_detection and settings.consultation_language_auto_detect):
        stt_language = "en"
    try:
        transcribed = await _gateway.transcribe(
            session,
            user.id,
            content,
            file.filename or "speech.webm",
            file.content_type or "application/octet-stream",
            stt_language,
        )
    except ProviderError as exc:
        await session.commit()
        raise HTTPException(
            status_code=502,
            detail="Hosted speech-to-text is unavailable. The recording was not saved as a patient statement. Retry or type the answer.",
        ) from exc
    text = (transcribed.result.text or "").strip()
    provider_language = transcribed.result.language
    provider_confidence = transcribed.result.language_confidence
    if (
        stt_language is None
        and text
        and normalize_language(provider_language) not in {"en", "ta"}
        and not any("A" <= char <= "Z" or "a" <= char <= "z" for char in text)
    ):
        try:
            retried = await _gateway.transcribe(
                session,
                user.id,
                content,
                file.filename or "speech.webm",
                file.content_type or "application/octet-stream",
                "ta",
            )
            retry_text = (retried.result.text or "").strip()
            if retry_text and any("\u0b80" <= char <= "\u0bff" for char in retry_text):
                transcribed = retried
                text = retry_text
                provider_language = retried.result.language or "ta"
                provider_confidence = retried.result.language_confidence
        except ProviderError:
            pass
    if not text:
        await session.commit()
        raise HTTPException(status_code=400, detail="The hosted transcription was empty. Retry the recording or type the answer.")
    try:
        payload = await consult.reply(
            session,
            user,
            consultation_id,
            text,
            provider_language=provider_language,
            provider_confidence=provider_confidence,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    payload["transcript"] = text
    payload["detected_language"] = payload.get("detected_language")
    payload["audio"] = await _speak_reply(session, user.id, payload)
    await session.commit()
    return payload


async def _speak_reply(session: AsyncSession, user_id, payload: dict) -> dict | None:
    if payload.get("status") not in {"interviewing", "escalated"}:
        return None
    question = payload.get("ai_response")
    if not question:
        return None
    language = payload.get("preferred_language") or payload.get("language") or "en"
    return await speak_consultation_reply(session, user_id, question, language)


@router.post("/{consultation_id}/pause")
async def pause(
    consultation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.pause_consultation(session, user, consultation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return payload


@router.post("/{consultation_id}/resume")
async def resume(
    consultation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.resume_consultation(session, user, consultation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return payload


@router.get("/{consultation_id}/transcript")
async def transcript(
    consultation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.consultation_detail(session, user, consultation_id, reviewer=user.role in {"admin", "operator"})
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await session.commit()
    return {
        "id": payload["id"],
        "language": payload.get("language"),
        "preferred_language": payload.get("preferred_language"),
        "summary_language": payload.get("summary_language"),
        "messages": payload["messages"],
    }


@router.post("/{consultation_id}/finish")
async def finish(
    consultation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.finish_consultation(session, user, consultation_id)
    except ValueError as exc:
        await session.commit()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return payload


@router.post("/{consultation_id}/summary/generate")
async def generate(
    consultation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.generate_summary(session, user, consultation_id)
    except ValueError as exc:
        await session.commit()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return payload


@router.get("/{consultation_id}/summary")
async def read_summary(
    consultation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.consultation_detail(session, user, consultation_id, reviewer=user.role in {"admin", "operator"})
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await session.commit()
    return payload


@router.put("/{consultation_id}/summary")
async def correct_summary(
    consultation_id: UUID,
    body: SummaryBody,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.update_summary(session, user, consultation_id, body.updates)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return payload


@router.post("/{consultation_id}/share")
async def share(
    consultation_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.share_summary(session, user, consultation_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return payload


@router.post("/{consultation_id}/review")
async def review(
    consultation_id: UUID,
    body: ReviewBody,
    user: User = Depends(require_roles("admin", "operator")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await consult.review_summary(session, user, consultation_id, body.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return payload
