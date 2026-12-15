from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.chat import _limit, _turn
from app.core.deps import require_roles
from app.db.models import User
from app.db.session import get_db
from app.providers.errors import FallbackNotPermitted, ProviderError
from app.schemas import SynthesizeRequest, VoiceAskRequest
from app.services.assistant import run_turn
from app.services.audio_store import read_audio, store_speech
from app.services.gateway import AIGateway
from app.services.settings_store import get_setting

router = APIRouter()
_gateway = AIGateway()


@router.get("/options")
async def voice_options(
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    from app.providers.catalog import get_vendor
    from app.providers.factory import build_adapter

    stt, _, _ = await _gateway.resolve(session, "stt")
    tts, _, _ = await _gateway.resolve(session, "tts")
    voices: list[str] = []
    notes = None
    deprecated = False
    provider_name = None
    model_name = None
    if tts is not None:
        voices = await build_adapter(tts).supported_voices()
        spec = get_vendor(tts.vendor)
        notes = spec.notes
        deprecated = spec.deprecated
        provider_name = tts.name
        model_name = tts.model
        configured_voice = tts.extra.get("voice")
        if configured_voice and configured_voice not in voices:
            voices = [str(configured_voice), *voices]
    autoplay = bool(await get_setting(session, "autoplay", False))
    return {
        "autoplay": autoplay,
        "stt_configured": stt is not None,
        "tts_configured": tts is not None,
        "stt_provider": stt.name if stt else None,
        "tts_provider": provider_name,
        "tts_model": model_name,
        "voices": voices,
        "stt_streaming": False,
        "tts_streaming": False,
        "deprecated": deprecated,
        "notes": notes,
        "recording_stored": False,
    }


@router.post("/transcribe")
async def transcribe(
    request: Request,
    file: UploadFile = File(...),
    language: str | None = Form(default="en"),
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    await _limit(request, session, user)
    store_audio = bool(await get_setting(session, "store_user_audio", False))
    if store_audio:
        # This build still discards microphone audio. The flag is retained so a later
        # deployment can change retention only after a privacy review.
        pass
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="The recording was empty.")
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Recordings must be 25 MB or smaller.")
    try:
        call = await _gateway.transcribe(
            session,
            user.id,
            content,
            file.filename or "speech.webm",
            file.content_type or "application/octet-stream",
            language or None,
        )
    except ProviderError as exc:
        if "No enabled stt" in str(exc):
            await session.commit()
            return {
                "text": "",
                "demo_mode": True,
                "message": "Demo mode — no speech-to-text provider with an API key is enabled. Nothing was transcribed.",
                "duration_seconds": None,
                "duration_source": None,
                "provider_name": None,
                "model_name": None,
                "recording_stored": False,
            }
        await session.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FallbackNotPermitted as exc:
        await session.commit()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    result = call.result
    await session.commit()
    del content
    return {
        "text": result.text,
        "demo_mode": False,
        "message": "Transcription finished from the complete audio file. This provider is not a live speech stream.",
        "language": result.language,
        "duration_seconds": result.duration_seconds,
        "duration_source": result.duration_source,
        "provider_name": call.provider.name,
        "model_name": result.model,
        "latency_ms": result.latency_ms,
        "estimated_cost_usd": call.estimated_cost_usd,
        "cost_basis": call.cost_basis,
        "used_fallback": call.used_fallback,
        "recording_stored": False,
    }


@router.post("/synthesize")
async def synthesize(
    body: SynthesizeRequest,
    request: Request,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    await _limit(request, session, user)
    return await _speak(session, user.id, body.text, body.voice)


@router.post("/ask")
async def ask(
    body: VoiceAskRequest,
    request: Request,
    user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    await _limit(request, session, user)
    try:
        result = await run_turn(
            session,
            user_id=user.id,
            message=body.text,
            conversation_id=body.conversation_id,
            channel="voice",
            use_rag=body.use_rag,
            top_k=body.top_k,
            document_ids=None,
            regenerate=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FallbackNotPermitted as exc:
        await session.commit()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProviderError as exc:
        await session.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    payload = _turn(result)
    speech = await _speak(session, user.id, result.content, body.voice, commit=False)
    payload["audio"] = speech
    await session.commit()
    return payload


@router.get("/audio/{audio_id}")
async def get_audio(
    audio_id: UUID,
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    found = await read_audio(session, audio_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Audio is not available. It may have expired or was not stored.")
    content, mime = found
    return Response(content=content, media_type=mime, headers={"Cache-Control": "private, no-store"})


async def _speak(session: AsyncSession, user_id, text: str, voice: str | None, commit: bool = True) -> dict:
    spoken = _speech_text(text)
    try:
        call = await _gateway.synthesize(session, user_id, spoken, voice)
    except ProviderError as exc:
        if "No enabled tts" in str(exc):
            if commit:
                await session.commit()
            return {
                "demo_mode": True,
                "audio_id": None,
                "audio_url": None,
                "audio_base64": None,
                "mime_type": None,
                "message": "Demo mode — no text-to-speech provider with an API key is enabled. No audio was generated.",
                "streaming": False,
            }
        if commit:
            await session.commit()
        if exc.status_code == 429:
            raise HTTPException(
                status_code=429,
                detail=(
                    "The speech provider reached its daily limit, so this answer was not spoken. "
                    "The written answer is still available. Try again after the limit resets."
                ),
            ) from exc
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FallbackNotPermitted as exc:
        if commit:
            await session.commit()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    row, encoded = await store_speech(
        session,
        call.result,
        provider_id=call.provider.provider_id,
        provider_name=call.provider.name,
        voice=voice,
    )
    if commit:
        await session.commit()
    return {
        "demo_mode": False,
        "audio_id": str(row.id),
        "audio_url": f"/api/v1/voice/audio/{row.id}" if row.storage_path else None,
        "audio_base64": encoded,
        "mime_type": call.result.mime_type,
        "duration_seconds": call.result.duration_seconds,
        "duration_source": call.result.duration_source,
        "provider_name": call.provider.name,
        "model_name": call.result.model,
        "voice": voice,
        "streaming": False,
        "message": call.result.notice
        or "Speech was generated as a complete audio file. Playback streaming is handled by the browser after the file is ready.",
        "estimated_cost_usd": call.estimated_cost_usd,
        "cost_basis": call.cost_basis,
        "used_fallback": call.used_fallback,
    }


def _speech_text(text: str) -> str:
    from app.services.safety import spoken_text

    return spoken_text(text)
