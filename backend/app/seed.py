from __future__ import annotations

from sqlalchemy import select

from app.core.config import get_settings
from app.core.encryption import encrypt_secret, secret_hint
from app.core.security import hash_password
from app.db.models import AIProvider, AIProviderCredential, AIProviderSetting, PatientSimulationCase, SystemSetting, User
from app.services.patient_simulation_cases import SAMPLE_CASES
from app.db.session import get_session_factory
from app.providers.catalog import VENDORS
from app.services.settings_store import DEFAULTS, set_setting

TEMPLATES = [
    {
        "name": "Groq chat",
        "vendor": "groq",
        "capability": "llm",
        "extra_config": {
            "list_price": {
                "source": "Enter the current public list price for the selected model. None is seeded for Llama 3.3 because the price was not pinned in this POC.",
                "as_of": "2026-12-15",
            }
        },
    },
    {
        "name": "Groq Whisper",
        "vendor": "groq",
        "capability": "stt",
        "extra_config": {
            "list_price": {
                "source": "Groq public price card for whisper-large-v3-turbo. Editable estimate, not an invoice.",
                "as_of": "2026-12-15",
                "per_audio_hour": 0.04,
            }
        },
    },
    {
        "name": "Groq Orpheus",
        "vendor": "groq",
        "capability": "tts",
        "extra_config": {
            "voice": "autumn",
            "list_price": {
                "source": "Groq public price card for canopylabs/orpheus-v1-english. Editable estimate, not an invoice.",
                "as_of": "2026-12-15",
                "per_million_characters": 22,
            }
        },
    },
    {"name": "Together chat", "vendor": "together", "capability": "llm", "extra_config": {}},
    {"name": "Together embeddings", "vendor": "together", "capability": "embedding", "extra_config": {}},
    {"name": "Hugging Face chat", "vendor": "huggingface", "capability": "llm", "extra_config": {}},
    {
        "name": "MedGemma text",
        "vendor": "huggingface",
        "capability": "llm",
        "model_name": "google/medgemma-27b-text-it",
        "extra_config": {
            "note": (
                "Text-only MedGemma on the Hugging Face router. Save a Hugging Face token and accept the "
                "Health AI Developer Foundation terms on the model page before enabling it. "
                "This chat API cannot see CT, MRI, or X-ray images. Mark this row as the default LLM when "
                "medical education questions should use MedGemma instead of the current default."
            )
        },
    },
    {
        "name": "Groq summary",
        "vendor": "groq",
        "capability": "summary",
        "model_name": "openai/gpt-oss-120b",
        "extra_config": {
            "note": (
                "Hosted summary model for the doctor-facing clinical review draft. "
                "The default uses the working Groq chat model because the configured MedGemma router does not serve MedGemma. "
                "Set SUMMARY_API_BASE_URL, SUMMARY_MODEL, and SUMMARY_API_KEY to use a deployed hosted MedGemma endpoint instead. "
                "If generation fails, the consultation keeps the transcript and offers retry."
            )
        },
    },
    {"name": "Hugging Face embeddings", "vendor": "huggingface", "capability": "embedding", "extra_config": {}},
    {"name": "Hugging Face Whisper", "vendor": "huggingface", "capability": "stt", "extra_config": {}},
    {
        "name": "Hugging Face Kokoro",
        "vendor": "huggingface",
        "capability": "tts",
        "extra_config": {"voice": "af_heart"},
    },
    {
        "name": "OpenRouter chat",
        "vendor": "openrouter",
        "capability": "llm",
        "extra_config": {"http_referer": "http://localhost:8080", "app_title": "Healthcare Voice Assistant POC"},
    },
    {"name": "Fireworks chat", "vendor": "fireworks", "capability": "llm", "extra_config": {}},
    {"name": "Fireworks embeddings", "vendor": "fireworks", "capability": "embedding", "extra_config": {}},
    {
        "name": "Cloudflare MeloTTS",
        "vendor": "cloudflare",
        "capability": "tts",
        "extra_config": {
            "account_id": "",
            "lang": "en",
            "list_price": {
                "source": "Cloudflare Workers AI public unit price for MeloTTS. The model was deprecated on 2026-11-20. Estimate only.",
                "as_of": "2026-12-15",
                "per_audio_minute": 0.000205,
            },
        },
    },
]


