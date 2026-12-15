from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.db.session import get_session_factory
from app.services.audio_store import purge_expired


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if settings.run_startup_hooks:
        Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
        Path(settings.audio_dir).mkdir(parents=True, exist_ok=True)
        from app.seed import seed

        await seed()
        async with get_session_factory()() as session:
            await purge_expired(session)
            await session.commit()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Healthcare Voice Assistant POC",
        summary="Hosted-AI proof of concept. Not for diagnosis, treatment, or triage.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router, prefix="/api/v1")

    @app.get("/")
    async def root():
        return {
            "service": "healthcare-voice-assistant",
            "docs": "/docs",
            "inference": "hosted-apis-only",
            "clinical_use": False,
        }

    return app


app = create_app()
