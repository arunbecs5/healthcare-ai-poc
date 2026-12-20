from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ChatMessage:
    role: str
    content: str


@dataclass
class RuntimeConfig:
    provider_id: str
    name: str
    vendor: str
    capability: str
    api_base_url: str
    api_key: str
    model: str
    temperature: float | None
    max_output_tokens: int | None
    timeout_seconds: float
    retry_count: int
    extra: dict = field(default_factory=dict)


@dataclass
class LLMResult:
    text: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int


@dataclass
class TranscriptResult:
    text: str
    language: str | None
    duration_seconds: float | None
    duration_source: str | None
    model: str
    latency_ms: int
    language_confidence: float | None = None


@dataclass
class SpeechResult:
    audio: bytes
    mime_type: str
    duration_seconds: float | None
    duration_source: str | None
    character_count: int
    model: str
    latency_ms: int
    notice: str | None = None


@dataclass
class EmbedResult:
    vectors: list[list[float]]
    model: str
    input_tokens: int | None
    latency_ms: int


@dataclass
class ModelInfo:
    model_id: str
    owned_by: str | None
    guessed_capability: str | None
