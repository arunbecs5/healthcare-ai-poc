from __future__ import annotations

import json
from typing import Any


def guess_capability(model_id: str) -> str | None:
    mid = model_id.lower()
    if any(token in mid for token in ("whisper", "transcribe", "speech-to-text")):
        return "stt"
    if "embed" in mid:
        return "embedding"
    if any(token in mid for token in ("orpheus", "kokoro", "tts", "melotts", "text-to-speech")):
        return "tts"
    return None


def parse_chat_stream_line(line: str) -> tuple[str | None, dict | None]:
    """Return delta text and a usage object when the provider actually sent one."""
    stripped = line.strip()
    if not stripped.startswith("data:"):
        return None, None
    data = stripped[5:].strip()
    if not data or data == "[DONE]":
        return None, None
    try:
        payload = json.loads(data)
    except json.JSONDecodeError:
        return None, None
    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else None
    choices = payload.get("choices") or []
    if not choices:
        return None, usage
    delta = choices[0].get("delta") or {}
    content = delta.get("content")
    if content is None:
        message = choices[0].get("message") or {}
        content = message.get("content")
    text = content if isinstance(content, str) and content else None
    return text, usage


def usage_tokens(payload: dict[str, Any]) -> tuple[int | None, int | None]:
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return None, None
    prompt = usage.get("prompt_tokens", usage.get("input_tokens"))
    completion = usage.get("completion_tokens", usage.get("output_tokens"))
    return _as_int(prompt), _as_int(completion)


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None
