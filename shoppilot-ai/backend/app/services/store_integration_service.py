"""Store integration service (shared by REST endpoints and tools)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthorizationError, NotFoundError
from app.core.security import SecretCipher, mask_secret
from app.integrations.ecommerce import StoreResolver
from database.models import Store, StoreIntegration
from database.repositories import StoreRepository

logger = structlog.get_logger(__name__)


class StoreIntegrationService:
    """Manage per-store integration credentials (encrypted at rest)."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.stores = StoreRepository(db)
        self.cipher = SecretCipher()

    async def get_store_owned(self, store_id: uuid.UUID, tenant_id: uuid.UUID) -> Store:
        """Fetch a store, enforcing tenant ownership."""
        store = await self.stores.get(store_id)
        if store is None or store.deleted_at is not None:
            raise NotFoundError("Store not found.")
        if store.tenant_id != tenant_id:
            raise AuthorizationError("Store belongs to a different tenant.")
        return store

    async def save_credentials(
        self, store_id: uuid.UUID, tenant_id: uuid.UUID, *, api_base_url: str, access_token: str
    ) -> StoreIntegration:
        """Create or update the integration (token encrypted, preview masked)."""
        store = await self.get_store_owned(store_id, tenant_id)
        integration = await self.stores.get_integration(store_id)
        if integration is None:
            integration = StoreIntegration(
                store_id=store_id,
                integration_type=f"{store.platform}_rest",
                api_base_url=api_base_url,
                credentials_encrypted=self.cipher.encrypt(access_token),
                credential_last_rotated_at=datetime.now(UTC),
                # Tentatively connected; the next health check finalizes it.
                is_connected=True,
            )
            self.db.add(integration)
        else:
            integration.api_base_url = api_base_url
            integration.credentials_encrypted = self.cipher.encrypt(access_token)
            integration.credential_last_rotated_at = datetime.now(UTC)
        await self.db.flush()
        logger.info("store_integration.saved", store_id=str(store_id))
        return integration

    async def get_masked(
        self, store_id: uuid.UUID, tenant_id: uuid.UUID
    ) -> dict[str, object] | None:
        """Masked integration view — never plaintext."""
        await self.get_store_owned(store_id, tenant_id)
        integration = await self.stores.get_integration(store_id)
        if integration is None:
            return None
        return {
            "store_id": store_id,
            "integration_type": integration.integration_type,
            "api_base_url": integration.api_base_url,
            "credential_masked": (
                mask_secret(self._preview_token(integration))
                if integration.credentials_encrypted
                else None
            ),
            "credential_last_rotated_at": integration.credential_last_rotated_at,
            "is_connected": integration.is_connected,
            "last_health_check_at": integration.last_health_check_at,
            "last_health_status": integration.last_health_status,
            "last_health_error": integration.last_health_error,
        }

    async def delete_credentials(self, store_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
        """Remove stored credentials."""
        await self.get_store_owned(store_id, tenant_id)
        integration = await self.stores.get_integration(store_id)
        if integration is not None:
            integration.credentials_encrypted = None
            integration.is_connected = False
            await self.db.flush()
            logger.info("store_integration.deleted", store_id=str(store_id))

    async def test_connection(self, store_id: uuid.UUID, tenant_id: uuid.UUID) -> dict[str, object]:
        """Live health check through the real adapter."""
        await self.get_store_owned(store_id, tenant_id)  # ownership check
        integration = await self.stores.get_integration(store_id)
        if integration is None or integration.credentials_encrypted is None:
            return {"ok": False, "detail": "No credentials configured for this store."}
        resolver = StoreResolver(self.db)
        try:
            _, adapter = await resolver.resolve(tenant_id=tenant_id, store_id=store_id)
            ok = await adapter.health_check()
            detail = "reachable" if ok else "unreachable"
        except Exception as exc:  # noqa: BLE001 — surfaced as structured result
            ok, detail = False, str(exc)[:300]
        await resolver.mark_health(store_id, ok, None if ok else detail)
        logger.info("store_integration.tested", store_id=str(store_id), ok=ok)
        return {"ok": ok, "detail": detail}

    def _preview_token(self, integration: StoreIntegration) -> str:
        """Best-effort masked preview (last 4 of the token)."""
        decrypted = self.cipher.decrypt(integration.credentials_encrypted or "")
        return decrypted or ""
