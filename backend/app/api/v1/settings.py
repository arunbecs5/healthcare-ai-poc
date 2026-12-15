from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_roles
from app.db.models import User
from app.db.session import get_db
from app.schemas import SettingsWrite
from app.services.audit import write_audit
from app.services.settings_store import all_settings, set_setting

router = APIRouter()


@router.get("")
async def get_settings_route(
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    session: AsyncSession = Depends(get_db),
):
    values = await all_settings(session)
    values["recording_behavior"] = (
        "Microphone audio is transcribed and then discarded. This build does not write user recordings to disk."
    )
    values["clinical_notice"] = (
        "This proof of concept is not a clinical decision support product. Do not use it for diagnosis, treatment, or triage."
    )
    return values


@router.put("")
async def update_settings(
    body: SettingsWrite,
    user: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db),
):
    if body.chunk_overlap >= body.chunk_size:
        from fastapi import HTTPException

        raise HTTPException(status_code=400, detail="Chunk overlap must be smaller than the chunk size.")
    for key, value in body.model_dump().items():
        await set_setting(session, key, value)
    await write_audit(
        session,
        actor_id=user.id,
        action="settings.update",
        entity_type="system_settings",
        entity_id="runtime",
        detail={"store_user_audio": body.store_user_audio, "monthly_request_quota": body.monthly_request_quota},
    )
    await session.commit()
    return await all_settings(session)
