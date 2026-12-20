from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.chat import _limit
from app.core.deps import require_roles
from app.db.models import User
from app.db.session import get_db
from app.providers.errors import ProviderError
from app.services import patient_simulation as simulation
from app.services.gateway import AIGateway

router = APIRouter()
_gateway = AIGateway()


class SessionBody(BaseModel):
    case_id: UUID


class MessageBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    speak: bool = True


def _not_found(exc: ValueError) -> HTTPException:
    message = str(exc)
    status = 404 if "not found" in message.lower() else 400
    return HTTPException(status_code=status, detail=message)


@router.get("/cases")
async def cases(
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    payload = await simulation.list_cases(session)
    await session.commit()
    return payload


@router.get("/cases/{case_id}")
async def case_detail(
    case_id: UUID,
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await simulation.get_case(session, case_id)
    except ValueError as exc:
        raise _not_found(exc) from exc
    await session.commit()
    return payload


@router.get("/sessions")
async def sessions(
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    payload = await simulation.list_sessions(session, user)
    await session.commit()
    return payload


@router.post("/sessions")
async def create_session(
    body: SessionBody,
    request: Request,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    await _limit(request, session, user)
    try:
        payload = await simulation.create_session(session, user, body.case_id)
    except ValueError as exc:
        raise _not_found(exc) from exc
    await session.commit()
    return payload


@router.get("/sessions/{session_id}")
async def session_detail(
    session_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await simulation.get_history(session, user, session_id)
    except ValueError as exc:
        raise _not_found(exc) from exc
    await session.commit()
    return payload


@router.get("/sessions/{session_id}/history")
async def history(
    session_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await simulation.get_history(session, user, session_id)
    except ValueError as exc:
        raise _not_found(exc) from exc
    await session.commit()
    return payload


@router.post("/sessions/{session_id}/start")
async def start(
    session_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await simulation.start_session(session, user, session_id)
    except ValueError as exc:
        raise _not_found(exc) from exc
    await session.commit()
    return payload


@router.post("/sessions/{session_id}/messages")
async def message(
    session_id: UUID,
    body: MessageBody,
    request: Request,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    await _limit(request, session, user)
    try:
        payload = await simulation.reply(session, user, session_id, body.text, speak=body.speak)
    except ValueError as exc:
        raise _not_found(exc) from exc
    except ProviderError as exc:
        await session.commit()
        raise HTTPException(
            status_code=502,
            detail="The hosted patient model is unavailable. Your question was saved. Retry when the model is ready.",
        ) from exc
    await session.commit()
    return payload


@router.post("/sessions/{session_id}/voice-turn")
async def voice_turn(
    session_id: UUID,
    request: Request,
    file: UploadFile = File(...),
    speak: bool = Form(default=True),
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    await _limit(request, session, user)
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="The recording was empty.")
    try:
        transcribed = await _gateway.transcribe(
            session,
            user.id,
            content,
            file.filename or "speech.webm",
            file.content_type or "application/octet-stream",
            "en",
        )
    except ProviderError as exc:
        await session.commit()
        raise HTTPException(
            status_code=502,
            detail="Hosted speech-to-text is unavailable. Type the question instead.",
        ) from exc
    text = (transcribed.result.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="The recording could not be transcribed. Type the question instead.")
    try:
        payload = await simulation.reply(session, user, session_id, text, speak=speak)
    except ValueError as exc:
        raise _not_found(exc) from exc
    except ProviderError as exc:
        await session.commit()
        raise HTTPException(
            status_code=502,
            detail="The hosted patient model is unavailable. Your question was saved. Retry when the model is ready.",
        ) from exc
    payload["transcript"] = text
    await session.commit()
    return payload


@router.post("/sessions/{session_id}/end")
async def end(
    session_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await simulation.end_session(session, user, session_id)
    except ValueError as exc:
        raise _not_found(exc) from exc
    await session.commit()
    return payload


@router.post("/sessions/{session_id}/reset")
async def reset(
    session_id: UUID,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    try:
        payload = await simulation.reset_session(session, user, session_id)
    except ValueError as exc:
        raise _not_found(exc) from exc
    await session.commit()
    return payload
