"""Store management endpoints (tenant-scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response

from app.api.dependencies import DbDep, Principal, PrincipalDep, require_permission
from app.api.rest.v1.schemas import Paginated, StoreIn, StoreOut, StoreUpdate
from app.core.exceptions import AuthorizationError
from app.core.rbac import PermissionCode
from app.services.store_integration_service import StoreIntegrationService
from app.services.store_service import StoreService

router = APIRouter(prefix="/stores", tags=["Stores"])

stores_write = require_permission(PermissionCode.STORES_WRITE)


def _resolve_tenant(principal: Principal) -> uuid.UUID:
    """Derive the tenant id from the principal (never from the client)."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must act via a tenant context.")
    return principal.tenant_id


@router.post("", response_model=StoreOut, status_code=201, dependencies=[Depends(stores_write)])
async def create_store(payload: StoreIn, principal: PrincipalDep, db: DbDep) -> StoreOut:
    """Create a store under the caller's tenant."""
    store = await StoreService(db).create_store(
        _resolve_tenant(principal),
        name=payload.name,
        base_url=payload.base_url,
        platform=payload.platform,
        is_default=payload.is_default,
        settings=payload.settings,
    )
    return StoreOut.model_validate(store)


@router.get("", response_model=Paginated[StoreOut])
async def list_stores(
    principal: PrincipalDep,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    platform: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
) -> Paginated[StoreOut]:
    """List the caller's stores with filters."""
    items, total = await StoreService(db).list_stores(
        _resolve_tenant(principal),
        page=page,
        page_size=page_size,
        platform=platform,
        is_active=is_active,
    )
    return Paginated(
        items=[StoreOut.model_validate(s) for s in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{store_id}", response_model=StoreOut)
async def get_store(store_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> StoreOut:
    """Get a store (tenant ownership enforced)."""
    store = await StoreService(db).get_store(_resolve_tenant(principal), store_id)
    return StoreOut.model_validate(store)


@router.patch("/{store_id}", response_model=StoreOut, dependencies=[Depends(stores_write)])
async def update_store(
    store_id: uuid.UUID, payload: StoreUpdate, principal: PrincipalDep, db: DbDep
) -> StoreOut:
    """Update a store (tenant ownership enforced)."""
    store = await StoreService(db).update_store(
        _resolve_tenant(principal),
        store_id,
        name=payload.name,
        base_url=payload.base_url,
        is_active=payload.is_active,
        is_default=payload.is_default,
    )
    return StoreOut.model_validate(store)


@router.put("/{store_id}/integration", dependencies=[Depends(stores_write)])
async def save_integration(
    store_id: uuid.UUID, payload: dict[str, object], principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Save the Magento integration (base URL + access token, encrypted)."""
    api_base_url = str(payload.get("api_base_url", "")).strip()
    access_token = str(payload.get("access_token", "")).strip()
    if not api_base_url or not access_token:
        raise AuthorizationError("Both api_base_url and access_token are required.")
    integration = await StoreIntegrationService(db).save_credentials(
        store_id,
        _resolve_tenant(principal),
        api_base_url=api_base_url,
        access_token=access_token,
    )
    return {"ok": True, "store_id": integration.store_id}


@router.put("/{store_id}/integration-test", dependencies=[Depends(stores_write)])
async def save_and_test_integration(
    store_id: uuid.UUID, payload: dict[str, object], principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Save credentials then run a live connectivity test."""
    service = StoreIntegrationService(db)
    tenant_id = _resolve_tenant(principal)
    api_base_url = str(payload.get("api_base_url", "")).strip()
    access_token = str(payload.get("access_token", "")).strip()
    if not api_base_url or not access_token:
        raise AuthorizationError("Both api_base_url and access_token are required.")
    await service.save_credentials(
        store_id,
        tenant_id,
        api_base_url=api_base_url,
        access_token=access_token,
    )
    return await service.test_connection(store_id, tenant_id)


@router.get("/{store_id}/integration", dependencies=[Depends(stores_write)])
async def get_integration(
    store_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Masked integration state for a store."""
    result = await StoreIntegrationService(db).get_masked(store_id, _resolve_tenant(principal))
    return result or {"store_id": str(store_id), "credential_masked": None}


@router.post("/{store_id}/integration/test", dependencies=[Depends(stores_write)])
async def test_integration(
    store_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Run a live connectivity test against the configured integration."""
    return await StoreIntegrationService(db).test_connection(store_id, _resolve_tenant(principal))


@router.delete("/{store_id}/integration", status_code=204, dependencies=[Depends(stores_write)])
async def delete_integration(store_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> Response:
    """Remove stored credentials."""
    await StoreIntegrationService(db).delete_credentials(store_id, _resolve_tenant(principal))
    return Response(status_code=204)


@router.post("/{store_id}/widget-key", dependencies=[Depends(stores_write)])
async def rotate_widget_key(
    store_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> dict[str, object]:
    """Rotate the public widget key for a store."""
    store = await StoreService(db).rotate_widget_key(_resolve_tenant(principal), store_id)
    return {"store_id": store.id, "widget_key": store.widget_public_key}


@router.delete("/{store_id}", status_code=204, dependencies=[Depends(stores_write)])
async def delete_store(store_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> Response:
    """Soft-delete a store."""
    await StoreService(db).soft_delete_store(_resolve_tenant(principal), store_id)
    return Response(status_code=204)
