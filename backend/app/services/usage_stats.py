from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AIUsageLog


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def resolve_window(preset: str, start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    now = datetime.now(timezone.utc)
    if preset == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0), now
    if preset == "7d":
        return now - timedelta(days=7), now
    if preset == "30d":
        return now - timedelta(days=30), now
    if preset == "custom":
        if start is None or end is None:
            raise ValueError("A custom range needs a start and an end.")
        start = _as_utc(start)
        end = _as_utc(end)
        if start > end:
            raise ValueError("The start date must be before the end date.")
        return start, end
    raise ValueError("Use today, 7d, 30d, or custom.")


async def usage_summary(session: AsyncSession, start: datetime, end: datetime) -> dict:
    filters = (AIUsageLog.created_at >= start, AIUsageLog.created_at <= end)
    capability_rows = (
        await session.execute(
            select(
                AIUsageLog.capability,
                func.count().label("requests"),
                func.sum(AIUsageLog.input_tokens).label("input_tokens"),
                func.sum(AIUsageLog.output_tokens).label("output_tokens"),
                func.sum(AIUsageLog.audio_seconds).label("audio_seconds"),
                func.avg(AIUsageLog.latency_ms).label("avg_latency"),
                func.sum(case((AIUsageLog.status == "failed", 1), else_=0)).label("failed"),
                func.sum(AIUsageLog.estimated_cost_usd).label("estimated_cost"),
                func.sum(case((AIUsageLog.estimated_cost_usd.is_(None), 1), else_=0)).label("unpriced"),
            )
            .where(*filters)
            .group_by(AIUsageLog.capability)
        )
    ).all()
    by_capability = {row.capability: _capability_row(row) for row in capability_rows}
    totals = (
        await session.execute(
            select(
                func.count().label("requests"),
                func.sum(AIUsageLog.input_tokens).label("input_tokens"),
                func.sum(AIUsageLog.output_tokens).label("output_tokens"),
                func.sum(AIUsageLog.audio_seconds).label("audio_seconds"),
                func.sum(AIUsageLog.estimated_cost_usd).label("estimated_cost"),
                func.sum(case((AIUsageLog.status == "failed", 1), else_=0)).label("failed"),
                func.sum(case((AIUsageLog.estimated_cost_usd.is_(None), 1), else_=0)).label("unpriced"),
            ).where(*filters)
        )
    ).one()
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "cost_label": "Estimated from configured list prices. This is not an invoice. Calls without a price or without provider usage are excluded.",
        "totals": {
            "requests": int(totals.requests or 0),
            "input_tokens": _nullable_int(totals.input_tokens),
            "output_tokens": _nullable_int(totals.output_tokens),
            "audio_seconds": _nullable_float(totals.audio_seconds),
            "estimated_cost_usd": _nullable_float(totals.estimated_cost),
            "failed_requests": int(totals.failed or 0),
            "unpriced_requests": int(totals.unpriced or 0),
        },
        "capabilities": by_capability,
        "llm_requests": by_capability.get("llm", {}).get("requests", 0),
        "stt_requests": by_capability.get("stt", {}).get("requests", 0),
        "tts_requests": by_capability.get("tts", {}).get("requests", 0),
        "embedding_requests": by_capability.get("embedding", {}).get("requests", 0),
        "average_llm_latency_ms": by_capability.get("llm", {}).get("average_latency_ms"),
        "average_transcription_latency_ms": by_capability.get("stt", {}).get("average_latency_ms"),
        "average_speech_latency_ms": by_capability.get("tts", {}).get("average_latency_ms"),
    }


async def usage_by_provider(session: AsyncSession, start: datetime, end: datetime) -> list[dict]:
    rows = (
        await session.execute(
            select(
                AIUsageLog.provider_name,
                AIUsageLog.model_name,
                AIUsageLog.capability,
                func.count().label("requests"),
                func.sum(AIUsageLog.input_tokens).label("input_tokens"),
                func.sum(AIUsageLog.output_tokens).label("output_tokens"),
                func.sum(AIUsageLog.audio_seconds).label("audio_seconds"),
                func.sum(AIUsageLog.estimated_cost_usd).label("estimated_cost"),
                func.sum(case((AIUsageLog.status == "failed", 1), else_=0)).label("failed"),
                func.avg(AIUsageLog.latency_ms).label("avg_latency"),
            )
            .where(AIUsageLog.created_at >= start, AIUsageLog.created_at <= end)
            .group_by(AIUsageLog.provider_name, AIUsageLog.model_name, AIUsageLog.capability)
            .order_by(func.count().desc())
        )
    ).all()
    return [
        {
            "provider_name": row.provider_name,
            "model_name": row.model_name,
            "capability": row.capability,
            "requests": int(row.requests or 0),
            "input_tokens": _nullable_int(row.input_tokens),
            "output_tokens": _nullable_int(row.output_tokens),
            "audio_seconds": _nullable_float(row.audio_seconds),
            "estimated_cost_usd": _nullable_float(row.estimated_cost),
            "failed_requests": int(row.failed or 0),
            "average_latency_ms": _nullable_float(row.avg_latency),
        }
        for row in rows
    ]


async def usage_logs(session: AsyncSession, start: datetime, end: datetime, limit: int, offset: int) -> dict:
    filters = (AIUsageLog.created_at >= start, AIUsageLog.created_at <= end)
    total = await session.scalar(select(func.count()).select_from(AIUsageLog).where(*filters))
    rows = (
        await session.scalars(
            select(AIUsageLog).where(*filters).order_by(AIUsageLog.created_at.desc()).limit(limit).offset(offset)
        )
    ).all()
    return {
        "total": int(total or 0),
        "items": [
            {
                "id": str(row.id),
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "capability": row.capability,
                "operation": row.operation,
                "provider_name": row.provider_name,
                "model_name": row.model_name,
                "status": row.status,
                "input_tokens": row.input_tokens,
                "output_tokens": row.output_tokens,
                "audio_seconds": row.audio_seconds,
                "character_count": row.character_count,
                "estimated_cost_usd": float(row.estimated_cost_usd) if row.estimated_cost_usd is not None else None,
                "cost_basis": row.cost_basis,
                "latency_ms": row.latency_ms,
                "error_detail": row.error_detail,
                "used_fallback": row.used_fallback,
                "fallback_from_name": row.fallback_from_name,
            }
            for row in rows
        ],
    }


def _capability_row(row) -> dict:
    return {
        "requests": int(row.requests or 0),
        "input_tokens": _nullable_int(row.input_tokens),
        "output_tokens": _nullable_int(row.output_tokens),
        "audio_seconds": _nullable_float(row.audio_seconds),
        "average_latency_ms": _nullable_float(row.avg_latency),
        "failed_requests": int(row.failed or 0),
        "estimated_cost_usd": _nullable_float(row.estimated_cost),
        "unpriced_requests": int(row.unpriced or 0),
    }


def _nullable_int(value) -> int | None:
    if value is None:
        return None
    return int(value)


def _nullable_float(value) -> float | None:
    if value is None:
        return None
    return round(float(value), 6)
