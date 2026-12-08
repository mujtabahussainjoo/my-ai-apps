"""Tenant management endpoints (platform admin only)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse

from app.api.dependencies import DbDep, Principal, PrincipalDep, require_permission
from app.api.rest.v1.schemas import (
    CreateUserRequest,
    Paginated,
    TenantIn,
    TenantOut,
    TenantUpdate,
    UserOut,
)
from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.rbac import PermissionCode
from app.services.media_service import MediaService
from app.services.tenant_service import TenantService, tenant_logo_url

router = APIRouter(prefix="/tenants", tags=["Tenants"])

platform_admin = require_permission(PermissionCode.PLATFORM_ADMIN)
tenants_write = require_permission(PermissionCode.TENANTS_WRITE)


def _assert_tenant_scope(principal: Principal, tenant_id: uuid.UUID) -> None:
    """Non-platform-admins may only access their own tenant."""
    if principal.is_platform_admin:
        return
    if principal.tenant_id != tenant_id:
        raise AuthorizationError("You may only access your own tenant.")


def _tenant_out(tenant: object) -> TenantOut:
    """Serialize a tenant row, including the logo URL."""
    out = TenantOut.model_validate(tenant)
    out.logo_url = tenant_logo_url(tenant)  # type: ignore[arg-type]
    return out


@router.post("", response_model=TenantOut, status_code=201, dependencies=[Depends(platform_admin)])
async def create_tenant(payload: TenantIn, principal: PrincipalDep, db: DbDep) -> TenantOut:
    """Create a tenant (optionally bootstrapping its admin user)."""
    tenant = await TenantService(db).create_tenant(
        name=payload.name,
        slug=payload.slug,
        admin_email=payload.admin_email,
        admin_password=payload.admin_password,
        admin_full_name=payload.admin_full_name,
    )
    return _tenant_out(tenant)


@router.get("", response_model=Paginated[TenantOut])
async def list_tenants(
    principal: PrincipalDep,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> Paginated[TenantOut]:
    """List tenants (platform admin sees all; tenant users see their own)."""
    service = TenantService(db)
    if principal.is_platform_admin:
        items, total = await service.list_tenants(page, page_size)
    else:
        if principal.tenant_id is None:
            raise AuthorizationError("No tenant is associated with this principal.")
        _assert_tenant_scope(principal, principal.tenant_id)
        items, total = [await service.get_tenant(principal.tenant_id)], 1
    return Paginated(
        items=[_tenant_out(t) for t in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{tenant_id}", response_model=TenantOut)
async def get_tenant(tenant_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> TenantOut:
    """Get a tenant by id (tenant-scoped)."""
    _assert_tenant_scope(principal, tenant_id)
    return _tenant_out(await TenantService(db).get_tenant(tenant_id))


@router.patch("/{tenant_id}", response_model=TenantOut, dependencies=[Depends(platform_admin)])
async def update_tenant(tenant_id: uuid.UUID, payload: TenantUpdate, db: DbDep) -> TenantOut:
    """Update a tenant (platform admin)."""
    tenant = await TenantService(db).update_tenant(
        tenant_id, name=payload.name, is_active=payload.is_active
    )
    return _tenant_out(tenant)


@router.get("/{tenant_id}/logo")
async def get_tenant_logo(tenant_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> FileResponse:
    """Serve the tenant's uploaded logo (ETag-cached; 404 when none set)."""
    _assert_tenant_scope(principal, tenant_id)
    tenant = await TenantService(db).get_tenant(tenant_id)
    if tenant.logo_path is None:
        raise NotFoundError("No logo uploaded for this tenant.")
    media = MediaService()
    path = media.resolve(tenant.logo_path)
    etag = f'"{path.stat().st_mtime_ns:x}-{path.stat().st_size:x}"'
    return FileResponse(
        path,
        media_type=media.content_type(tenant.logo_path),
        headers={
            "ETag": etag,
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": 'inline; filename="logo"',
        },
    )


@router.put("/{tenant_id}/logo", response_model=TenantOut, dependencies=[Depends(tenants_write)])
async def upload_tenant_logo(
    tenant_id: uuid.UUID,
    principal: PrincipalDep,
    db: DbDep,
    file: UploadFile = File(...),  # noqa: B008
) -> TenantOut:
    """Upload or replace the tenant logo (PNG/JPEG/WEBP, ≤2 MB)."""
    _assert_tenant_scope(principal, tenant_id)
    data = await file.read()
    tenant = await TenantService(db).update_logo(tenant_id, file, data)
    return _tenant_out(tenant)


@router.delete("/{tenant_id}/logo", response_model=TenantOut, dependencies=[Depends(tenants_write)])
async def delete_tenant_logo(tenant_id: uuid.UUID, principal: PrincipalDep, db: DbDep) -> TenantOut:
    """Remove the tenant logo and fall back to the platform default."""
    _assert_tenant_scope(principal, tenant_id)
    tenant = await TenantService(db).clear_logo(tenant_id)
    return _tenant_out(tenant)


@router.post(
    "/{tenant_id}/users",
    response_model=UserOut,
    status_code=201,
    dependencies=[Depends(platform_admin)],
)
async def create_tenant_user(
    tenant_id: uuid.UUID, payload: CreateUserRequest, db: DbDep
) -> UserOut:
    """Create a user inside a tenant (platform admin)."""
    service = TenantService(db)
    await service.get_tenant(tenant_id)
    user = await service.auth.create_user(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        tenant_id=tenant_id,
        role_names=payload.roles,
        is_platform_admin=payload.is_platform_admin,
    )
    return UserOut.model_validate({**user.__dict__, "roles": [r.name for r in user.roles]})


@router.get("/{tenant_id}/users", response_model=Paginated[UserOut])
async def list_tenant_users(
    tenant_id: uuid.UUID,
    principal: PrincipalDep,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> Paginated[UserOut]:
    """Users of a tenant."""
    _assert_tenant_scope(principal, tenant_id)
    users, total = await TenantService(db).list_tenant_users(tenant_id, page, page_size)
    return Paginated(
        items=[
            UserOut.model_validate({**u.__dict__, "roles": [r.name for r in u.roles]})
            for u in users
        ],
        total=total,
        page=page,
        page_size=page_size,
    )
