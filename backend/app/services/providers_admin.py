from __future__ import annotations

import time
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.encryption import decrypt_secret, encrypt_secret, redact, secret_hint
from app.db.models import (
    AIProvider,
    AIProviderCredential,
    AIProviderModel,
    AIProviderSetting,
    AIUsageLog,
    ProviderHealthLog,
    utcnow,
)
from app.providers.catalog import get_vendor
from app.providers.factory import build_adapter
from app.providers.types import RuntimeConfig
from app.services.audit import write_audit

FORBIDDEN_EXTRA = {"api_key", "apikey", "secret", "token", "password", "authorization"}
CAPABILITIES = {"llm", "stt", "tts", "embedding", "summary"}


def public_provider(provider: AIProvider) -> dict:
    spec = get_vendor(provider.vendor)
    credential = provider.credential
    return {
        "id": str(provider.id),
        "name": provider.name,
        "vendor": provider.vendor,
        "vendor_label": spec.display_name,
        "capability": provider.capability,
        "api_base_url": provider.api_base_url,
        "model_name": provider.model_name,
        "temperature": provider.temperature,
        "max_output_tokens": provider.max_output_tokens,
        "timeout_seconds": provider.timeout_seconds,
        "retry_count": provider.retry_count,
        "enabled": provider.enabled,
        "is_default": provider.is_default,
        "is_fallback": provider.is_fallback,
        "extra_config": provider.extra_config or {},
        "status": provider.status,
        "last_error": provider.last_error,
        "has_api_key": credential is not None,
        "api_key_hint": credential.hint if credential else None,
        "supported_capabilities": list(spec.capabilities),
        "voices": list(spec.voices),
        "tts_max_chars": spec.tts_max_chars,
        "supports_llm_stream": spec.supports_llm_stream,
        "supports_tts_stream": spec.supports_tts_stream,
        "supports_stt_stream": spec.supports_stt_stream,
        "deprecated": spec.deprecated,
        "notes": spec.notes,
        "created_at": provider.created_at.isoformat() if provider.created_at else None,
        "updated_at": provider.updated_at.isoformat() if provider.updated_at else None,
    }


def _clean_extra(extra: dict | None) -> dict:
    cleaned = dict(extra or {})
    for key in list(cleaned):
        if key.lower() in FORBIDDEN_EXTRA:
            raise ValueError("Store the API key in the API key field. It is encrypted separately and is not returned to the browser.")
    return cleaned


def _validate(payload: dict, existing: AIProvider | None) -> None:
    spec = get_vendor(payload["vendor"])
    if payload["capability"] not in CAPABILITIES:
        raise ValueError("Capability must be llm, stt, tts, or embedding.")
    if payload["vendor"] != "openai_compatible" and payload["capability"] not in spec.capabilities:
        raise ValueError(f"{spec.display_name} is not available for {payload['capability']} in this POC.")
    if not payload["api_base_url"].startswith("https://"):
        raise ValueError("The API endpoint must start with https://.")
    if payload["capability"] == "llm":
        if payload.get("temperature") is not None and not 0 <= float(payload["temperature"]) <= 2:
            raise ValueError("Temperature must be between 0 and 2.")
        if payload.get("max_output_tokens") is not None and not 1 <= int(payload["max_output_tokens"]) <= 8192:
            raise ValueError("Maximum output tokens must be between 1 and 8192.")
    if not 5 <= int(payload["timeout_seconds"]) <= 180:
        raise ValueError("Timeout must be between 5 and 180 seconds.")
    if not 0 <= int(payload["retry_count"]) <= 5:
        raise ValueError("Retry count must be between 0 and 5.")
    if payload["is_default"] and payload["is_fallback"]:
        raise ValueError("A provider cannot be both the default and the fallback for a capability.")
    has_key = bool(payload.get("api_key")) or (existing and existing.credential is not None)
    if payload["enabled"] and not has_key:
        raise ValueError("Add an API key before enabling this provider.")
    if payload["enabled"] and not str(payload.get("model_name") or "").strip():
        raise ValueError("Choose a model before enabling this provider.")
    if payload["vendor"] == "cloudflare" and payload["capability"] == "tts":
        account = str((payload.get("extra_config") or {}).get("account_id") or "").strip()
        if payload["enabled"] and not account:
            raise ValueError("Cloudflare text-to-speech needs an account id in extra settings.")


async def list_providers(session: AsyncSession) -> list[AIProvider]:
    stmt = select(AIProvider).options(selectinload(AIProvider.credential)).order_by(AIProvider.capability, AIProvider.name)
    return list((await session.scalars(stmt)).all())


async def get_provider(session: AsyncSession, provider_id: uuid.UUID) -> AIProvider | None:
    stmt = select(AIProvider).options(selectinload(AIProvider.credential)).where(AIProvider.id == provider_id)
    return await session.scalar(stmt)


