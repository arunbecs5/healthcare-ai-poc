from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import AudioGenerationLog, utcnow
from app.providers.types import SpeechResult
from app.services.settings_store import get_setting


async def store_speech(
    session: AsyncSession,
    speech: SpeechResult,
    *,
    provider_id: str | None,
    provider_name: str,
    voice: str | None,
) -> tuple[AudioGenerationLog, str | None]:
    retention = int(await get_setting(session, "tts_retention_hours", 24) or 0)
    row = AudioGenerationLog(
        provider_id=UUID(provider_id) if provider_id else None,
        provider_name=provider_name,
        model_name=speech.model,
        voice=voice,
        audio_format=speech.mime_type,
        byte_size=len(speech.audio),
        duration_seconds=speech.duration_seconds,
        duration_source=speech.duration_source,
        character_count=speech.character_count,
        user_recording=False,
    )
    encoded = None
    if retention > 0:
        session.add(row)
        await session.flush()
        directory = Path(get_settings().audio_dir)
        directory.mkdir(parents=True, exist_ok=True)
        extension = "wav" if "wav" in speech.mime_type else "mp3"
        path = directory / f"{row.id}.{extension}"
        path.write_bytes(speech.audio)
        row.storage_path = str(path)
        row.expires_at = utcnow() + timedelta(hours=retention)
    else:
        import base64

        session.add(row)
        await session.flush()
        encoded = base64.b64encode(speech.audio).decode("ascii")
        row.expires_at = utcnow()
        row.deleted_at = utcnow()
    return row, encoded


async def read_audio(session: AsyncSession, audio_id: UUID) -> tuple[bytes, str] | None:
    row = await session.get(AudioGenerationLog, audio_id)
    if row is None or row.user_recording or row.deleted_at is not None:
        return None
    if row.expires_at and row.expires_at < utcnow():
        return None
    if not row.storage_path:
        return None
    path = Path(row.storage_path)
    if not path.exists():
        return None
    return path.read_bytes(), row.audio_format


async def purge_expired(session: AsyncSession) -> int:
    now = utcnow()
    rows = (
        await session.scalars(
            select(AudioGenerationLog).where(
                AudioGenerationLog.expires_at.is_not(None),
                AudioGenerationLog.expires_at < now,
                AudioGenerationLog.deleted_at.is_(None),
            )
        )
    ).all()
    removed = 0
    for row in rows:
        if row.storage_path:
            path = Path(row.storage_path)
            if path.exists():
                path.unlink()
            row.storage_path = None
        row.deleted_at = now
        removed += 1
    return removed
