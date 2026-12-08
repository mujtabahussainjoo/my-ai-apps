"""Principals and authorization dependencies (FastAPI)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated

from fastapi import Cookie, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.rbac import PermissionCode, RoleName
from app.core.security import csrf_matches, hash_session_token
from database.models import Session, User
from database.session import get_db


@dataclass(frozen=True)
class Principal:
    """The authenticated identity — tenant/role are never taken from payloads."""

    user_id: uuid.UUID
    email: str
    tenant_id: uuid.UUID | None
    roles: frozenset[str]
    is_platform_admin: bool = False
    permissions: frozenset[str] = field(default_factory=frozenset)

    def has_permission(self, permission: PermissionCode) -> bool:
        """True when the principal's roles grant *permission*."""
        if self.is_platform_admin or "*" in self.permissions:
            return True
        return permission.value in self.permissions


@dataclass(frozen=True)
class SessionCookies:
    """Cookie pair extracted by FastAPI for session resolution."""

    session_token: str | None
    csrf_token: str | None


async def get_cookies(
    shoppilot_session: Annotated[str | None, Cookie()] = None,
    shoppilot_csrf: Annotated[str | None, Cookie()] = None,
) -> SessionCookies:
    """Read the auth cookies from the request."""
    return SessionCookies(session_token=shoppilot_session, csrf_token=shoppilot_csrf)


def _permissions_for(roles: frozenset[str], is_platform_admin: bool) -> frozenset[str]:
    """Union of permission codes across the user's roles."""
    from app.core.rbac import ROLE_PERMISSIONS

    if is_platform_admin:
        return frozenset()
    perms: set[str] = set()
    for role_name in roles:
        caps = ROLE_PERMISSIONS.get(RoleName(role_name))
        if caps is not None:
            perms.update(c.value if isinstance(c, PermissionCode) else c for c in caps)
            if "*" in caps:
                return frozenset()
    return frozenset(perms)


def build_principal(user: User) -> Principal:
    """Build the principal from a user row (roles eagerly loaded)."""
    return Principal(
        user_id=user.id,
        email=user.email,
        tenant_id=user.tenant_id,
        roles=frozenset(r.name for r in user.roles),
        is_platform_admin=user.is_platform_admin,
        permissions=_permissions_for(frozenset(r.name for r in user.roles), user.is_platform_admin),
    )


async def get_current_principal(
    cookies: Annotated[SessionCookies, Depends(get_cookies)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Principal:
    """Resolve the authenticated principal from the session cookie."""
    if not cookies.session_token:
        raise AuthenticationError("Missing session cookie.")

    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    token_hash = hash_session_token(cookies.session_token)
    result = await db.execute(
        select(Session)
        .options(selectinload(Session.user).selectinload(User.roles))
        .where(Session.token_hash == token_hash, Session.revoked_at.is_(None))
    )
    session_row = result.scalar_one_or_none()
    if session_row is None:
        raise AuthenticationError("Invalid or expired session.")
    if _is_expired(session_row.expires_at):
        raise AuthenticationError("Session expired.")
    user = session_row.user
    if user is None or not user.is_active:
        raise AuthenticationError("Invalid or expired session.")
    return build_principal(user)


def _is_expired(expires_at: datetime) -> bool:
    """True when the session TTL has passed (SQLite returns naive datetimes)."""
    from datetime import UTC

    now = datetime.now(UTC)
    if expires_at.tzinfo is None:
        return expires_at < now.replace(tzinfo=None)
    return expires_at < now


async def require_csrf(
    request: Request,
    cookies: Annotated[SessionCookies, Depends(get_cookies)],
) -> None:
    """Enforce double-submit CSRF on mutating requests with cookie auth."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    header_token = request.headers.get("x-csrf-token")
    if not csrf_matches(cookies.csrf_token, header_token):
        raise AuthenticationError("CSRF token missing or invalid.")


PrincipalDep = Annotated[Principal, Depends(get_current_principal)]
DbDep = Annotated[AsyncSession, Depends(get_db)]


def require_permission(permission: PermissionCode):  # type: ignore[no-untyped-def]
    """Dependency factory enforcing a permission (deny-by-default)."""

    async def _checker(principal: PrincipalDep) -> Principal:
        if not principal.has_permission(permission):
            raise AuthorizationError(f"Missing required permission: {permission.value}")
        return principal

    return _checker
