"""Authentication service — sessions, login, logout, password flows.

Framework-agnostic: both REST and GraphQL call these methods.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, AuthorizationError, NotFoundError
from app.core.rbac import RoleName
from app.core.security import (
    generate_csrf_token,
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from database.models import Role, Session, User
from database.repositories import SessionRepository, UserRepository

logger = structlog.get_logger(__name__)


class LoginResult(NamedTuple):
    """Cookie material + the authenticated user."""

    session_token: str
    csrf_token: str
    user: User
    expires_at: datetime


class AuthService:
    """Authentication workflows."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)

    async def login(
        self, email: str, password: str, *, ip: str | None = None, user_agent: str | None = None
    ) -> LoginResult:
        """Verify credentials and create a server-side session."""
        user = await self.users.get_by_email(email.strip().lower())
        if user is None or not user.is_active:
            logger.info("auth.login_failed", email=email, reason="unknown_or_inactive")
            raise AuthenticationError("Invalid email or password.")
        if not verify_password(password, user.password_hash):
            logger.info("auth.login_failed", email=email, reason="bad_password")
            raise AuthenticationError("Invalid email or password.")

        token = generate_session_token()
        csrf = generate_csrf_token()
        settings = get_settings()
        expires_at = datetime.now(UTC) + timedelta(minutes=settings.session_ttl_minutes)
        await self.sessions.add(
            Session(
                user_id=user.id,
                token_hash=hash_session_token(token),
                expires_at=expires_at,
                created_ip=ip,
                user_agent=user_agent,
            )
        )
        user.last_login_at = datetime.now(UTC)
        await self.db.flush()
        logger.info("auth.login_success", user_id=str(user.id))
        return LoginResult(token, csrf, user, expires_at)

    async def logout(self, session_token: str) -> None:
        """Revoke the session."""
        await self.sessions.revoke(hash_session_token(session_token))

    async def current_user(self, session_token: str) -> User:
        """Resolve the user for a session token."""
        session = await self.sessions.get_active(hash_session_token(session_token))
        if session is None or session.user is None:
            raise AuthenticationError("Invalid or expired session.")
        return session.user

    async def create_user(
        self,
        *,
        email: str,
        password: str,
        full_name: str,
        tenant_id: uuid.UUID | None,
        role_names: list[str],
        is_platform_admin: bool = False,
    ) -> User:
        """Create (invite) a user. Caller must be authorized at the API layer."""
        if await self.users.get_by_email(email.strip().lower()) is not None:
            raise AuthorizationError("A user with this email already exists.")
        roles: list[Role] = []
        for role_name in role_names:
            role = await self.users.get_role(role_name)
            if role is None:
                raise NotFoundError(f"Role not found: {role_name}")
            roles.append(role)
        user = await self.users.add(
            User(
                email=email.strip().lower(),
                full_name=full_name,
                password_hash=hash_password(password),
                tenant_id=tenant_id,
                is_platform_admin=is_platform_admin,
                roles=roles,
            )
        )
        logger.info("auth.user_created", user_id=str(user.id), roles=role_names)
        return user

    async def change_password(self, user_id: uuid.UUID, current: str, new_password: str) -> None:
        """Change password and revoke all existing sessions."""
        user = await self.users.get_with_roles(user_id)
        if user is None or not verify_password(current, user.password_hash):
            raise AuthenticationError("Current password is incorrect.")
        user.password_hash = hash_password(new_password)
        await self.db.flush()
        await self.sessions.revoke_all_for_user(user_id)
        logger.info("auth.password_changed", user_id=str(user_id))

    async def reset_password(self, user_id: uuid.UUID, new_password: str) -> None:
        """Password reset performed by an authorized admin (single-use flow)."""
        user = await self.users.get_with_roles(user_id)
        if user is None:
            raise NotFoundError("User not found.")
        user.password_hash = hash_password(new_password)
        await self.db.flush()
        await self.sessions.revoke_all_for_user(user_id)

    async def ensure_default_role_exists(self) -> None:
        """Idempotent seed of the six platform roles."""
        for role_name in RoleName:
            if await self.users.get_role(role_name.value) is None:
                self.db.add(Role(name=role_name.value))
        await self.db.flush()
