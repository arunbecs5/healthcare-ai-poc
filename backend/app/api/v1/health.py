from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db

router = APIRouter()


@router.post("/test/seed")
async def test_seed():
    from fastapi import HTTPException

    if get_settings().environment != "test":
        raise HTTPException(status_code=404, detail="Not found.")
    from app.seed import seed

    await seed()
    return {"ok": True}


@router.get("/health")
async def health(session: AsyncSession = Depends(get_db)):
    settings = get_settings()
    checks = {"database": "unknown", "qdrant": "unknown", "redis": "disabled"}
    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = f"error: {exc.__class__.__name__}"
    try:
        import httpx

        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(settings.qdrant_url.rstrip("/") + "/readyz")
            checks["qdrant"] = "ok" if response.status_code < 500 else f"http {response.status_code}"
    except Exception as exc:
        checks["qdrant"] = f"error: {exc.__class__.__name__}"
    if settings.redis_url:
        try:
            import redis.asyncio as redis

            client = redis.from_url(settings.redis_url)
            await client.ping()
            await client.aclose()
            checks["redis"] = "ok"
        except Exception as exc:
            checks["redis"] = f"error: {exc.__class__.__name__}"
    status = "ok" if checks["database"] == "ok" else "degraded"
    return {
        "status": status,
        "service": "healthcare-voice-assistant",
        "inference": "hosted-apis-only",
        "checks": checks,
    }