async def create_provider(session: AsyncSession, payload: dict, actor_id: uuid.UUID, ip: str | None) -> AIProvider:
    _validate(payload, None)
    provider = AIProvider(
        name=payload["name"].strip(),
        vendor=payload["vendor"],
        capability=payload["capability"],
        api_base_url=payload["api_base_url"].rstrip("/"),
        model_name=payload.get("model_name") or "",
        temperature=payload.get("temperature"),
        max_output_tokens=payload.get("max_output_tokens"),
        timeout_seconds=int(payload["timeout_seconds"]),
        retry_count=int(payload["retry_count"]),
        enabled=bool(payload["enabled"]),
        extra_config=_clean_extra(payload.get("extra_config")),
        status="unconfigured" if not payload.get("api_key") else "ready",
    )
    session.add(provider)
    await session.flush()
    if payload.get("api_key"):
        await _store_key(session, provider, payload["api_key"])
    await _apply_roles(session, provider, bool(payload["is_default"]), bool(payload["is_fallback"]))
    await write_audit(
        session,
        actor_id=actor_id,
        action="provider.create",
        entity_type="ai_provider",
        entity_id=str(provider.id),
        detail={"name": provider.name, "vendor": provider.vendor, "capability": provider.capability},
        ip_address=ip,
    )
    await session.flush()
    return provider


async def update_provider(session: AsyncSession, provider: AIProvider, payload: dict, actor_id: uuid.UUID, ip: str | None) -> AIProvider:
    _validate(payload, provider)
    provider.name = payload["name"].strip()
    provider.vendor = payload["vendor"]
    provider.capability = payload["capability"]
    provider.api_base_url = payload["api_base_url"].rstrip("/")
    provider.model_name = payload.get("model_name") or ""
    provider.temperature = payload.get("temperature")
    provider.max_output_tokens = payload.get("max_output_tokens")
    provider.timeout_seconds = int(payload["timeout_seconds"])
    provider.retry_count = int(payload["retry_count"])
    provider.enabled = bool(payload["enabled"])
    provider.extra_config = _clean_extra(payload.get("extra_config"))
    provider.updated_at = utcnow()
    if payload.get("api_key"):
        await _store_key(session, provider, payload["api_key"])
    await _apply_roles(session, provider, bool(payload["is_default"]), bool(payload["is_fallback"]))
    await write_audit(
        session,
        actor_id=actor_id,
        action="provider.update",
        entity_type="ai_provider",
        entity_id=str(provider.id),
        detail={"name": provider.name, "enabled": provider.enabled, "key_updated": bool(payload.get("api_key"))},
        ip_address=ip,
    )
    return provider


async def _store_key(session: AsyncSession, provider: AIProvider, api_key: str) -> None:
    secret = api_key.strip()
    if len(secret) < 8:
        raise ValueError("The API key looks too short.")
    encrypted = encrypt_secret(secret)
    hint = secret_hint(secret)
    existing = await session.scalar(select(AIProviderCredential).where(AIProviderCredential.provider_id == provider.id))
    if existing is None:
        session.add(AIProviderCredential(provider_id=provider.id, encrypted_secret=encrypted, hint=hint))
    else:
        existing.encrypted_secret = encrypted
        existing.hint = hint
        existing.updated_at = utcnow()
    if provider.status == "unconfigured":
        provider.status = "ready"


async def delete_provider(session: AsyncSession, provider: AIProvider, actor_id: uuid.UUID, ip: str | None) -> None:
    policies = (await session.scalars(select(AIProviderSetting))).all()
    for policy in policies:
        if policy.default_provider_id == provider.id:
            policy.default_provider_id = None
        if policy.fallback_provider_id == provider.id:
            policy.fallback_provider_id = None
    await write_audit(
        session,
        actor_id=actor_id,
        action="provider.delete",
        entity_type="ai_provider",
        entity_id=str(provider.id),
        detail={"name": provider.name},
        ip_address=ip,
    )
    await session.delete(provider)


async def _apply_roles(session: AsyncSession, provider: AIProvider, is_default: bool, is_fallback: bool) -> None:
    policy = await session.scalar(select(AIProviderSetting).where(AIProviderSetting.capability == provider.capability))
    if policy is None:
        policy = AIProviderSetting(capability=provider.capability, privacy_fallback_allowed=False)
        session.add(policy)
        await session.flush()
    others = (
        await session.scalars(select(AIProvider).where(AIProvider.capability == provider.capability, AIProvider.id != provider.id))
    ).all()
    if is_default:
        for other in others:
            other.is_default = False
        provider.is_default = True
        provider.is_fallback = False
        if policy.fallback_provider_id == provider.id:
            policy.fallback_provider_id = None
        policy.default_provider_id = provider.id
    else:
        provider.is_default = False
        if policy.default_provider_id == provider.id:
            policy.default_provider_id = None
    if is_fallback and not is_default:
        for other in others:
            other.is_fallback = False
        provider.is_fallback = True
        policy.fallback_provider_id = provider.id
    elif not is_fallback:
        provider.is_fallback = False
        if policy.fallback_provider_id == provider.id:
            policy.fallback_provider_id = None
    policy.updated_at = utcnow()


