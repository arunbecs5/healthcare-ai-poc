from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class ProviderWrite(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    vendor: str
    capability: str
    api_base_url: str
    model_name: str = ""
    api_key: str | None = None
    temperature: float | None = None
    max_output_tokens: int | None = None
    timeout_seconds: int = 60
    retry_count: int = 2
    enabled: bool = False
    is_default: bool = False
    is_fallback: bool = False
    extra_config: dict = Field(default_factory=dict)


class PolicyWrite(BaseModel):
    default_provider_id: UUID | None = None
    fallback_provider_id: UUID | None = None
    privacy_fallback_allowed: bool = False


class ChatRequest(BaseModel):
    message: str = ""
    conversation_id: UUID | None = None
    use_rag: bool = True
    top_k: int | None = Field(default=None, ge=1, le=10)
    document_ids: list[UUID] | None = None
    regenerate: bool = False


class VoiceAskRequest(BaseModel):
    text: str
    conversation_id: UUID | None = None
    voice: str | None = None
    use_rag: bool = True
    top_k: int | None = Field(default=None, ge=1, le=10)


class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    voice: str | None = None


class SettingsWrite(BaseModel):
    chunk_size: int = Field(ge=200, le=4000)
    chunk_overlap: int = Field(ge=0, le=1000)
    top_k: int = Field(ge=1, le=10)
    tts_retention_hours: int = Field(ge=0, le=168)
    store_user_audio: bool = False
    autoplay: bool = False
    requests_per_minute: int = Field(ge=1, le=600)
    monthly_request_quota: int = Field(ge=0, le=1000000)


class UsageQuery(BaseModel):
    preset: str = "7d"
    start: datetime | None = None
    end: datetime | None = None
