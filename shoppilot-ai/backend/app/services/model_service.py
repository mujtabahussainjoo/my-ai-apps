"""Model registry service: per-purpose model resolution (shared by transports).

Resolution order: agent override → tenant purpose default → platform purpose
default → system defaults from environment configuration.
"""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import (
    ConfigurationError,
    NotFoundError,
    ValidationFailedError,
)
from database.models import ModelConfig, ProviderConfig
from database.repositories import ModelConfigRepository, ProviderRepository

logger = structlog.get_logger(__name__)

MODEL_PURPOSES = (
    "conversation",
    "intent_classification",
    "embedding",
    "reranking",
    "evaluation",
    "summarization",
    "suggestions",
)


class ModelService:
    """Model registry CRUD + purpose-based resolution."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.models = ModelConfigRepository(db)
        self.providers = ProviderRepository(db)

    async def create_model(
        self,
        provider_id: uuid.UUID,
        *,
        name: str,
        model_id: str,
        purpose: str,
        temperature: float = 0.3,
        top_p: float = 1.0,
        max_output_tokens: int = 1024,
        timeout_seconds: int = 60,
        max_retries: int = 2,
        supports_streaming: bool = True,
        context_window: int = 8192,
        cost_per_input_token: float | None = None,
        cost_per_output_token: float | None = None,
        is_enabled: bool = True,
        is_default_for_purpose: bool = False,
    ) -> ModelConfig:
        """Register a model against a provider."""
        if purpose not in MODEL_PURPOSES:
            raise ValidationFailedError(f"Unknown purpose: {purpose}. Supported: {MODEL_PURPOSES}")
        provider = await self.providers.get(provider_id)
        if provider is None:
            raise NotFoundError("Provider not found.")
        if is_default_for_purpose:
            await self._unset_other_defaults(provider.tenant_id, purpose, exclude=None)
        model = await self.models.add(
            ModelConfig(
                provider_id=provider_id,
                name=name,
                model_id=model_id,
                purpose=purpose,
                temperature=temperature,
                top_p=top_p,
                max_output_tokens=max_output_tokens,
                timeout_seconds=timeout_seconds,
                max_retries=max_retries,
                supports_streaming=supports_streaming,
                context_window=context_window,
                cost_per_input_token=cost_per_input_token,
                cost_per_output_token=cost_per_output_token,
                is_enabled=is_enabled,
                is_default_for_purpose=is_default_for_purpose,
            )
        )
        logger.info("model.created", model_id=model_id, purpose=purpose)
        return model

    async def get_model(self, model_config_id: uuid.UUID) -> ModelConfig:
        """Fetch a model config or raise NotFound."""
        model = await self.models.get(model_config_id)
        if model is None:
            raise NotFoundError("Model not found.")
        return model

    async def list_models_for_provider(
        self, provider_id: uuid.UUID, purpose: str | None = None
    ) -> list[ModelConfig]:
        """List a provider's models."""
        return await self.models.list_for_provider(provider_id, purpose=purpose)

    async def update_model(
        self,
        model_config_id: uuid.UUID,
        *,
        updates: dict[str, Any],
    ) -> ModelConfig:
        """Update whitelisted model fields."""
        allowed_fields = {
            "name",
            "model_id",
            "purpose",
            "temperature",
            "top_p",
            "max_output_tokens",
            "timeout_seconds",
            "max_retries",
            "supports_streaming",
            "context_window",
            "cost_per_input_token",
            "cost_per_output_token",
            "is_enabled",
            "is_default_for_purpose",
        }
        model = await self.get_model(model_config_id)
        for key, value in updates.items():
            if key not in allowed_fields:
                raise ValidationFailedError(f"Cannot update field: {key}")
            setattr(model, key, value)
        if updates.get("is_default_for_purpose"):
            provider = await self.providers.get(model.provider_id)
            await self._unset_other_defaults(
                provider.tenant_id if provider else None,
                model.purpose,
                exclude=model_config_id,
            )
        await self.db.flush()
        logger.info("model.updated", model_id=model.model_id)
        return model

    async def delete_model(self, model_config_id: uuid.UUID) -> None:
        """Remove a model registration."""
        model = await self.get_model(model_config_id)
        await self.db.delete(model)
        await self.db.flush()
        logger.info("model.deleted", model_id=model.model_id)

    async def resolve_for_purpose(
        self,
        tenant_id: uuid.UUID | None,
        purpose: str,
        *,
        agent_model_override: uuid.UUID | None = None,
    ) -> ModelConfig:
        """Resolve the model for a purpose (agent override → default → env fallback).

        Raises ConfigurationError when no DB model exists and the env fallback
        has no registered provider — callers surface an explicit, structured
        configuration error instead of failing silently.
        """
        if purpose not in MODEL_PURPOSES:
            raise ValidationFailedError(f"Unknown purpose: {purpose}")

        if agent_model_override is not None:
            model = await self.models.get(agent_model_override)
            if model is not None and model.is_enabled:
                return model

        for scope in (tenant_id, None):
            if scope is None and tenant_id is None:
                continue  # platform scope already tried
            model = await self.models.get_default_for_purpose(scope, purpose)
            if model is not None:
                return model

        settings = get_settings()
        if purpose == "conversation":
            raise ConfigurationError(
                "No model is configured for purpose 'conversation'. Register a "
                f"provider + model in the dashboard (env default: "
                f"{settings.default_llm_provider}/{settings.default_llm_model})."
            )
        raise ConfigurationError(f"No model configured for purpose '{purpose}'.")

    async def _unset_other_defaults(
        self,
        tenant_id: uuid.UUID | None,
        purpose: str,
        *,
        exclude: uuid.UUID | None,
    ) -> None:
        """Only one default model per (scope, purpose)."""
        models = await self._defaults_in_scope(tenant_id, purpose)
        for other in models:
            if other.id != exclude:
                other.is_default_for_purpose = False

    async def _defaults_in_scope(
        self, tenant_id: uuid.UUID | None, purpose: str
    ) -> list[ModelConfig]:
        """Models flagged default for a purpose within a scope."""
        from sqlalchemy import select

        result = await self.db.execute(
            select(ModelConfig)
            .join(ProviderConfig, ModelConfig.provider_id == ProviderConfig.id)
            .where(
                ProviderConfig.tenant_id == tenant_id,
                ModelConfig.purpose == purpose,
                ModelConfig.is_default_for_purpose.is_(True),
            )
        )
        return list(result.scalars().all())