async def seed() -> None:
    factory = get_session_factory()
    async with factory() as session:
        await _seed_users(session)
        await _seed_settings(session)
        await _seed_providers(session)
        await _configure_summary_provider(session)
        await _seed_simulation_cases(session)
        await session.commit()


async def _seed_users(session) -> None:
    settings = get_settings()
    users = [
        (settings.admin_email, settings.admin_name, settings.admin_password, "admin"),
        ("operator@northwind-poc.local", "POC Operator", settings.operator_password, "operator"),
        ("viewer@northwind-poc.local", "POC Viewer", settings.viewer_password, "viewer"),
    ]
    for email, name, password, role in users:
        existing = await session.scalar(select(User).where(User.email == email.lower()))
        if existing:
            continue
        session.add(
            User(
                email=email.lower(),
                full_name=name,
                password_hash=hash_password(password),
                role=role,
                is_active=True,
            )
        )


async def _seed_settings(session) -> None:
    for key, value in DEFAULTS.items():
        row = await session.scalar(select(SystemSetting).where(SystemSetting.key == key))
        if row is None:
            await set_setting(session, key, value)
    for capability in ("llm", "stt", "tts", "embedding", "summary"):
        policy = await session.scalar(select(AIProviderSetting).where(AIProviderSetting.capability == capability))
        if policy is None:
            session.add(AIProviderSetting(capability=capability, privacy_fallback_allowed=False))


async def _seed_providers(session) -> None:
    for template in TEMPLATES:
        existing = await session.scalar(
            select(AIProvider).where(AIProvider.name == template["name"], AIProvider.vendor == template["vendor"])
        )
        if existing:
            continue
        if template["capability"] == "summary":
            summary_existing = await session.scalar(select(AIProvider).where(AIProvider.capability == "summary"))
            if summary_existing is not None:
                continue
        spec = VENDORS[template["vendor"]]
        session.add(
            AIProvider(
                name=template["name"],
                vendor=template["vendor"],
                capability=template["capability"],
                api_base_url=spec.default_base_url,
                model_name=template.get("model_name") or spec.default_models.get(template["capability"], ""),
                temperature=0.2 if template["capability"] in {"llm", "summary"} else None,
                max_output_tokens=2048 if template["capability"] == "summary" else (800 if template["capability"] == "llm" else None),
                timeout_seconds=60,
                retry_count=2,
                enabled=False,
                is_default=False,
                is_fallback=False,
                extra_config=template["extra_config"],
                status="unconfigured",
            )
        )


async def _seed_simulation_cases(session) -> None:
    import json

    for item in SAMPLE_CASES:
        existing = await session.scalar(select(PatientSimulationCase).where(PatientSimulationCase.case_name == item["case_name"]))
        if existing:
            continue
        session.add(
            PatientSimulationCase(
                case_name=item["case_name"],
                difficulty_level=item["difficulty_level"],
                patient_name=item["patient_name"],
                patient_age=item["patient_age"],
                patient_gender=item["patient_gender"],
                visible_description=item["visible_description"],
                encrypted_hidden_case_context=encrypt_secret(json.dumps(item["hidden_case_context"])),
                encrypted_patient_persona=encrypt_secret(item["patient_persona"]),
                encrypted_expected_diagnosis=encrypt_secret(item["expected_diagnosis"]),
                encrypted_evaluation_rubric=encrypt_secret(item["evaluation_rubric"]),
                specialty=item.get("specialty") or "general",
                language=item.get("language") or "en",
            )
        )


