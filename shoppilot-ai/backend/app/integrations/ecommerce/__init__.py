"""Adapter registry + store-integration resolution (encrypted credentials)."""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConfigurationError, NotFoundError
from app.core.security import SecretCipher
from database.models import Conversation, Store, StoreIntegration
from database.repositories import StoreRepository

logger = structlog.get_logger(__name__)


class CommerceAdapterFactory:
    """Builds platform adapters from store integrations (credentials decrypted)."""

    def __init__(self) -> None:
        self.cipher = SecretCipher()

    def create(self, store: Store, integration: StoreIntegration) -> Any:
        """Construct the adapter for a store's platform."""
        from app.integrations.ecommerce.magento import MagentoAdapter

        if integration.credentials_encrypted is None:
            raise ConfigurationError(
                f"Store '{store.name}' has no credentials configured yet. "
                "Add the integration token in the admin dashboard."
            )
        token = self.cipher.decrypt(integration.credentials_encrypted)
        if token is None:
            raise ConfigurationError(
                "Stored credentials could not be decrypted (key rotated?). "
                "Re-enter the integration token in the admin dashboard."
            )
        platform = store.platform
        if platform == "magento":
            return MagentoAdapter(
                base_url=integration.api_base_url or store.base_url,
                access_token=token,
            )
        raise ConfigurationError(
            f"Platform '{platform}' adapter is not implemented yet (planned: shopify, woocommerce)."
        )


class StoreResolver:
    """Resolves the store + integration for a conversation/tenant."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.stores = StoreRepository(db)
        self.factory = CommerceAdapterFactory()

    async def resolve(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID | None = None,
        store_id: uuid.UUID | None = None,
    ) -> tuple[Store, Any]:
        """Adapter bound to the conversation's store, else the tenant default.

        Raises ConfigurationError when no store/integration is configured —
        agents degrade gracefully on it.
        """
        store: Store | None = None
        if store_id is None and conversation_id is not None:
            conversation = await self.db.get(Conversation, conversation_id)
            if conversation is not None and conversation.store_id is not None:
                store = await self.stores.get(conversation.store_id)
        if store is None and store_id is not None:
            store = await self.stores.get(store_id)
        if store is None:
            result = await self.stores.list_for_tenant(tenant_id, page=1, page_size=100)
            candidates = [s for s in result.items if s.is_active and s.deleted_at is None]
            store = next(
                (s for s in candidates if s.is_default), candidates[0] if candidates else None
            )
        if store is None:
            raise ConfigurationError(
                "No active store is connected for this workspace. Add a store "
                "in the admin dashboard to enable order and product tools."
            )
        if store.tenant_id != tenant_id:
            raise NotFoundError("Store does not belong to this tenant.")
        integration = await self.stores.get_integration(store.id)
        if integration is None or integration.credentials_encrypted is None:
            raise ConfigurationError(
                f"Store '{store.name}' has no integration credentials. Configure "
                "the Magento base URL and access token in the admin dashboard."
            )
        return store, self.factory.create(store, integration)

    async def mark_health(self, store_id: uuid.UUID, ok: bool, error: str | None = None) -> None:
        """Persist last health-check state for the dashboard."""
        integration = await self.stores.get_integration(store_id)
        if integration is None:
            return
        from datetime import UTC, datetime

        integration.last_health_check_at = datetime.now(UTC)
        integration.last_health_status = "healthy" if ok else "unhealthy"
        integration.last_health_error = error
        integration.is_connected = ok or integration.is_connected
        await self.db.flush()
