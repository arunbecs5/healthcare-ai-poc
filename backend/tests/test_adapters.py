import base64
import io
import json
import wave

import httpx

from app.providers.catalog import get_vendor
from app.providers.cloudflare import CloudflareTTSAdapter
from app.providers.openai_compat import OpenAICompatibleAdapter
from app.providers.types import ChatMessage, RuntimeConfig


def _config(vendor: str, capability: str, model: str) -> RuntimeConfig:
    spec = get_vendor(vendor)
    return RuntimeConfig(
        provider_id="00000000-0000-0000-0000-000000000001",
        name=spec.display_name,
        vendor=vendor,
        capability=capability,
        api_base_url=spec.default_base_url,
        api_key="gsk_test_secret_value",
        model=model,
        temperature=0.2,
        max_output_tokens=32,
        timeout_seconds=5,
        retry_count=0,
        extra={},
    )


def _wav() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * 40)
    return buffer.getvalue()


async def test_groq_chat_parses_usage_and_hides_key_from_url():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer gsk_test_secret_value"
        assert "gsk_test_secret_value" not in str(request.url)
        return httpx.Response(
            200,
            json={
                "model": "llama-test",
                "choices": [{"message": {"content": "OK"}}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 1},
            },
        )

    adapter = OpenAICompatibleAdapter(_config("groq", "llm", "llama-test"), get_vendor("groq"), httpx.MockTransport(handler))
    result = await adapter.generate([ChatMessage(role="user", content="Reply with OK")])
    assert result.text == "OK"
    assert result.input_tokens == 4
    assert result.output_tokens == 1


async def test_groq_orpheus_chunks_over_200_characters():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        body = request.read()
        assert b"gsk_test_secret_value" not in body
        return httpx.Response(200, content=_wav(), headers={"content-type": "audio/wav"})

    adapter = OpenAICompatibleAdapter(
        _config("groq", "tts", "canopylabs/orpheus-v1-english"),
        get_vendor("groq"),
        httpx.MockTransport(handler),
    )
    result = await adapter.synthesize("This is a spoken sentence. " * 20, "autumn")
    assert calls["count"] >= 2
    assert result.mime_type == "audio/wav"
    assert result.duration_seconds is not None
    assert result.duration_source == "measured_from_audio"
    assert result.notice is None


async def test_orpheus_speaks_an_opening_when_the_full_answer_is_rate_limited():
    spoken: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.read())
        if len(payload["input"]) > 48:
            return httpx.Response(429, json={"error": {"message": "Rate limit reached"}})
        spoken.append(payload["input"])
        return httpx.Response(200, content=_wav(), headers={"content-type": "audio/wav"})

    adapter = OpenAICompatibleAdapter(
        _config("groq", "tts", "canopylabs/orpheus-v1-english"),
        get_vendor("groq"),
        httpx.MockTransport(handler),
    )
    result = await adapter.synthesize("This is a long spoken answer about the lobby drill. " * 12, "autumn")
    assert result.notice is not None
    assert "daily limit" in result.notice
    assert result.mime_type == "audio/wav"
    assert len(result.audio) > 0
    assert spoken and len(spoken[0]) <= 48


async def test_orpheus_keeps_audio_when_a_later_chunk_hits_the_limit():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(200, content=_wav(), headers={"content-type": "audio/wav"})
        return httpx.Response(429, json={"error": {"message": "Rate limit reached"}})

    adapter = OpenAICompatibleAdapter(
        _config("groq", "tts", "canopylabs/orpheus-v1-english"),
        get_vendor("groq"),
        httpx.MockTransport(handler),
    )
    result = await adapter.synthesize("Please speak this training sentence. " * 12, "autumn")
    assert calls["count"] == 2
    assert result.notice is not None
    assert len(result.audio) > 0


async def test_transcription_keeps_duration_null_when_provider_omits_it():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "Where is the Oak Training Desk?"})

    adapter = OpenAICompatibleAdapter(
        _config("groq", "stt", "whisper-large-v3-turbo"),
        get_vendor("groq"),
        httpx.MockTransport(handler),
    )
    result = await adapter.transcribe(b"abc", "speech.webm", "audio/webm", "en")
    assert result.text.startswith("Where is")
    assert result.duration_seconds is None
    assert result.language_confidence is None


async def test_transcription_omits_language_when_auto_detect_is_requested():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content
        return httpx.Response(200, json={"text": "எனக்கு காய்ச்சல்", "language": "ta"})

    adapter = OpenAICompatibleAdapter(
        _config("groq", "stt", "whisper-large-v3-turbo"),
        get_vendor("groq"),
        httpx.MockTransport(handler),
    )
    result = await adapter.transcribe(b"abc", "speech.webm", "audio/webm", None)
    assert b'name="language"' not in seen["body"]
    assert result.language == "ta"
    assert result.language_confidence is None


async def test_embeddings_and_cloudflare_audio():
    def embed(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2, 0.3]}], "model": "embed"})

    adapter = OpenAICompatibleAdapter(
        _config("together", "embedding", "BAAI/bge-base-en-v1.5"),
        get_vendor("together"),
        httpx.MockTransport(embed),
    )
    embedded = await adapter.embed(["amber crane badge"])
    assert embedded.vectors == [[0.1, 0.2, 0.3]]
    assert embedded.input_tokens is None

    encoded = base64.b64encode(b"not-really-mp3").decode()

    def speech(request: httpx.Request) -> httpx.Response:
        assert "/accounts/acct123/ai/run/" in str(request.url)
        return httpx.Response(200, json={"success": True, "result": {"audio": encoded}})

    config = _config("cloudflare", "tts", "@cf/myshell-ai/melotts")
    config.extra = {"account_id": "acct123"}
    cloudflare = CloudflareTTSAdapter(config, get_vendor("cloudflare"), httpx.MockTransport(speech))
    spoken = await cloudflare.synthesize("Hello.", None)
    assert spoken.audio == b"not-really-mp3"
    assert spoken.duration_seconds is None
    try:
        await cloudflare.synthesize_stream("Hello.", None).__anext__()
    except Exception as exc:
        assert "complete audio file" in str(exc)


async def test_groq_embedding_capability_is_not_assumed():
    spec = get_vendor("groq")
    assert "embedding" not in spec.capabilities
    assert spec.supports_tts_stream is False
    assert spec.supports_stt_stream is False
    assert get_vendor("cloudflare").deprecated is True
