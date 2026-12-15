from __future__ import annotations

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import AIProvider, AIProviderSetting, SystemSetting, User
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
    for capability in ("llm", "stt", "tts", "embedding"):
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
        spec = VENDORS[template["vendor"]]
        session.add(
            AIProvider(
                name=template["name"],
                vendor=template["vendor"],
                capability=template["capability"],
                api_base_url=spec.default_base_url,
                model_name=template.get("model_name") or spec.default_models.get(template["capability"], ""),
                temperature=0.2 if template["capability"] == "llm" else None,
                max_output_tokens=800 if template["capability"] == "llm" else None,
                timeout_seconds=60,
                retry_count=2,
                enabled=False,
                is_default=False,
                is_fallback=False,
                extra_config=template["extra_config"],
                status="unconfigured",
            )
        )


if __name__ == "__main__":
    import asyncio

    asyncio.run(seed())
