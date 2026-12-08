"""LLM client — resolves model config + provider adapter per purpose.

Agents call this client, never the provider SDKs directly. When no model is
configured for the purpose (dev without keys), ``available`` is False and the
orchestrator falls back to deterministic behavior.
"""

from __future__ import annotations

import uuid
from typing import Any

import structlog

from app.ai.providers.base import (
    LLMMessage,
    LLMProvider,
    LLMRequest,
    LLMResponse,
)
from app.core.exceptions import AppError, ConfigurationError
from app.services.model_service import ModelService
from app.services.provider_service import ProviderService

logger = structlog.get_logger(__name__)


class LLMClient:
    """Purpose-oriented façade over the provider abstraction."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self.model_service = ModelService(db)
        self.provider_service = ProviderService(db)

    async def available(self, tenant_id: uuid.UUID | None, purpose: str) -> bool:
        """True when a model + provider can be resolved for the purpose."""
        try:
            await self._resolve(tenant_id, purpose)
            return True
        except AppError:
            return False

    async def complete(
        self,
        messages: list[LLMMessage | dict[str, str]],
        tenant_id: uuid.UUID | None,
        purpose: str = "conversation",
        *,
        agent_model_override: uuid.UUID | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        """Generate a completion (raises ConfigurationError when unconfigured)."""
        config, adapter = await self._resolve(
            tenant_id, purpose, agent_model_override=agent_model_override
        )
        normalized: list[LLMMessage] = [
            m if isinstance(m, LLMMessage) else LLMMessage(**m) for m in messages
        ]
        # Persisted roles use the conversation vocabulary ("customer"); the
        # wire contract only accepts provider-standard roles.
        normalized = [self._normalize_role(m) for m in normalized]
        request = LLMRequest(
            messages=normalized,
            model_id=config.model_id,
            temperature=temperature if temperature is not None else config.temperature,
            top_p=config.top_p,
            max_output_tokens=max_output_tokens or config.max_output_tokens,
            timeout_seconds=config.timeout_seconds,
        )
        try:
            return await adapter.complete(request)
        finally:
            await adapter.close()

    @staticmethod
    def _normalize_role(message: LLMMessage) -> LLMMessage:
        """Map persisted roles to provider-standard roles (customer → user)."""
        if message.role == "customer":
            return LLMMessage(role="user", content=message.content)
        return message

    async def complete_json(self, prompt: str, purpose: str, *, max_tokens: int = 64) -> str:
        """Completion used for classification-style prompts."""
        response = await self.complete(
            [LLMMessage(role="user", content=prompt)],
            tenant_id=None,
            purpose=purpose,
            max_output_tokens=max_tokens,
            temperature=0.0,
        )
        return response.content

    async def _resolve(
        self,
        tenant_id: uuid.UUID | None,
        purpose: str,
        *,
        agent_model_override: uuid.UUID | None = None,
    ) -> tuple[Any, LLMProvider]:
        """Resolve model config + construct the provider adapter."""
        config = await self.model_service.resolve_for_purpose(
            tenant_id, purpose, agent_model_override=agent_model_override
        )
        provider = await self.provider_service.get_provider(config.provider_id)
        if not provider.is_enabled:
            raise ConfigurationError(f"Provider '{provider.name}' is disabled.")
        adapter = self.provider_service.build_adapter(provider)
        return config, adapter
