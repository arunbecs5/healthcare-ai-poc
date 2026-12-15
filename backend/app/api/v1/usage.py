from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_roles
from app.db.models import User
from app.db.session import get_db
from app.services.usage_stats import resolve_window, usage_by_provider, usage_logs, usage_summary

router = APIRouter()


def _window(preset: str, start: datetime | None, end: datetime | None):
    try:
        return resolve_window(preset, start, end)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/summary")
async def summary(
    preset: str = Query(default="7d"),
    start: datetime | None = None,
    end: datetime | None = None,
    _user: User = Depends(require_roles("admin", "operator")),
    session: AsyncSession = Depends(get_db),
):
    window = _window(preset, start, end)
    return await usage_summary(session, *window)


@router.get("/providers")
async def providers(
    preset: str = Query(default="7d"),
    start: datetime | None = None,
    end: datetime | None = None,
    _user: User = Depends(require_roles("admin", "operator")),
    session: AsyncSession = Depends(get_db),
):
    window = _window(preset, start, end)
    return await usage_by_provider(session, *window)


@router.get("/logs")
async def logs(
    preset: str = Query(default="7d"),
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(require_roles("admin", "operator")),
    session: AsyncSession = Depends(get_db),
):
    window = _window(preset, start, end)
    return await usage_logs(session, *window, limit, offset)
