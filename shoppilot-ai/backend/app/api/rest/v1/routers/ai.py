"""AI provider + model registry endpoints (tenant-scoped).

Every response masks credentials; plaintext keys are never returned.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm.attributes import NO_VALUE  # type: ignore[attr-defined]

from app.ai.providers.registry import provider_types
from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.api.rest.v1.schemas import Paginated
from app.api.rest.v1.schemas_ai import (
    ConnectionTestOut,
    ModelIn,
    ModelOut,
    ModelUpdate,
    ProviderIn,
    ProviderOut,
    ProviderUpdate,
    PurposesOut,
)
from app.core.exceptions import AuthorizationError
from app.core.rbac import PermissionCode
from app.services.model_service import MODEL_PURPOSES, ModelService
from app.services.provider_service import ProviderService
from database.models import ModelConfig, ProviderConfig, ProviderCredential

router = APIRouter(prefix="/ai", tags=["AI Providers"])

providers_write = require_permission(PermissionCode.PROVIDERS_WRITE)
providers_read = require_permission(PermissionCode.PROVIDERS_READ)


def _loaded_credentials(provider: ProviderConfig) -> ProviderCredential | None:
    """Read credentials without triggering an async lazy load."""
    state = sa_inspect(provider)
    loaded = state.attrs["credentials"].loaded_value
    if loaded is NO_VALUE:
        return None
    return loaded  # type: ignore[no-any-return]


def _provider_out(provider: ProviderConfig) -> ProviderOut:
    """Serialize a provider with masked credential (no plaintext)."""
    credentials = _loaded_credentials(provider)
    return ProviderOut(
        id=provider.id,
        tenant_id=provider.tenant_id,
        name=provider.name,
        provider_type=provider.provider_type,
        api_base_url=provider.api_base_url,
        organization_id=provider.organization_id,
        project_id=provider.project_id,
        is_enabled=provider.is_enabled,
        is_default=provider.is_default,
        credential_masked=credentials.masked_preview if credentials else None,
        credential_last_rotated_at=credentials.last_rotated_at if credentials else None,
        created_at=provider.created_at,
    )


def _model_out(model: ModelConfig) -> ModelOut:
    """Serialize a model registry entry."""
    return ModelOut(
        id=model.id,
        provider_id=model.provider_id,
        name=model.name,
        model_id=model.model_id,
        purpose=model.purpose,
        temperature=model.temperature,
        top_p=model.top_p,
        max_output_tokens=model.max_output_tokens,
        timeout_seconds=model.timeout_seconds,
        max_retries=model.max_retries,
        supports_streaming=model.supports_streaming,
        context_window=model.context_window,
        cost_per_input_token=model.cost_per_input_token,
        cost_per_output_token=model.cost_per_output_token,
        is_enabled=model.is_enabled,
        is_default_for_purpose=model.is_default_for_purpose,
        created_at=model.created_at,
    )


@router.get("/meta", response_model=PurposesOut)
async def meta(principal: PrincipalDep) -> PurposesOut:
    """Supported provider types + model purposes."""
    return PurposesOut(purposes=list(MODEL_PURPOSES), provider_types=provider_types())


@router.post(
    "/providers",
    response_model=ProviderOut,
    status_code=201,
    dependencies=[Depends(providers_write)],
)
async def create_provider(payload: ProviderIn, principal: PrincipalDep, db: DbDep) -> ProviderOut:
    """Create a provider (tenant scope; platform admins create platform scope)."""
    tenant_id = principal.tenant_id
    provider = await ProviderService(db).create_provider(
        tenant_id,
        name=payload.name,
        provider_type=payload.provider_type,
        api_key=payload.api_key,
        api_base_url=payload.api_base_url,
        organization_id=payload.organization_id,
        project_id=payload.project_id,
        is_enabled=payload.is_enabled,
        is_default=payload.is_default,
    )
    return _provider_out(provider)


@router.get("/providers", response_model=Paginated[ProviderOut])
async def list_providers(
    principal: PrincipalDep,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    is_enabled: bool | None = Query(default=None),
) -> Paginated[ProviderOut]:
    """List providers for the caller's scope."""
    items, total = await ProviderService(db).list_providers(
        principal.tenant_id, page=page, page_size=page_size, is_enabled=is_enabled
    )
    return Paginated(
        items=[_provider_out(p) for p in items], total=total, page=page, page_size=page_size
    )


