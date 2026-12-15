from fastapi import APIRouter

from app.api.v1 import auth, chat, health, knowledge, providers, settings, usage, voice

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(providers.router, prefix="/providers", tags=["providers"])
api_router.include_router(knowledge.router, prefix="/knowledge", tags=["knowledge"])
api_router.include_router(chat.router, tags=["chat"])
api_router.include_router(voice.router, prefix="/voice", tags=["voice"])
api_router.include_router(usage.router, prefix="/usage", tags=["usage"])
api_router.include_router(settings.router, prefix="/settings", tags=["settings"])
