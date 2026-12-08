"""Store management service (shared by REST and GraphQL).

Every operation is scoped to the caller's tenant — the tenant id comes from
the principal, never from client payloads.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthorizationError, NotFoundError
from database.models import Store
from database.repositories import StoreRepository

logger = structlog.get_logger(__name__)

PLATFORMS = {"magento", "shopify", "woocommerce"}


class StoreService:
    """Store CRUD within a tenant."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.stores = StoreRepository(db)

    async def create_store(
        self,
        tenant_id: uuid.UUID,
        *,
        name: str,
        base_url: str,
        platform: str = "magento",
        is_default: bool = False,
        settings: dict[str, object] | None = None,
    ) -> Store:
        """Create a store under the tenant."""
        if platform not in PLATFORMS:
            raise ValueError(f"Unsupported platform: {platform}. Supported: {sorted(PLATFORMS)}")
        store = await self.stores.add(
            Store(
                tenant_id=tenant_id,
                name=name,
                base_url=base_url,
                platform=platform,
                is_default=is_default,
                settings=settings or {},
                widget_public_key=self._new_widget_key(),
            )
        )
        logger.info("store.created", store_id=str(store.id), tenant_id=str(tenant_id))
        return store

    async def get_store(self, principal_tenant_id: uuid.UUID, store_id: uuid.UUID) -> Store:
        """Fetch a store, enforcing tenant ownership."""
        store = await self.stores.get(store_id)
        if store is None or store.deleted_at is not None:
            raise NotFoundError("Store not found.")
        self._assert_tenant_access(store, principal_tenant_id)
        return store

    async def list_stores(
        self,
        tenant_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 25,
        platform: str | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[Store], int]:
        """Paginate stores with optional filters."""
        filters: dict[str, object] = {}
        if platform is not None:
            filters["platform"] = platform
        if is_active is not None:
            filters["is_active"] = is_active
        result = await self.stores.list_for_tenant(
            tenant_id, page, min(page_size, 100), filters=filters
        )
        return list(result.items), result.total

    async def update_store(
        self,
        principal_tenant_id: uuid.UUID,
        store_id: uuid.UUID,
        *,
        name: str | None = None,
        base_url: str | None = None,
        is_active: bool | None = None,
        is_default: bool | None = None,
    ) -> Store:
        """Update store fields after ownership check."""
        store = await self.get_store(principal_tenant_id, store_id)
        if name is not None:
            store.name = name
        if base_url is not None:
            store.base_url = base_url
        if is_active is not None:
            store.is_active = is_active
        if is_default is True:
            # Only one default per tenant.
            existing, _ = await self.list_stores(principal_tenant_id, page_size=100)
            for other in existing:
                other.is_default = False
            store.is_default = True
        await self.db.flush()
        logger.info("store.updated", store_id=str(store_id))
        return store

    async def soft_delete_store(self, principal_tenant_id: uuid.UUID, store_id: uuid.UUID) -> None:
        """Soft-delete a store (history preserved)."""
        store = await self.get_store(principal_tenant_id, store_id)
        store.deleted_at = datetime.now(UTC)
        store.is_active = False
        await self.db.flush()
        logger.info("store.deleted", store_id=str(store_id))

    @staticmethod
    def _new_widget_key() -> str:
        """Generate a public widget key (rotation-safe, not a secret)."""
        return f"wpk_{secrets.token_urlsafe(24)}"

    async def rotate_widget_key(self, principal_tenant_id: uuid.UUID, store_id: uuid.UUID) -> Store:
        """Rotate the public widget key."""
        store = await self.get_store(principal_tenant_id, store_id)
        store.widget_public_key = self._new_widget_key()
        await self.db.flush()
        logger.info("store.widget_key_rotated", store_id=str(store_id))
        return store

    @staticmethod
    def _assert_tenant_access(store: Store, principal_tenant_id: uuid.UUID) -> None:
        """Cross-tenant access is always refused."""
        if store.tenant_id != principal_tenant_id:
            raise AuthorizationError("Store belongs to a different tenant.")
