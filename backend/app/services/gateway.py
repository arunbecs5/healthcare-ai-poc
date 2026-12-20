from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import decrypt_secret, redact
from app.db.models import AIProvider, AIProviderCredential, AIProviderSetting, AIUsageLog, ProviderHealthLog, utcnow
from app.providers.errors import CapabilityNotSupported, FallbackNotPermitted, ProviderError
from app.providers.factory import build_adapter
from app.providers.types import ChatMessage, EmbedResult, LLMResult, RuntimeConfig, SpeechResult, TranscriptResult
from app.services.costs import estimate_cost
from app.services.settings_store import get_setting


@dataclass
class GatewayCall:
    result: object
    provider: RuntimeConfig
    used_fallback: bool
    estimated_cost_usd: float | None
    cost_basis: str


class AIGateway:
    async def resolve(self, session: AsyncSession, capability: str) -> tuple[RuntimeConfig | None, RuntimeConfig | None, bool]:
        policy = await session.scalar(select(AIProviderSetting).where(AIProviderSetting.capability == capability))
        if policy is None or policy.default_provider_id is None:
            return None, None, False
        primary = await self._runtime(session, policy.default_provider_id, capability)
        fallback = None
        if policy.fallback_provider_id and policy.fallback_provider_id != policy.default_provider_id:
            fallback = await self._runtime(session, policy.fallback_provider_id, capability)
        return primary, fallback, bool(policy.privacy_fallback_allowed)

    async def chat(
        self,
        session: AsyncSession,
        user_id: UUID | None,
        messages: list[ChatMessage],
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        timeout_seconds: float | None = None,
        allow_fallback: bool = True,
    ) -> GatewayCall:
        async def generate(adapter):
            if max_output_tokens:
                adapter.config.max_output_tokens = max_output_tokens
            if temperature is not None:
                adapter.config.temperature = temperature
            if timeout_seconds is not None:
                adapter.config.timeout_seconds = timeout_seconds
            return await adapter.generate(messages)

        return await self._run(session, user_id, "llm", "chat", generate, allow_fallback=allow_fallback)

    async def summarize(
        self,
        session: AsyncSession,
        user_id: UUID | None,
        messages: list[ChatMessage],
        max_output_tokens: int | None = None,
    ) -> GatewayCall:
        async def generate(adapter):
            if max_output_tokens:
                adapter.config.max_output_tokens = max_output_tokens
            return await adapter.generate(messages)

        return await self._run(session, user_id, "summary", "summary", generate)

    async def embed(self, session: AsyncSession, user_id: UUID | None, texts: list[str], operation: str = "embed") -> GatewayCall:
        return await self._run(session, user_id, "embedding", operation, lambda adapter: adapter.embed(texts))

    async def transcribe(
        self,
        session: AsyncSession,
        user_id: UUID | None,
        audio: bytes,
        filename: str,
        mime_type: str,
        language: str | None,
    ) -> GatewayCall:
        return await self._run(
            session,
            user_id,
            "stt",
            "transcribe",
            lambda adapter: adapter.transcribe(audio, filename, mime_type, language),
        )

    async def synthesize(
        self,
        session: AsyncSession,
        user_id: UUID | None,
        text: str,
        voice: str | None,
        model: str | None = None,
    ) -> GatewayCall:
        async def generate(adapter):
            if model:
                adapter.config.model = model
            return await adapter.synthesize(text, voice)

        return await self._run(session, user_id, "tts", "synthesize", generate)

    async def _run(
        self,
        session: AsyncSession,
        user_id: UUID | None,
        capability: str,
        operation: str,
        call,
        allow_fallback: bool = True,
    ) -> GatewayCall:
        await self._enforce_quota(session)
        primary, fallback, privacy = await self.resolve(session, capability)
        if primary is None:
            raise ProviderError(f"No enabled {capability} provider with an API key is selected.", retryable=False)
        try:
            result = await call(build_adapter(primary))
        except (ProviderError, CapabilityNotSupported) as exc:
            await self._log(
                session,
                capability=capability,
                operation=operation,
                provider=primary,
                status="failed",
                error=exc,
                user_id=user_id,
                result=None,
            )
            if not allow_fallback or not getattr(exc, "retryable", False) or fallback is None:
                raise
            if not privacy:
                raise FallbackNotPermitted(
                    "The primary provider failed after its retry policy. A fallback provider is configured, "
                    "but administrator policy does not allow switching providers for this workload."
                ) from exc
            try:
                result = await call(build_adapter(fallback))
            except (ProviderError, CapabilityNotSupported) as fallback_exc:
                await self._log(
                    session,
                    capability=capability,
                    operation=operation,
                    provider=fallback,
                    status="failed",
                    error=fallback_exc,
                    user_id=user_id,
                    result=None,
                    used_fallback=True,
                    fallback_from_name=primary.name,
                )
                raise
            cost, basis = await self._log(
                session,
                capability=capability,
                operation=operation,
                provider=fallback,
                status="success",
                error=None,
                user_id=user_id,
                result=result,
                used_fallback=True,
                fallback_from_name=primary.name,
            )
            return GatewayCall(result, fallback, True, cost, basis)
        cost, basis = await self._log(
            session,
            capability=capability,
            operation=operation,
            provider=primary,
            status="success",
            error=None,
            user_id=user_id,
            result=result,
        )
        return GatewayCall(result, primary, False, cost, basis)

    async def _runtime(self, session: AsyncSession, provider_id: UUID, capability: str) -> RuntimeConfig | None:
        provider = await session.get(AIProvider, provider_id)
        if provider is None or not provider.enabled or provider.capability != capability:
            return None
        credential = await session.scalar(
            select(AIProviderCredential).where(AIProviderCredential.provider_id == provider.id)
        )
        if credential is None:
            return None
        try:
            secret = decrypt_secret(credential.encrypted_secret)
        except ValueError as exc:
            provider.status = "error"
            provider.last_error = str(exc)
            return None
        extra = dict(provider.extra_config or {})
        timeout_seconds = float(provider.timeout_seconds)
        retry_count = provider.retry_count
        if capability == "summary":
            from app.core.config import get_settings

            settings = get_settings()
            timeout_seconds = float(settings.summary_timeout_seconds or timeout_seconds)
            retry_count = settings.summary_max_retries
            extra["connect_timeout_seconds"] = settings.summary_connect_timeout_seconds
            extra["retry_backoff_seconds"] = settings.summary_retry_backoff_seconds
        return RuntimeConfig(
            provider_id=str(provider.id),
            name=provider.name,
            vendor=provider.vendor,
            capability=provider.capability,
            api_base_url=provider.api_base_url,
            api_key=secret,
            model=provider.model_name,
            temperature=provider.temperature,
            max_output_tokens=provider.max_output_tokens,
            timeout_seconds=timeout_seconds,
            retry_count=retry_count,
            extra=extra,
        )

    async def _enforce_quota(self, session: AsyncSession) -> None:
        raw = await get_setting(session, "monthly_request_quota", 0)
        try:
            quota = int(raw or 0)
        except (TypeError, ValueError):
            quota = 0
        if quota <= 0:
            return
        start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        count = await session.scalar(
            select(func.count()).select_from(AIUsageLog).where(AIUsageLog.created_at >= start, AIUsageLog.operation != "test")
        )
        if count is not None and int(count) >= quota:
            raise HTTPException(status_code=429, detail="The monthly AI request quota is reached.")

    async def _log(
        self,
        session: AsyncSession,
        *,
        capability: str,
        operation: str,
        provider: RuntimeConfig,
        status: str,
        error: Exception | None,
        user_id: UUID | None,
        result,
        used_fallback: bool = False,
        fallback_from_name: str | None = None,
    ) -> tuple[float | None, str]:
        input_tokens, output_tokens, audio_seconds, character_count, latency, model = _metrics(result)
        cost, basis = (None, "unavailable")
        if status == "success":
            cost, basis = estimate_cost(
                provider.extra,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                audio_seconds=audio_seconds,
                character_count=character_count,
            )
        else:
            basis = "unavailable"
        session.add(
            AIUsageLog(
                capability=capability,
                operation=operation,
                provider_id=UUID(provider.provider_id),
                provider_name=provider.name,
                model_name=model or provider.model,
                status=status,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                audio_seconds=audio_seconds,
                character_count=character_count,
                estimated_cost_usd=cost,
                cost_basis=basis,
                latency_ms=latency,
                error_detail=redact(str(error)) if error else None,
                used_fallback=used_fallback,
                fallback_from_name=fallback_from_name,
                user_id=user_id,
            )
        )
        session.add(
            ProviderHealthLog(
                provider_id=UUID(provider.provider_id),
                success=status == "success",
                latency_ms=latency,
                detail=None if error is None else redact(str(error)),
            )
        )
        stored = await session.get(AIProvider, UUID(provider.provider_id))
        if stored is not None:
            stored.status = "active" if status == "success" else "error"
            stored.last_error = None if error is None else redact(str(error))
            stored.updated_at = utcnow()
        return cost, basis


def _metrics(result) -> tuple[int | None, int | None, float | None, int | None, int | None, str | None]:
    if isinstance(result, LLMResult):
        return result.input_tokens, result.output_tokens, None, None, result.latency_ms, result.model
    if isinstance(result, EmbedResult):
        return result.input_tokens, None, None, None, result.latency_ms, result.model
    if isinstance(result, TranscriptResult):
        return None, None, result.duration_seconds, len(result.text), result.latency_ms, result.model
    if isinstance(result, SpeechResult):
        return None, None, result.duration_seconds, result.character_count, result.latency_ms, result.model
    return None, None, None, None, None, None