@router.get("/providers/{provider_id}", response_model=ProviderOut)
async def get_provider(provider_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> ProviderOut:
    """Get a provider (scope-checked)."""
    provider = await ProviderService(db).get_provider(provider_id)
    _assert_scope(principal, provider.tenant_id)
    return _provider_out(provider)


@router.patch(
    "/providers/{provider_id}", response_model=ProviderOut, dependencies=[Depends(providers_write)]
)
async def update_provider(
    provider_id: uuid.UUID, payload: ProviderUpdate, principal: PrincipalDep, db: DbDep
) -> ProviderOut:
    """Update a provider. Providing api_key rotates the encrypted credential."""
    service = ProviderService(db)
    provider = await service.get_provider(provider_id)
    _assert_scope(principal, provider.tenant_id)
    updated = await service.update_provider(
        provider_id,
        name=payload.name,
        api_key=payload.api_key,
        api_base_url=payload.api_base_url,
        organization_id=payload.organization_id,
        project_id=payload.project_id,
        is_enabled=payload.is_enabled,
        is_default=payload.is_default,
    )
    return _provider_out(updated)


@router.delete("/providers/{provider_id}", status_code=204, dependencies=[Depends(providers_write)])
async def delete_provider(provider_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> Response:
    """Delete a provider (credential + models cascade)."""
    service = ProviderService(db)
    provider = await service.get_provider(provider_id)
    _assert_scope(principal, provider.tenant_id)
    await service.delete_provider(provider_id)
    return Response(status_code=204)


@router.post(
    "/providers/{provider_id}/test",
    response_model=ConnectionTestOut,
    dependencies=[Depends(providers_write)],
)
async def test_connection(
    provider_id: uuid.UUID, principal: PrincipalDep, db: DbDep
) -> ConnectionTestOut:
    """Live connectivity + auth test against the provider."""
    service = ProviderService(db)
    provider = await service.get_provider(provider_id)
    _assert_scope(principal, provider.tenant_id)
    result = await service.test_connection(provider_id)
    return ConnectionTestOut(ok=result.ok, detail=result.detail)


@router.post(
    "/models", response_model=ModelOut, status_code=201, dependencies=[Depends(providers_write)]
)
async def create_model(payload: ModelIn, principal: PrincipalDep, db: DbDep) -> ModelOut:
    """Register a model against a provider."""
    service = ProviderService(db)
    provider = await service.get_provider(payload.provider_id)
    _assert_scope(principal, provider.tenant_id)
    model = await ModelService(db).create_model(
        payload.provider_id,
        name=payload.name,
        model_id=payload.model_id,
        purpose=payload.purpose,
        temperature=payload.temperature,
        top_p=payload.top_p,
        max_output_tokens=payload.max_output_tokens,
        timeout_seconds=payload.timeout_seconds,
        max_retries=payload.max_retries,
        supports_streaming=payload.supports_streaming,
        context_window=payload.context_window,
        cost_per_input_token=payload.cost_per_input_token,
        cost_per_output_token=payload.cost_per_output_token,
        is_enabled=payload.is_enabled,
        is_default_for_purpose=payload.is_default_for_purpose,
    )
    return _model_out(model)


@router.get("/providers/{provider_id}/models", response_model=list[ModelOut])
async def list_models(
    provider_id: uuid.UUID,
    principal: PrincipalDep,
    db: DbDep,
    purpose: str | None = Query(default=None),
) -> list[ModelOut]:
    """List a provider's registered models."""
    service = ProviderService(db)
    provider = await service.get_provider(provider_id)
    _assert_scope(principal, provider.tenant_id)
    models = await ModelService(db).list_models_for_provider(provider_id, purpose=purpose)
    return [_model_out(m) for m in models]


@router.patch(
    "/models/{model_id}", response_model=ModelOut, dependencies=[Depends(providers_write)]
)
async def update_model(
    model_id: uuid.UUID, payload: ModelUpdate, principal: PrincipalDep, db: DbDep
) -> ModelOut:
    """Update a model registration."""
    model_service = ModelService(db)
    provider_service = ProviderService(db)
    model = await model_service.get_model(model_id)
    provider = await provider_service.get_provider(model.provider_id)
    _assert_scope(principal, provider.tenant_id)
    updates = payload.model_dump(exclude_unset=True)
    updated = await model_service.update_model(model_id, updates=updates)
    return _model_out(updated)


@router.delete("/models/{model_id}", status_code=204, dependencies=[Depends(providers_write)])
async def delete_model(model_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> Response:
    """Remove a model registration."""
    model_service = ModelService(db)
    provider_service = ProviderService(db)
    model = await model_service.get_model(model_id)
    provider = await provider_service.get_provider(model.provider_id)
    _assert_scope(principal, provider.tenant_id)
    await model_service.delete_model(model_id)
    return Response(status_code=204)


def _assert_scope(principal: PrincipalDep, tenant_id: uuid.UUID | None) -> None:
    """Non-platform-admins may only touch their own tenant's configuration."""
    if principal.is_platform_admin:
        return
    if principal.tenant_id != tenant_id:
        raise AuthorizationError("This AI configuration belongs to a different tenant.")
