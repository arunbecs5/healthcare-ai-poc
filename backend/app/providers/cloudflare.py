from __future__ import annotations

import base64
import time
from typing import AsyncIterator

import httpx

from app.core.encryption import redact
from app.providers.catalog import VendorSpec
from app.providers.errors import CapabilityNotSupported, ProviderError
from app.providers.types import ModelInfo, RuntimeConfig, SpeechResult

RETRYABLE = {408, 429, 500, 502, 503, 504}


class CloudflareTTSAdapter:
    """Workers AI text-to-speech. Not OpenAI-compatible. Complete MP3 responses only."""

    def __init__(self, config: RuntimeConfig, spec: VendorSpec, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.config = config
        self.spec = spec
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=httpx.Timeout(self.config.timeout_seconds), transport=self._transport)

    async def synthesize(self, text: str, voice: str | None) -> SpeechResult:
        if self.config.capability != "tts":
            raise CapabilityNotSupported("Cloudflare is only wired for text-to-speech in this POC.", provider_name=self.config.name)
        account_id = str(self.config.extra.get("account_id") or "").strip()
        if not account_id:
            raise ProviderError(
                "Cloudflare text-to-speech needs an account id in the provider extra settings.",
                provider_name=self.config.name,
            )
        model = self.config.model or "@cf/myshell-ai/melotts"
        url = f"{self.config.api_base_url.rstrip('/')}/accounts/{account_id}/ai/run/{model}"
        language = str(self.config.extra.get("lang") or "en")
        started = time.perf_counter()
        response = await self._post(url, {"prompt": text, "lang": language})
        audio = _extract_audio(response)
        return SpeechResult(
            audio=audio,
            mime_type="audio/mpeg",
            duration_seconds=None,
            duration_source=None,
            character_count=len(text),
            model=model,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    async def synthesize_stream(self, text: str, voice: str | None) -> AsyncIterator[bytes]:
        raise CapabilityNotSupported(
            "Cloudflare Workers AI returns a complete audio file for this model. Streamed speech is not available.",
            provider_name=self.config.name,
        )
        yield b""  # pragma: no cover

    async def supported_voices(self) -> list[str]:
        return []

    async def supported_languages(self) -> list[dict]:
        return [
            {
                "code": "en",
                "name": "English",
                "note": "The lang field is passed through. Confirm support on the model card before using another code.",
            }
        ]

    async def get_model_info(self) -> list[ModelInfo]:
        return [ModelInfo(model_id=self.config.model or "@cf/myshell-ai/melotts", owned_by="cloudflare", guessed_capability="tts")]

    async def test_connection(self) -> str:
        result = await self.synthesize("Hello.", None)
        note = " MeloTTS was deprecated on 2026-11-20; a successful test only means this account still served the model."
        if self.spec.deprecated:
            return f"Speech returned {len(result.audio)} bytes of audio.{note}"
        return f"Speech returned {len(result.audio)} bytes of audio."

    async def _post(self, url: str, payload: dict) -> httpx.Response:
        attempts = max(0, self.config.retry_count) + 1
        headers = {"Authorization": f"Bearer {self.config.api_key}", "Content-Type": "application/json"}
        last_error: ProviderError | None = None
        for attempt in range(attempts):
            try:
                async with self._client() as client:
                    response = await client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as exc:
                last_error = ProviderError(f"{self.config.name} timed out.", retryable=True, provider_name=self.config.name)
                if attempt + 1 < attempts:
                    continue
                raise last_error from exc
            except httpx.HTTPError as exc:
                last_error = ProviderError(
                    redact(f"{self.config.name} could not be reached: {exc}"),
                    retryable=True,
                    provider_name=self.config.name,
                )
                if attempt + 1 < attempts:
                    continue
                raise last_error from exc
            if response.status_code in RETRYABLE and attempt + 1 < attempts:
                continue
            if response.status_code >= 400:
                raise ProviderError(
                    f"{self.config.name} returned HTTP {response.status_code}: {redact(response.text)}",
                    retryable=response.status_code in RETRYABLE,
                    status_code=response.status_code,
                    provider_name=self.config.name,
                )
            return response
        assert last_error is not None
        raise last_error


def _extract_audio(response: httpx.Response) -> bytes:
    content_type = response.headers.get("content-type", "")
    if "audio" in content_type or content_type.startswith("application/octet-stream"):
        if response.content:
            return response.content
    try:
        body = response.json()
    except ValueError as exc:
        raise ProviderError("Cloudflare did not return JSON or audio bytes.") from exc
    result = body.get("result") if isinstance(body, dict) else None
    encoded = None
    if isinstance(result, dict):
        encoded = result.get("audio")
    elif isinstance(result, str):
        encoded = result
    if isinstance(encoded, str) and encoded:
        try:
            return base64.b64decode(encoded)
        except ValueError as exc:
            raise ProviderError("Cloudflare audio was not valid base64.") from exc
    if body.get("success") is False:
        errors = body.get("errors") or []
        message = errors[0].get("message") if errors and isinstance(errors[0], dict) else "request failed"
        raise ProviderError(redact(str(message)))
    raise ProviderError("Cloudflare response did not include audio.")
