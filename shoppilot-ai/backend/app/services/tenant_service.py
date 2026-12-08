"""Tenant management service (shared by REST and GraphQL)."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

import structlog
from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.services.auth_service import AuthService
from app.services.media_service import MediaService
from database.models import Tenant, User
from database.repositories import TenantRepository, UserRepository

logger = structlog.get_logger(__name__)

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")


def tenant_logo_url(tenant: Tenant) -> str | None:
    """API path of a tenant's uploaded logo (cache-busting fragment included)."""
    if tenant.logo_path is None:
        return None
    return f"/api/v1/tenants/{tenant.id}/logo?v={tenant.updated_at.timestamp():.0f}"


class TenantService:
    """Tenant CRUD with platform-admin gating at the API layer."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.tenants = TenantRepository(db)
        self.users = UserRepository(db)
        self.auth = AuthService(db)

    async def create_tenant(
        self,
        *,
        name: str,
        slug: str | None = None,
        admin_email: str | None = None,
        admin_password: str | None = None,
        admin_full_name: str | None = None,
    ) -> Tenant:
        """Create a tenant, optionally bootstrapping its first admin."""
        slug = (slug or self._slugify(name)).lower()
        if not _SLUG_RE.match(slug):
            raise ValueError("Slug must be lowercase alphanumeric with dashes (3–63 chars).")
        if await self.tenants.get_by_slug(slug) is not None:
            raise ConflictError(f"Tenant slug already exists: {slug}")

        tenant = await self.tenants.add(Tenant(name=name, slug=slug))

        if admin_email and admin_password and admin_full_name:
            await self.auth.ensure_default_role_exists()
            await self.auth.create_user(
                email=admin_email,
                password=admin_password,
                full_name=admin_full_name,
                tenant_id=tenant.id,
                role_names=["tenant_admin"],
            )
        logger.info("tenant.created", tenant_id=str(tenant.id), slug=slug)
        return tenant

    async def get_tenant(self, tenant_id: uuid.UUID) -> Tenant:
        """Fetch a tenant or raise NotFound."""
        tenant = await self.tenants.get(tenant_id)
        if tenant is None:
            raise NotFoundError("Tenant not found.")
        return tenant

    async def get_tenant_by_slug(self, slug: str) -> Tenant:
        """Fetch a tenant by slug or raise NotFound."""
        tenant = await self.tenants.get_by_slug(slug)
        if tenant is None:
            raise NotFoundError("Tenant not found.")
        return tenant

    async def list_tenants(self, page: int = 1, page_size: int = 25) -> tuple[list[Tenant], int]:
        """List tenants (platform admin only)."""
        result = await self.tenants.list_tenants(page, min(page_size, 100))
        return list(result.items), result.total

    async def update_tenant(
        self, tenant_id: uuid.UUID, *, name: str | None = None, is_active: bool | None = None
    ) -> Tenant:
        """Update tenant fields."""
        tenant = await self.get_tenant(tenant_id)
        if name is not None:
            tenant.name = name
        if is_active is not None:
            tenant.is_active = is_active
        await self.db.flush()
        logger.info("tenant.updated", tenant_id=str(tenant_id))
        return tenant

    async def list_tenant_users(
        self, tenant_id: uuid.UUID, page: int = 1, page_size: int = 25
    ) -> tuple[list[User], int]:
        """Users belonging to a tenant."""
        result = await self.users.list_users(tenant_id, page, min(page_size, 100))
        return list(result.items), result.total

    async def update_logo(self, tenant_id: uuid.UUID, upload: UploadFile, data: bytes) -> Tenant:
        """Store an uploaded logo and point the tenant at it."""
        tenant = await self.get_tenant(tenant_id)
        old_path = tenant.logo_path
        media = MediaService()
        new_path = media.save_logo(tenant_id, upload, data)
        tenant.logo_path = new_path
        await self.db.flush()
        await self.db.refresh(tenant)  # reload server-generated updated_at
        # save_logo already clears the tenant directory; only clean up legacy
        # files stored elsewhere.
        if old_path and Path(old_path).parent != Path(new_path).parent:
            media.delete(old_path)
        logger.info("tenant.logo_updated", tenant_id=str(tenant_id))
        return tenant

    async def clear_logo(self, tenant_id: uuid.UUID) -> Tenant:
        """Remove the tenant logo (file and reference)."""
        tenant = await self.get_tenant(tenant_id)
        if tenant.logo_path:
            MediaService().delete(tenant.logo_path)
            tenant.logo_path = None
            await self.db.flush()
            await self.db.refresh(tenant)  # reload server-generated updated_at
            logger.info("tenant.logo_cleared", tenant_id=str(tenant_id))
        return tenant

    @staticmethod
    def logo_url(tenant: Tenant) -> str | None:
        """Public API path of the tenant logo, if one is set."""
        return tenant_logo_url(tenant)

    @staticmethod
    def _slugify(name: str) -> str:
        """Derive a URL slug from a tenant name."""
        return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:63]