async def list_policies(session: AsyncSession) -> list[dict]:
    rows = (await session.scalars(select(AIProviderSetting).order_by(AIProviderSetting.capability))).all()
    return [
        {
            "capability": row.capability,
            "default_provider_id": str(row.default_provider_id) if row.default_provider_id else None,
            "fallback_provider_id": str(row.fallback_provider_id) if row.fallback_provider_id else None,
            "privacy_fallback_allowed": row.privacy_fallback_allowed,
        }
        for row in rows
    ]


async def update_policy(session: AsyncSession, capability: str, payload: dict, actor_id: uuid.UUID) -> dict:
    if capability not in CAPABILITIES:
        raise ValueError("Unknown capability.")
    policy = await session.scalar(select(AIProviderSetting).where(AIProviderSetting.capability == capability))
    if policy is None:
        policy = AIProviderSetting(capability=capability)
        session.add(policy)
    default_id = payload.get("default_provider_id")
    fallback_id = payload.get("fallback_provider_id")
    if default_id and fallback_id and str(default_id) == str(fallback_id):
        raise ValueError("Choose different providers for default and fallback.")
    providers = (await session.scalars(select(AIProvider).where(AIProvider.capability == capability))).all()
    by_id = {str(item.id): item for item in providers}
    if default_id and str(default_id) not in by_id:
        raise ValueError("The default provider does not belong to this capability.")
    if fallback_id and str(fallback_id) not in by_id:
        raise ValueError("The fallback provider does not belong to this capability.")
    for item in providers:
        item.is_default = bool(default_id) and str(item.id) == str(default_id)
        item.is_fallback = bool(fallback_id) and str(item.id) == str(fallback_id)
    policy.default_provider_id = uuid.UUID(str(default_id)) if default_id else None
    policy.fallback_provider_id = uuid.UUID(str(fallback_id)) if fallback_id else None
    policy.privacy_fallback_allowed = bool(payload.get("privacy_fallback_allowed"))
    policy.updated_at = utcnow()
    await write_audit(
        session,
        actor_id=actor_id,
        action="provider.policy",
        entity_type="ai_provider_settings",
        entity_id=capability,
        detail={"privacy_fallback_allowed": policy.privacy_fallback_allowed},
        ip_address=None,
    )
    return {
        "capability": capability,
        "default_provider_id": str(policy.default_provider_id) if policy.default_provider_id else None,
        "fallback_provider_id": str(policy.fallback_provider_id) if policy.fallback_provider_id else None,
        "privacy_fallback_allowed": policy.privacy_fallback_allowed,
    }


async def test_provider(session: AsyncSession, provider: AIProvider) -> dict:
    if provider.credential is None:
        raise ValueError("Save an API key before testing this provider.")
    started = time.perf_counter()
    config = _runtime_from(provider)
    adapter = build_adapter(config)
    try:
        message = await adapter.test_connection()
        success = True
        detail = message
    except Exception as exc:
        success = False
        detail = redact(str(exc))
    latency = int((time.perf_counter() - started) * 1000)
    provider.status = "active" if success else "error"
    provider.last_error = None if success else detail
    provider.updated_at = utcnow()
    session.add(ProviderHealthLog(provider_id=provider.id, success=success, latency_ms=latency, detail=detail[:500]))
    session.add(
        AIUsageLog(
            capability=provider.capability,
            operation="test",
            provider_id=provider.id,
            provider_name=provider.name,
            model_name=provider.model_name,
            status="success" if success else "failed",
            latency_ms=latency,
            error_detail=None if success else detail[:500],
            cost_basis="unavailable",
        )
    )
    return {"success": success, "latency_ms": latency, "message": detail}


async def list_models(session: AsyncSession, provider: AIProvider) -> list[dict]:
    if provider.credential is None:
        raise ValueError("Save an API key before listing models.")
    adapter = build_adapter(_runtime_from(provider))
    models = await adapter.get_model_info()
    await session.execute(
        AIProviderModel.__table__.delete().where(AIProviderModel.provider_id == provider.id)
    )
    published = []
    for item in models:
        row = AIProviderModel(
            provider_id=provider.id,
            model_id=item.model_id[:200],
            display_name=item.model_id[:200],
            guessed_capability=item.guessed_capability,
            metadata_json={"owned_by": item.owned_by} if item.owned_by else {},
        )
        session.add(row)
        published.append(
            {
                "model_id": item.model_id,
                "guessed_capability": item.guessed_capability,
                "owned_by": item.owned_by,
            }
        )
    return published


def _runtime_from(provider: AIProvider) -> RuntimeConfig:
    secret = decrypt_secret(provider.credential.encrypted_secret)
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
        timeout_seconds=float(provider.timeout_seconds),
        retry_count=provider.retry_count,
        extra=provider.extra_config or {},
    )
