"""AI provider configuration service (shared by REST and GraphQL).

Secrets are encrypted at rest (Fernet) and never returned in plaintext —
API responses carry a masked preview only.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.providers.base import LLMProvider, ProviderError
from app.ai.providers.registry import create_provider, provider_types
from app.core.exceptions import (
    AppError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from app.core.rbac import PermissionCode
from app.core.security import SecretCipher, mask_secret
from database.models import ProviderConfig, ProviderCredential
from database.repositories import ModelConfigRepository, ProviderRepository

logger = structlog.get_logger(__name__)


class ConnectionTestResult:
    """Outcome of a provider connection test."""

    def __init__(self, ok: bool, detail: str) -> None:
        self.ok = ok
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        """Serializable form for API responses."""
        return {"ok": self.ok, "detail": self.detail}


class ProviderService:
    """CRUD + credential management + connectivity tests for LLM providers."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.providers = ProviderRepository(db)
        self.models = ModelConfigRepository(db)
        self.cipher = SecretCipher()

    # ------------------------------------------------------------------ CRUD
    async def create_provider(
        self,
        tenant_id: uuid.UUID | None,
        *,
        name: str,
        provider_type: str,
        api_key: str | None = None,
        api_base_url: str | None = None,
        organization_id: str | None = None,
        project_id: str | None = None,
        is_enabled: bool = True,
        is_default: bool = False,
    ) -> ProviderConfig:
        """Create a provider, encrypting the API key if given."""
        if provider_type not in provider_types():
            raise ValueError(
                f"Unsupported provider type: {provider_type}. Supported: {provider_types()}"
            )
        if await self.providers.get_by_name(tenant_id, name) is not None:
            raise ConflictError(f"Provider name already exists: {name}")
        provider = await self.providers.add(
            ProviderConfig(
                tenant_id=tenant_id,
                name=name,
                provider_type=provider_type,
                api_base_url=api_base_url,
                organization_id=organization_id,
                project_id=project_id,
                is_enabled=is_enabled,
                is_default=is_default,
            )
        )
        if api_key:
            await self._store_credential(provider, api_key)
        if is_default:
            await self._unset_other_defaults(tenant_id, provider.id)
        logger.info("provider.created", provider_id=str(provider.id), type=provider_type)
        return provider

    async def get_provider(self, provider_id: uuid.UUID) -> ProviderConfig:
        """Fetch a provider with credentials + models or raise NotFound."""
        provider = await self.providers.get_with_details(provider_id)
        if provider is None:
            raise NotFoundError("Provider not found.")
        return provider

    async def list_providers(
        self,
        tenant_id: uuid.UUID | None,
        *,
        page: int = 1,
        page_size: int = 25,
        is_enabled: bool | None = None,
    ) -> tuple[list[ProviderConfig], int]:
        """Paginate providers for a scope."""
        result = await self.providers.list_for_tenant(
            tenant_id, page=page, page_size=min(page_size, 100), is_enabled=is_enabled
        )
        return list(result.items), result.total

    async def update_provider(
        self,
        provider_id: uuid.UUID,
        *,
        name: str | None = None,
        api_key: str | None = None,
        api_base_url: str | None = None,
        organization_id: str | None = None,
        project_id: str | None = None,
        is_enabled: bool | None = None,
        is_default: bool | None = None,
    ) -> ProviderConfig:
        """Update a provider; a non-None api_key rotates the credential."""
        provider = await self.get_provider(provider_id)
        if name is not None:
            provider.name = name
        if api_base_url is not None:
            provider.api_base_url = api_base_url
        if organization_id is not None:
            provider.organization_id = organization_id
        if project_id is not None:
            provider.project_id = project_id
        if is_enabled is not None:
            provider.is_enabled = is_enabled
        if is_default:
            provider.is_default = True
            await self._unset_other_defaults(provider.tenant_id, provider.id)
        elif is_default is False:
            provider.is_default = False
        if api_key is not None:
            await self._store_credential(provider, api_key)
            logger.info("provider.credential_rotated", provider_id=str(provider_id))
        await self.db.flush()
        logger.info("provider.updated", provider_id=str(provider_id))
        return provider

    async def delete_provider(self, provider_id: uuid.UUID) -> None:
        """Hard-delete a provider (cascade removes credential + models)."""
        provider = await self.get_provider(provider_id)
        await self.db.delete(provider)
        await self.db.flush()
        logger.info("provider.deleted", provider_id=str(provider_id))

    # ---------------------------------------------------------- credentials
    async def _store_credential(self, provider: ProviderConfig, api_key: str) -> None:
        """Encrypt + persist the credential with a masked preview.

        Updates the existing row in place when present (rotation), otherwise
        creates it — no lazy-load reads on the relationship.
        """
        from sqlalchemy import select

        existing: ProviderCredential | None = (
            await self.db.execute(
                select(ProviderCredential).where(ProviderCredential.provider_id == provider.id)
            )
        ).scalar_one_or_none()
        if existing is None:
            provider.credentials = ProviderCredential(
                provider_id=provider.id,
                credentials_encrypted=self.cipher.encrypt(api_key),
                masked_preview=mask_secret(api_key),
                last_rotated_at=datetime.now(UTC),
            )
        else:
            existing.credentials_encrypted = self.cipher.encrypt(api_key)
            existing.masked_preview = mask_secret(api_key)
            existing.last_rotated_at = datetime.now(UTC)

    def get_masked_credential(self, provider: ProviderConfig) -> str | None:
        """Masked preview for API responses — never plaintext."""
        return provider.credentials.masked_preview if provider.credentials else None

    def _decrypt_credential(self, provider: ProviderConfig) -> str | None:
        """Internal only — decrypted key for constructing the adapter."""
        if provider.credentials is None or not provider.credentials.credentials_encrypted:
            return None
        return self.cipher.decrypt(provider.credentials.credentials_encrypted)

    async def _unset_other_defaults(self, tenant_id: uuid.UUID | None, keep_id: uuid.UUID) -> None:
        """Enforce a single default per scope."""
        result = await self.providers.list_for_tenant(tenant_id, page=1, page_size=100)
        for other in result.items:
            if other.id != keep_id:
                other.is_default = False

    # --------------------------------------------------------- connectivity
    def build_adapter(self, provider: ProviderConfig) -> LLMProvider:
        """Construct the provider adapter with the decrypted credential."""
        if not provider.is_enabled:
            raise ValidationFailedError(f"Provider is disabled: {provider.name}")
        api_key = self._decrypt_credential(provider) or ""
        if provider.provider_type not in ("ollama", "openai_compatible") and not api_key:
            from app.core.exceptions import ConfigurationError

            raise ConfigurationError(
                f"No API key configured for provider '{provider.name}'. "
                "Set it in the admin dashboard."
            )
        return create_provider(
            provider.provider_type,
            api_key=api_key,
            api_base_url=provider.api_base_url,
        )

    async def test_connection(self, provider_id: uuid.UUID) -> ConnectionTestResult:
        """Run a cheap live connectivity check."""
        provider = await self.get_provider(provider_id)
        try:
            adapter = self.build_adapter(provider)
        except (ProviderError, AppError) as exc:
            return ConnectionTestResult(False, exc.message)
        try:
            ok = await adapter.health_check()
        except (ProviderError, Exception) as exc:  # noqa: BLE001
            return ConnectionTestResult(False, str(exc))
        finally:
            await adapter.close()
        return ConnectionTestResult(ok, "reachable" if ok else "unreachable")

    @staticmethod
    def require_permission() -> list[PermissionCode]:
        """Permissions required for provider management (used by the API)."""
        return [PermissionCode.PROVIDERS_READ, PermissionCode.PROVIDERS_WRITE]
