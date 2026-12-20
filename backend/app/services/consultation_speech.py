"""Language-aware hosted speech for consultation replies.

English uses the configured default text-to-speech provider. Tamil uses an
explicitly configured hosted Tamil voice when one is available. The current
Groq Orpheus model is English-only, so Tamil replies stay on screen when no
Tamil voice is configured.
"""

from __future__ import annotations

import time

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.encryption import redact
from app.providers.errors import ProviderError
from app.providers.types import SpeechResult
from app.services.audio_store import store_speech
from app.services.gateway import AIGateway
from app.services.safety import spoken_text

_gateway = AIGateway()

TAMIL_TTS_UNAVAILABLE = (
    "The configured hosted voice model speaks English only. "
    "The Tamil question is shown as text. "
    "Set TTS_TAMIL_MODEL and a hosted Tamil voice to enable Tamil speech."
)


def _empty_speech(message: str) -> dict:
    return {
        "demo_mode": False,
        "audio_id": None,
        "audio_url": None,
        "audio_base64": None,
        "mime_type": None,
        "message": message,
        "streaming": False,
        "language": None,
        "voice": None,
    }


async def speak_consultation_reply(
    session: AsyncSession,
    user_id,
    text: str,
    language: str,
) -> dict:
    spoken = spoken_text(text)
    if not spoken:
        return _empty_speech("There was no interview question to speak.")
    settings = get_settings()
    language = "ta" if language == "ta" else "en"
    try:
        if language == "ta":
            speech, provider_id, provider_name, voice = await _speak_tamil(session, user_id, spoken)
        else:
            voice = settings.tts_english_voice_id or None
            call = await _gateway.synthesize(session, user_id, spoken, voice)
            speech, provider_id, provider_name = call.result, call.provider.provider_id, call.provider.name
    except ProviderError as exc:
        if language == "ta":
            return _empty_speech(TAMIL_TTS_UNAVAILABLE)
        if "No enabled tts" in str(exc):
            return _empty_speech("No hosted text-to-speech provider with an API key is enabled. The question is shown as text.")
        return _empty_speech("The hosted voice reply could not be generated. The question is shown as text.")
    except Exception:
        return _empty_speech("The hosted voice reply could not be generated. The question is shown as text.")

    row, encoded = await store_speech(
        session,
        speech,
        provider_id=provider_id,
        provider_name=provider_name,
        voice=voice,
    )
    return {
        "demo_mode": False,
        "audio_id": str(row.id),
        "audio_url": f"/api/v1/voice/audio/{row.id}" if row.storage_path else None,
        "audio_base64": encoded,
        "mime_type": speech.mime_type,
        "duration_seconds": speech.duration_seconds,
        "duration_source": speech.duration_source,
        "provider_name": provider_name,
        "model_name": speech.model,
        "voice": voice,
        "language": language,
        "streaming": False,
        "message": speech.notice
        or "Speech was generated as a complete audio file. Playback starts in the browser after the file is ready.",
    }


async def _speak_tamil(session: AsyncSession, user_id, text: str) -> tuple[SpeechResult, str | None, str, str | None]:
    settings = get_settings()
    voice = settings.tts_tamil_voice_id or None
    model = (settings.tts_tamil_model or "").strip()
    base_url = (settings.tts_tamil_api_base_url or "").strip()
    api_key = (settings.tts_tamil_api_key or "").strip()
    if not model and not (base_url and api_key):
        raise ProviderError(TAMIL_TTS_UNAVAILABLE, retryable=False)
    if base_url and api_key and model:
        speech = await _synthesize_hosted(base_url, api_key, model, text, voice)
        return speech, None, "Configured Tamil TTS", voice
    if not model:
        raise ProviderError(TAMIL_TTS_UNAVAILABLE, retryable=False)
    call = await _gateway.synthesize(session, user_id, text, voice, model=model)
    return call.result, call.provider.provider_id, call.provider.name, voice


async def _synthesize_hosted(base_url: str, api_key: str, model: str, text: str, voice: str | None) -> SpeechResult:
    started = time.perf_counter()
    payload: dict = {"model": model, "input": text, "response_format": "wav"}
    if voice:
        payload["voice"] = voice
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(base_url.rstrip("/") + "/audio/speech", headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise ProviderError("The hosted Tamil speech endpoint could not be reached.", retryable=True) from exc
    if response.status_code >= 400:
        raise ProviderError(
            f"The hosted Tamil speech endpoint returned HTTP {response.status_code}: {redact(response.text or '')}",
            status_code=response.status_code,
            retryable=response.status_code >= 500,
        )
    content_type = response.headers.get("content-type", "")
    mime = "audio/mpeg" if "mpeg" in content_type or "mp3" in content_type else "audio/wav"
    if not response.content:
        raise ProviderError("The hosted Tamil speech endpoint returned empty audio.")
    return SpeechResult(
        audio=response.content,
        mime_type=mime,
        duration_seconds=None,
        duration_source=None,
        character_count=len(text),
        model=model,
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
