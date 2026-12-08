"""Repositories for users, sessions, tenants and stores."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: F401
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from database.models import (
    ModelConfig,
    ProviderConfig,
    Role,
    Session,
    Store,
    StoreIntegration,
    Tenant,
    User,
)
from database.repositories.base import BaseRepository, PaginatedResult


def _utcnow_for_db() -> datetime:
    """Current UTC time in the shape the DB returns (SQLite is naive).

    SQLite stores ``DateTime(timezone=True)`` without tzinfo; PostgreSQL
    returns aware datetimes. Compare consistently in both cases.
    """
    now = datetime.now(UTC)
    if not _db_returns_aware():
        return now.replace(tzinfo=None)
    return now


@lru_cache(maxsize=1)
def _db_returns_aware() -> bool:
    """True when the configured database returns timezone-aware datetimes."""
    return not get_settings().database_url.startswith("sqlite")


class UserRepository(BaseRepository[User]):
    """User persistence + role lookups."""

    model = User

    async def get_by_email(self, email: str) -> User | None:
        """Fetch an active user by email."""
        result = await self.db.execute(
            select(User).options(selectinload(User.roles)).where(User.email == email)
        )
        return result.scalar_one_or_none()

    async def get_with_roles(self, user_id: uuid.UUID) -> User | None:
        """Fetch a user with roles loaded."""
        result = await self.db.execute(
            select(User).options(selectinload(User.roles)).where(User.id == user_id)
        )
        return result.scalar_one_or_none()

    async def list_users(
        self, tenant_id: uuid.UUID | None, page: int = 1, page_size: int = 25
    ) -> PaginatedResult[User]:
        """Paginate users, optionally scoped to a tenant."""
        stmt = select(User).options(selectinload(User.roles))
        count_stmt = select(func.count()).select_from(User)
        if tenant_id is not None:
            stmt = stmt.where(User.tenant_id == tenant_id)
            count_stmt = count_stmt.where(User.tenant_id == tenant_id)
        total = (await self.db.execute(count_stmt)).scalar_one()
        result = await self.db.execute(
            stmt.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        return PaginatedResult(result.scalars().all(), total, page, page_size)

    async def get_role(self, name: str) -> Role | None:
        """Fetch a role by name."""
        result = await self.db.execute(select(Role).where(Role.name == name))
        return result.scalar_one_or_none()

    async def count_any_user(self) -> int:
        """True bootstrap check: does any user exist at all."""
        total = (await self.db.execute(select(func.count()).select_from(User))).scalar_one()
        return int(total)


class SessionRepository(BaseRepository[Session]):
    """Server-side session persistence."""

    model = Session

    async def get_active(self, token_hash: str) -> Session | None:
        """Fetch an unexpired, non-revoked session by token hash."""
        result = await self.db.execute(
            select(Session)
            .options(selectinload(Session.user).selectinload(User.roles))
            .where(
                Session.token_hash == token_hash,
                Session.revoked_at.is_(None),
                Session.expires_at > _utcnow_for_db(),
            )
        )
        return result.scalar_one_or_none()

    async def revoke(self, token_hash: str) -> int:
        """Revoke a session; returns rows updated."""
        result = await self.db.execute(
            update(Session)
            .where(Session.token_hash == token_hash, Session.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        return int(result.rowcount or 0)

    async def revoke_all_for_user(self, user_id: uuid.UUID) -> int:
        """Revoke every session of a user (password change / deactivation)."""
        result = await self.db.execute(
            update(Session)
            .where(Session.user_id == user_id, Session.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
        return int(result.rowcount or 0)

    async def purge_expired(self) -> int:
        """Delete expired sessions (housekeeping)."""
        result = await self.db.execute(
            delete(Session).where(Session.expires_at < datetime.now(UTC))
        )
        return int(result.rowcount or 0)


class TenantRepository(BaseRepository[Tenant]):
    """Tenant persistence."""

    model = Tenant

    async def get_by_slug(self, slug: str) -> Tenant | None:
        """Fetch a tenant by slug."""
        result = await self.db.execute(select(Tenant).where(Tenant.slug == slug))
        return result.scalar_one_or_none()

    async def list_tenants(self, page: int = 1, page_size: int = 25) -> PaginatedResult[Tenant]:
        """Paginate all tenants (platform admin)."""
        total = (await self.db.execute(select(func.count()).select_from(Tenant))).scalar_one()
        result = await self.db.execute(
            select(Tenant)
            .order_by(Tenant.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return PaginatedResult(result.scalars().all(), total, page, page_size)


class StoreRepository(BaseRepository[Store]):
    """Store persistence, always tenant-scoped."""

    model = Store

    async def list_for_tenant(
        self,
        tenant_id: uuid.UUID,
        page: int = 1,
        page_size: int = 25,
        filters: dict[str, object] | None = None,
    ) -> PaginatedResult[Store]:
        """Paginate a tenant's stores with optional filters."""
        stmt = self._apply_filters(
            select(Store).where(Store.tenant_id == tenant_id, Store.deleted_at.is_(None)),
            dict(filters or {}),
        )
        count_stmt = self._apply_filters(
            select(func.count())
            .select_from(Store)
            .where(Store.tenant_id == tenant_id, Store.deleted_at.is_(None)),
            dict(filters or {}),
        )
        total = (await self.db.execute(count_stmt)).scalar_one()
        result = await self.db.execute(
            stmt.order_by(Store.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        return PaginatedResult(result.scalars().all(), total, page, page_size)

    async def get_integration(self, store_id: uuid.UUID) -> StoreIntegration | None:
        """Fetch the integration row for a store."""
        result = await self.db.execute(
            select(StoreIntegration).where(StoreIntegration.store_id == store_id)
        )
        return result.scalar_one_or_none()


class ProviderRepository(BaseRepository[ProviderConfig]):
    """Provider configuration persistence (tenant- or platform-scoped)."""

    model = ProviderConfig

    async def get_with_details(self, provider_id: uuid.UUID) -> ProviderConfig | None:
        """Fetch a provider with credentials + models loaded."""
        result = await self.db.execute(
            select(ProviderConfig)
            .options(selectinload(ProviderConfig.credentials), selectinload(ProviderConfig.models))
            .where(ProviderConfig.id == provider_id)
        )
        return result.scalar_one_or_none()

    async def list_for_tenant(
        self,
        tenant_id: uuid.UUID | None,
        *,
        page: int = 1,
        page_size: int = 25,
        is_enabled: bool | None = None,
    ) -> PaginatedResult[ProviderConfig]:
        """Paginate providers; platform scope is ``tenant_id=None``."""
        stmt = (
            select(ProviderConfig)
            .options(selectinload(ProviderConfig.credentials))
            .where(ProviderConfig.tenant_id == tenant_id)
        )
        count_stmt = (
            select(func.count())
            .select_from(ProviderConfig)
            .where(ProviderConfig.tenant_id == tenant_id)
        )
        if is_enabled is not None:
            stmt = stmt.where(ProviderConfig.is_enabled == is_enabled)
            count_stmt = count_stmt.where(ProviderConfig.is_enabled == is_enabled)
        total = (await self.db.execute(count_stmt)).scalar_one()
        result = await self.db.execute(
            stmt.order_by(ProviderConfig.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return PaginatedResult(result.scalars().all(), total, page, page_size)

    async def get_by_name(self, tenant_id: uuid.UUID | None, name: str) -> ProviderConfig | None:
        """Fetch a provider by its scope + name."""
        result = await self.db.execute(
            select(ProviderConfig)
            .options(selectinload(ProviderConfig.credentials))
            .where(ProviderConfig.tenant_id == tenant_id, ProviderConfig.name == name)
        )
        return result.scalar_one_or_none()

    async def get_default(self, tenant_id: uuid.UUID | None) -> ProviderConfig | None:
        """Fetch the scope's default provider."""
        result = await self.db.execute(
            select(ProviderConfig)
            .options(selectinload(ProviderConfig.credentials))
            .where(ProviderConfig.tenant_id == tenant_id, ProviderConfig.is_default.is_(True))
        )
        return result.scalar_one_or_none()


class ModelConfigRepository(BaseRepository[ModelConfig]):
    """Model registry persistence."""

    model = ModelConfig

    async def list_for_provider(
        self, provider_id: uuid.UUID, purpose: str | None = None
    ) -> list[ModelConfig]:
        """List a provider's models, optionally filtered by purpose."""
        stmt = select(ModelConfig).where(ModelConfig.provider_id == provider_id)
        if purpose:
            stmt = stmt.where(ModelConfig.purpose == purpose)
        result = await self.db.execute(stmt.order_by(ModelConfig.name))
        return list(result.scalars().all())

    async def get_default_for_purpose(
        self, tenant_id: uuid.UUID | None, purpose: str
    ) -> ModelConfig | None:
        """The scope's default model for a purpose (joined through provider)."""
        result = await self.db.execute(
            select(ModelConfig)
            .join(ProviderConfig, ModelConfig.provider_id == ProviderConfig.id)
            .where(
                ProviderConfig.tenant_id == tenant_id,
                ModelConfig.purpose == purpose,
                ModelConfig.is_default_for_purpose.is_(True),
                ProviderConfig.is_enabled.is_(True),
                ModelConfig.is_enabled.is_(True),
            )
        )
        return result.scalar_one_or_none()
