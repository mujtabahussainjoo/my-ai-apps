"""User management for the current tenant (Settings → Admin users).

Tenant admins can list and invite users to their own tenant; creating
platform admins or super admins stays platform-admin-only.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DbDep, PrincipalDep, require_permission
from app.api.rest.v1.schemas import CreateUserRequest, Paginated, UserOut
from app.core.exceptions import AuthorizationError
from app.core.rbac import PermissionCode
from app.services.auth_service import AuthService
from app.services.tenant_service import TenantService
from database.models import User

router = APIRouter(prefix="/users", tags=["Users"])

users_read = require_permission(PermissionCode.TENANTS_READ)
users_write = require_permission(PermissionCode.TENANTS_WRITE)

# Roles a tenant admin may assign (platform-only roles are guarded below).
TENANT_ASSIGNABLE_ROLES = ("tenant_admin", "developer", "support_agent", "analyst", "read_only")
PLATFORM_ONLY_ROLES = ("super_admin",)


def _tenant(principal: PrincipalDep) -> uuid.UUID:
    """Resolve tenant scope."""
    if principal.tenant_id is None:
        raise AuthorizationError("Platform admins must operate within a tenant context.")
    return principal.tenant_id


def _user_out(user: User) -> UserOut:
    """Serialize without lazy-load triggers (rows may be detached)."""
    return UserOut.model_validate(
        {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "is_active": user.is_active,
            "is_platform_admin": user.is_platform_admin,
            "tenant_id": user.tenant_id,
            "roles": [r.name for r in user.roles],
            "last_login_at": user.last_login_at,
        }
    )


@router.get("", response_model=Paginated[UserOut], dependencies=[Depends(users_read)])
async def list_users(
    principal: PrincipalDep,
    db: DbDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> Paginated[UserOut]:
    """Users of the current tenant."""
    users, total = await TenantService(db).list_tenant_users(_tenant(principal), page, page_size)
    return Paginated(
        items=[_user_out(u) for u in users],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=UserOut, status_code=201, dependencies=[Depends(users_write)])
async def create_user(payload: CreateUserRequest, principal: PrincipalDep, db: DbDep) -> UserOut:
    """Invite a new user to the current tenant."""
    tenant_id = _tenant(principal)
    requested_roles = payload.roles or ["read_only"]
    elevated = "super_admin" in requested_roles or payload.is_platform_admin
    if elevated and not principal.is_platform_admin:
        raise AuthorizationError(
            "Only platform admins can create platform admins or super admins."
        )
    unknown = [r for r in requested_roles if r not in TENANT_ASSIGNABLE_ROLES + PLATFORM_ONLY_ROLES]
    if unknown:
        raise AuthorizationError(f"Unknown roles: {', '.join(unknown)}")
    user: User = await AuthService(db).create_user(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        tenant_id=tenant_id,
        role_names=requested_roles,
        is_platform_admin=False if not principal.is_platform_admin else payload.is_platform_admin,
    )
    return _user_out(user)
