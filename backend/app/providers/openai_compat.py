from __future__ import annotations

import asyncio
import time
from typing import AsyncIterator

import httpx

from app.core.encryption import redact
from app.providers.audio_util import SPEECH_LIMIT_NOTICE, concat_wavs, spoken_excerpt, split_for_tts, wav_duration_seconds
from app.providers.catalog import VendorSpec
from app.providers.errors import CapabilityNotSupported, ProviderError
from app.providers.parsing import guess_capability, parse_chat_stream_line, usage_tokens
from app.providers.types import (
    ChatMessage,
    EmbedResult,
    LLMResult,
    ModelInfo,
    RuntimeConfig,
    SpeechResult,
    TranscriptResult,
)

RETRYABLE = {408, 409, 425, 429, 500, 502, 503, 504}
WHISPER_LANGUAGES = (
    {"code": "en", "name": "English"},
    {"code": "es", "name": "Spanish"},
    {"code": "fr", "name": "French"},
    {"code": "de", "name": "German"},
    {"code": "hi", "name": "Hindi"},
    {"code": "ta", "name": "Tamil"},
    {"code": "ar", "name": "Arabic"},
    {"code": "zh", "name": "Chinese"},
)


class OpenAICompatibleAdapter:
    """Adapter for hosted APIs that follow the OpenAI chat, embeddings, and audio schemas.

    Streaming speech and streaming transcription are intentionally unsupported.
    Callers must not describe those providers as real-time audio streams.
    """

    def __init__(self, config: RuntimeConfig, spec: VendorSpec, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.config = config
        self.spec = spec
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        read_timeout = float(self.config.timeout_seconds)
        connect_timeout = float(self.config.extra.get("connect_timeout_seconds") or min(10.0, read_timeout))
        timeout = httpx.Timeout(read_timeout, connect=connect_timeout)
        return httpx.AsyncClient(timeout=timeout, transport=self._transport)

    def _retry_delay(self, attempt: int, response: httpx.Response | None = None) -> float:
        backoff = float(self.config.extra.get("retry_backoff_seconds") or 1.0)
        delay = backoff * (2 ** attempt)
        if response is not None:
            retry_after = response.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                delay = max(delay, float(retry_after))
        return min(delay, 30.0)

    def _headers(self, *, json_body: bool = True) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self.config.api_key}"}
        if json_body:
            headers["Content-Type"] = "application/json"
        if self.config.vendor == "openrouter":
            headers["HTTP-Referer"] = str(self.config.extra.get("http_referer") or "http://localhost:8080")
            headers["X-Title"] = str(self.config.extra.get("app_title") or "Healthcare Voice Assistant POC")
        return headers

    def _url(self, path: str) -> str:
        return self.config.api_base_url.rstrip("/") + "/" + path.lstrip("/")

    def _require(self, capability: str) -> None:
        spec_capabilities = set(self.spec.capabilities)
        if "llm" in spec_capabilities:
            spec_capabilities.add("summary")
        if capability not in spec_capabilities and self.spec.key != "openai_compatible":
            raise CapabilityNotSupported(
                f"{self.spec.display_name} is not configured for {capability} in this POC.",
                provider_name=self.config.name,
            )
        allowed = {self.config.capability}
        if self.config.capability == "summary":
            allowed.add("llm")
        if capability not in allowed:
            raise CapabilityNotSupported(
                f"Provider '{self.config.name}' is a {self.config.capability} configuration, not {capability}.",
                provider_name=self.config.name,
            )

    async def _request(self, method: str, path: str, *, json_body: dict | None = None, files=None, data=None) -> httpx.Response:
        attempts = max(0, self.config.retry_count) + 1
        last_error: ProviderError | None = None
        for attempt in range(attempts):
            try:
                async with self._client() as client:
                    response = await client.request(
                        method,
                        self._url(path),
                        headers=self._headers(json_body=json_body is not None),
                        json=json_body,
                        files=files,
                        data=data,
                    )
            except httpx.TimeoutException as exc:
                last_error = ProviderError(
                    f"{self.config.name} timed out.",
                    retryable=True,
                    provider_name=self.config.name,
                )
                if attempt + 1 < attempts:
                    await asyncio.sleep(self._retry_delay(attempt))
                    continue
                raise last_error from exc
            except httpx.HTTPError as exc:
                last_error = ProviderError(
                    redact(f"{self.config.name} could not be reached: {exc}"),
                    retryable=True,
                    provider_name=self.config.name,
                )
                if attempt + 1 < attempts:
                    await asyncio.sleep(self._retry_delay(attempt))
                    continue
                raise last_error from exc
            if response.status_code in RETRYABLE and attempt + 1 < attempts:
                await asyncio.sleep(self._retry_delay(attempt, response))
                continue
            if response.status_code >= 400:
                retryable = response.status_code in RETRYABLE
                detail = redact(response.text or response.reason_phrase)
                raise ProviderError(
                    f"{self.config.name} returned HTTP {response.status_code}: {detail}",
                    retryable=retryable,
                    status_code=response.status_code,
                    provider_name=self.config.name,
                )
            return response
        assert last_error is not None
        raise last_error

    async def generate(self, messages: list[ChatMessage]) -> LLMResult:
        self._require("llm")
        started = time.perf_counter()
        payload = self._chat_payload(messages, stream=False)
        try:
            response = await self._request("POST", "/chat/completions", json_body=payload)
        except ProviderError as exc:
            if exc.status_code == 400 and "max_completion_tokens" in str(exc) and "max_tokens" in payload:
                payload.pop("max_tokens", None)
                payload["max_completion_tokens"] = self.config.max_output_tokens or 800
                response = await self._request("POST", "/chat/completions", json_body=payload)
            else:
                raise
        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderError(
                f"{self.config.name} returned a response that could not be read.",
                provider_name=self.config.name,
            ) from exc
        if not isinstance(body, dict):
            raise ProviderError(
                f"{self.config.name} returned a response that could not be read.",
                provider_name=self.config.name,
            )
        text = _message_text(body)
        if not str(text).strip():
            raise ProviderError(
                f"{self.config.name} returned an empty response.",
                provider_name=self.config.name,
            )
        prompt_tokens, completion_tokens = usage_tokens(body)
        return LLMResult(
            text=text,
            model=str(body.get("model") or self.config.model),
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    async def generate_stream(self, messages: list[ChatMessage]) -> AsyncIterator[tuple[str | None, dict | None, int]]:
        self._require("llm")
        if not self.spec.supports_llm_stream:
            raise CapabilityNotSupported(
                f"{self.spec.display_name} does not expose streamed chat in this adapter.",
                provider_name=self.config.name,
            )
        payload = self._chat_payload(messages, stream=True)
        started = time.perf_counter()
        try:
            async with self._client() as client:
                async with client.stream(
                    "POST",
                    self._url("/chat/completions"),
                    headers=self._headers(),
                    json=payload,
                ) as response:
                    if response.status_code >= 400:
                        raw = redact((await response.aread()).decode("utf-8", errors="replace"))
                        retryable = response.status_code in RETRYABLE
                        raise ProviderError(
                            f"{self.config.name} returned HTTP {response.status_code}: {raw}",
                            retryable=retryable,
                            status_code=response.status_code,
                            provider_name=self.config.name,
                        )
                    async for line in response.aiter_lines():
                        text, usage = parse_chat_stream_line(line)
                        if text is None and usage is None:
                            continue
                        yield text, usage, int((time.perf_counter() - started) * 1000)
        except ProviderError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.config.name} timed out.", retryable=True, provider_name=self.config.name) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                redact(f"{self.config.name} could not be reached: {exc}"),
                retryable=True,
                provider_name=self.config.name,
            ) from exc

    async def embed(self, texts: list[str]) -> EmbedResult:
        self._require("embedding")
        started = time.perf_counter()
        response = await self._request(
            "POST",
            "/embeddings",
            json_body={"model": self.config.model, "input": texts, "encoding_format": "float"},
        )
        body = response.json()
        rows = body.get("data")
        if not isinstance(rows, list):
            raise ProviderError(f"{self.config.name} did not return embedding vectors.", provider_name=self.config.name)
        ordered = sorted(rows, key=lambda item: item.get("index", 0))
        vectors: list[list[float]] = []
        for item in ordered:
            vector = item.get("embedding")
            if not isinstance(vector, list):
                raise ProviderError(
                    f"{self.config.name} returned a non-numeric embedding. Base64 embeddings are not accepted.",
                    provider_name=self.config.name,
                )
            vectors.append([float(value) for value in vector])
        if len(vectors) != len(texts):
            raise ProviderError(
                f"{self.config.name} returned {len(vectors)} vectors for {len(texts)} inputs.",
                provider_name=self.config.name,
            )
        prompt_tokens, _ = usage_tokens(body)
        return EmbedResult(
            vectors=vectors,
            model=str(body.get("model") or self.config.model),
            input_tokens=prompt_tokens,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    async def transcribe(self, audio: bytes, filename: str, mime_type: str, language: str | None) -> TranscriptResult:
        self._require("stt")
        started = time.perf_counter()
        data = {"model": self.config.model, "response_format": "verbose_json"}
        if language:
            data["language"] = language
        files = {"file": (filename or "speech.webm", audio, mime_type or "application/octet-stream")}
        try:
            response = await self._request("POST", "/audio/transcriptions", files=files, data=data)
        except ProviderError as exc:
            if exc.status_code == 400:
                data["response_format"] = "json"
                response = await self._request("POST", "/audio/transcriptions", files=files, data=data)
            else:
                raise
        body = response.json()
        text = body.get("text")
        if not isinstance(text, str):
            raise ProviderError(f"{self.config.name} did not return a transcript.", provider_name=self.config.name)
        duration = body.get("duration")
        duration_value = float(duration) if isinstance(duration, (int, float)) and not isinstance(duration, bool) else None
        confidence = body.get("language_probability")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
            confidence = body.get("language_confidence")
        confidence_value = (
            float(confidence)
            if isinstance(confidence, (int, float)) and not isinstance(confidence, bool) and 0 <= float(confidence) <= 1
            else None
        )
        return TranscriptResult(
            text=text.strip(),
            language=body.get("language") if isinstance(body.get("language"), str) else language,
            duration_seconds=duration_value,
            duration_source="provider_reported" if duration_value is not None else None,
            model=self.config.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            language_confidence=confidence_value,
        )

    async def synthesize(self, text: str, voice: str | None) -> SpeechResult:
        self._require("tts")
        limit = self._tts_limit()
        parts = split_for_tts(text, limit)
        if not parts:
            raise ProviderError("There is no text to synthesize.", provider_name=self.config.name)
        selected_voice = voice or self.config.extra.get("voice") or (self.spec.voices[0] if self.spec.voices else None)
        if self.spec.key == "groq" and not selected_voice:
            selected_voice = "autumn"
        started = time.perf_counter()
        blobs: list[bytes] = []
        spoken_chars = 0
        notice: str | None = None
        mime = "audio/wav" if (self.spec.tts_response_format or "wav") == "wav" else "audio/mpeg"
        response_format = self.spec.tts_response_format or self.config.extra.get("response_format") or "wav"

        async def _one(part: str) -> None:
            nonlocal mime, spoken_chars
            payload: dict = {"model": self.config.model, "input": part, "response_format": response_format}
            if selected_voice:
                payload["voice"] = selected_voice
            response = await self._request("POST", "/audio/speech", json_body=payload)
            content_type = response.headers.get("content-type", "")
            if "mpeg" in content_type or "mp3" in content_type:
                mime = "audio/mpeg"
            elif "wav" in content_type or response_format == "wav":
                mime = "audio/wav"
            blobs.append(response.content)
            spoken_chars += len(part)

        for part in parts:
            try:
                await _one(part)
            except ProviderError as exc:
                if exc.status_code != 429:
                    raise
                if blobs:
                    notice = SPEECH_LIMIT_NOTICE
                    break
                opening = spoken_excerpt(text)
                if not opening or opening == part:
                    raise
                await _one(opening)
                notice = SPEECH_LIMIT_NOTICE
                break
        if mime == "audio/wav":
            audio = concat_wavs(blobs)
            duration = wav_duration_seconds(audio)
            duration_source = "measured_from_audio" if duration is not None else None
        elif len(blobs) == 1:
            audio = blobs[0]
            duration = None
            duration_source = None
        else:
            raise ProviderError(
                "This speech model returned multiple audio chunks that are not WAV, so they cannot be joined safely. "
                "Shorten the answer or choose a WAV speech model.",
                provider_name=self.config.name,
            )
        return SpeechResult(
            audio=audio,
            mime_type=mime,
            duration_seconds=duration,
            duration_source=duration_source,
            character_count=spoken_chars or len(text),
            model=self.config.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            notice=notice,
        )

    async def synthesize_stream(self, text: str, voice: str | None) -> AsyncIterator[bytes]:
        raise CapabilityNotSupported(
            f"{self.config.name} returns a complete audio file. This adapter does not expose streamed speech.",
            provider_name=self.config.name,
        )
        yield b""  # pragma: no cover

    async def supported_voices(self) -> list[str]:
        extra = self.config.extra.get("voices")
        if isinstance(extra, list) and extra:
            return [str(item) for item in extra]
        return list(self.spec.voices)

    async def supported_languages(self) -> list[dict]:
        if self.config.capability == "stt":
            return list(WHISPER_LANGUAGES)
        if self.config.capability == "tts":
            model = (self.config.model or "").lower()
            if "orpheus-v1-english" in model or model.endswith("kokoro-82m") or "kokoro" in model:
                return [{"code": "en", "name": "English", "note": "This configured speech model speaks English only."}]
            return [{"code": "en", "name": "English", "note": "Additional languages depend on the selected model."}]
        return []

    async def get_model_info(self) -> list[ModelInfo]:
        if not self.spec.supports_model_list:
            raise CapabilityNotSupported(
                f"{self.spec.display_name} does not provide an OpenAI-style model list.",
                provider_name=self.config.name,
            )
        response = await self._request("GET", "/models", json_body=None)
        # GET with json_body None omits content-type json. _request uses json_body is not None.
        body = response.json()
        rows = body.get("data", body if isinstance(body, list) else [])
        models: list[ModelInfo] = []
        if isinstance(rows, list):
            for item in rows:
                if isinstance(item, str):
                    model_id = item
                    owned = None
                elif isinstance(item, dict) and item.get("id"):
                    model_id = str(item["id"])
                    owned = item.get("owned_by")
                else:
                    continue
                models.append(ModelInfo(model_id=model_id, owned_by=owned if isinstance(owned, str) else None, guessed_capability=guess_capability(model_id)))
        return models

    async def test_connection(self) -> str:
        if self.config.capability in {"llm", "summary"}:
            result = await self.generate([ChatMessage(role="user", content="Reply with the single word OK.")])
            return f"Chat responded using model {result.model}."
        if self.config.capability == "embedding":
            result = await self.embed(["ping"])
            width = len(result.vectors[0]) if result.vectors else 0
            return f"Embeddings responded with dimension {width}."
        if self.config.capability == "tts":
            result = await self.synthesize("Hello.", self.config.extra.get("voice"))
            return f"Speech returned {len(result.audio)} bytes of {result.mime_type}."
        if self.config.capability == "stt":
            models = await self.get_model_info()
            return (
                f"Credential accepted. Model list returned {len(models)} models. "
                "Transcription was not executed, because a connection test does not upload audio."
            )
        raise CapabilityNotSupported("This provider capability cannot be tested.", provider_name=self.config.name)

    def _chat_payload(self, messages: list[ChatMessage], *, stream: bool) -> dict:
        payload: dict = {
            "model": self.config.model,
            "messages": [{"role": item.role, "content": item.content} for item in messages],
            "temperature": 0.2 if self.config.temperature is None else self.config.temperature,
            "max_tokens": self.config.max_output_tokens or 800,
        }
        if stream:
            payload["stream"] = True
        return payload

    def _tts_limit(self) -> int | None:
        override = self.config.extra.get("max_input_chars")
        if override is None:
            return self.spec.tts_max_chars
        try:
            value = int(override)
        except (TypeError, ValueError):
            return self.spec.tts_max_chars
        if value <= 0:
            return None
        return value


def _message_text(body: dict) -> str:
    choices = body.get("choices") or []
    if not choices:
        raise ProviderError("The language model returned no choices.")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        if parts:
            return "".join(parts)
    raise ProviderError("The language model response did not include text content.")
