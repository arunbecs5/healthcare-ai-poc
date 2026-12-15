from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import client_ip, require_roles
from app.db.models import User
from app.db.session import get_db
from app.providers.catalog import vendor_public
from app.providers.errors import ProviderError
from app.schemas import PolicyWrite, ProviderWrite
from app.services import providers_admin

router = APIRouter()


def _payload(body: ProviderWrite) -> dict:
    return body.model_dump()


@router.get("/vendors")
async def vendors(_user: User = Depends(require_roles("admin"))):
    return vendor_public()


@router.get("/policies")
async def policies(_user: User = Depends(require_roles("admin")), session: AsyncSession = Depends(get_db)):
    return await providers_admin.list_policies(session)


@router.put("/policies/{capability}")
async def update_policy(
    capability: str,
    body: PolicyWrite,
    user: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db),
):
    try:
        result = await providers_admin.update_policy(session, capability, body.model_dump(), user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    return result


@router.get("")
async def list_providers(_user: User = Depends(require_roles("admin")), session: AsyncSession = Depends(get_db)):
    rows = await providers_admin.list_providers(session)
    return [providers_admin.public_provider(row) for row in rows]


@router.post("")
async def create_provider(
    body: ProviderWrite,
    request: Request,
    user: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db),
):
    try:
        provider = await providers_admin.create_provider(session, _payload(body), user.id, client_ip(request))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    stored = await providers_admin.get_provider(session, provider.id)
    return providers_admin.public_provider(stored or provider)


@router.put("/{provider_id}")
async def update_provider(
    provider_id: UUID,
    body: ProviderWrite,
    request: Request,
    user: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db),
):
    provider = await providers_admin.get_provider(session, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider was not found.")
    try:
        await providers_admin.update_provider(session, provider, _payload(body), user.id, client_ip(request))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await session.commit()
    stored = await providers_admin.get_provider(session, provider_id)
    return providers_admin.public_provider(stored or provider)


@router.delete("/{provider_id}")
async def delete_provider(
    provider_id: UUID,
    request: Request,
    user: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db),
):
    provider = await providers_admin.get_provider(session, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider was not found.")
    await providers_admin.delete_provider(session, provider, user.id, client_ip(request))
    await session.commit()
    return {"ok": True}


@router.post("/{provider_id}/test")
async def test_provider(
    provider_id: UUID,
    _user: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db),
):
    provider = await providers_admin.get_provider(session, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider was not found.")
    try:
        result = await providers_admin.test_provider(session, provider)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ProviderError as exc:
        await session.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    await session.commit()
    return result


@router.get("/{provider_id}/models")
async def provider_models(
    provider_id: UUID,
    _user: User = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_db),
):
    provider = await providers_admin.get_provider(session, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider was not found.")
    try:
        models = await providers_admin.list_models(session, provider)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    await session.commit()
    return models
