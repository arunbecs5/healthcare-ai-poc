from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SystemSetting, utcnow

DEFAULTS: dict[str, object] = {
    "chunk_size": 1000,
    "chunk_overlap": 150,
    "top_k": 5,
    "tts_retention_hours": 24,
    "store_user_audio": False,
    "autoplay": False,
    "requests_per_minute": 60,
    "monthly_request_quota": 0,
    "active_collection": None,
    "active_vector_size": None,
}


async def get_setting(session: AsyncSession, key: str, default: object = None) -> object:
    row = await session.scalar(select(SystemSetting).where(SystemSetting.key == key))
    if row is None:
        return DEFAULTS.get(key, default)
    if isinstance(row.value, dict) and "value" in row.value:
        return row.value["value"]
    return default


async def set_setting(session: AsyncSession, key: str, value: object) -> None:
    row = await session.scalar(select(SystemSetting).where(SystemSetting.key == key))
    payload = {"value": value}
    if row is None:
        session.add(SystemSetting(key=key, value=payload))
    else:
        row.value = payload
        row.updated_at = utcnow()


async def all_settings(session: AsyncSession) -> dict[str, object]:
    rows = (await session.scalars(select(SystemSetting))).all()
    found = {row.key: row.value.get("value") if isinstance(row.value, dict) else None for row in rows}
    merged = dict(DEFAULTS)
    merged.update({key: value for key, value in found.items() if key in found})
    return merged
