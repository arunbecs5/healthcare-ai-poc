from __future__ import annotations

import time
from collections import defaultdict

from fastapi import HTTPException, Request

from app.core.config import get_settings

_hits: dict[str, list[float]] = defaultdict(list)


def _client_key(request: Request, user_id: str | None) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "local")
    return f"{user_id or 'anon'}:{ip}:{request.url.path}"


async def enforce_rate_limit(request: Request, user_id: str | None, limit: int | None = None) -> None:
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return
    cap = limit or 60
    now = time.monotonic()
    key = _client_key(request, user_id)
    window = [stamp for stamp in _hits[key] if now - stamp < 60]
    if len(window) >= cap:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Wait a minute and try again.")
    window.append(now)
    _hits[key] = window


def reset_rate_limit() -> None:
    _hits.clear()