async def _configure_summary_provider(session) -> None:
    settings = get_settings()
    await session.flush()
    provider = await session.scalar(select(AIProvider).where(AIProvider.capability == "summary", AIProvider.is_default.is_(True)))
    if provider is None:
        provider = await session.scalar(select(AIProvider).where(AIProvider.capability == "summary"))
    if provider is None:
        return
    endpoint = settings.summary_api_base_url or settings.medgemma_endpoint_url
    model_id = settings.summary_model or settings.medgemma_model_id
    api_key = settings.summary_api_key or settings.medgemma_api_key
    vendor = (settings.medgemma_provider or "").strip().lower()
    explicit_hosted_summary = bool(endpoint or model_id or api_key or vendor)
    if explicit_hosted_summary:
        source = await session.scalar(select(AIProvider).where(AIProvider.name == "MedGemma text"))
        if vendor and vendor in VENDORS:
            provider.vendor = vendor
            if not endpoint:
                provider.api_base_url = VENDORS[vendor].default_base_url
        if endpoint:
            provider.api_base_url = endpoint
        if model_id:
            provider.model_name = model_id
        elif not provider.model_name and source is not None:
            provider.model_name = source.model_name
    else:
        groq = await session.scalar(select(AIProvider).where(AIProvider.name == "Groq chat"))
        provider.name = "Groq summary"
        provider.vendor = "groq"
        provider.api_base_url = groq.api_base_url if groq and groq.api_base_url else VENDORS["groq"].default_base_url
        provider.model_name = groq.model_name if groq and groq.model_name else "openai/gpt-oss-120b"
        provider.extra_config = {
            **(provider.extra_config or {}),
            "note": (
                "Hosted summary model for the doctor-facing clinical review draft. "
                "This uses the working Groq model because the Hugging Face router does not serve MedGemma. "
                "Set SUMMARY_API_BASE_URL to a deployed hosted MedGemma endpoint to switch back."
            ),
        }
    provider.timeout_seconds = settings.summary_timeout_seconds
    provider.retry_count = settings.summary_max_retries
    credential = await session.scalar(select(AIProviderCredential).where(AIProviderCredential.provider_id == provider.id))
    if api_key:
        settings_key = api_key
        if credential is None:
            session.add(
                AIProviderCredential(
                    provider_id=provider.id,
                    encrypted_secret=encrypt_secret(settings_key),
                    hint=secret_hint(settings_key),
                )
            )
        else:
            credential.encrypted_secret = encrypt_secret(settings_key)
            credential.hint = secret_hint(settings_key)
        provider.enabled = True
        provider.status = "configured"
    elif not explicit_hosted_summary:
        groq = await session.scalar(select(AIProvider).where(AIProvider.name == "Groq chat"))
        groq_credential = None
        if groq is not None:
            groq_credential = await session.scalar(
                select(AIProviderCredential).where(AIProviderCredential.provider_id == groq.id)
            )
        if groq_credential is not None:
            if credential is None:
                session.add(
                    AIProviderCredential(
                        provider_id=provider.id,
                        encrypted_secret=groq_credential.encrypted_secret,
                        hint=groq_credential.hint,
                    )
                )
            else:
                credential.encrypted_secret = groq_credential.encrypted_secret
                credential.hint = groq_credential.hint
            provider.enabled = True
            provider.status = "configured"
    policy = await session.scalar(select(AIProviderSetting).where(AIProviderSetting.capability == "summary"))
    if policy is None:
        policy = AIProviderSetting(capability="summary", privacy_fallback_allowed=False)
        session.add(policy)
        await session.flush()
    policy.default_provider_id = provider.id
    provider.is_default = True
    provider.enabled = True if provider.status == "configured" or provider.enabled else provider.enabled
    if settings.summary_fallback_model:
        provider.extra_config = {**(provider.extra_config or {}), "explicit_fallback_model": settings.summary_fallback_model}


if __name__ == "__main__":
    import asyncio

    asyncio.run(seed())
