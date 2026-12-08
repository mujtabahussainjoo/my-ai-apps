"""Provider registry — maps provider_type strings to adapter factories."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import structlog

from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.providers.base import LLMProvider
from app.ai.providers.gemini_provider import GeminiProvider
from app.ai.providers.ollama_provider import OllamaProvider
from app.ai.providers.openai_compatible_provider import OpenAICompatibleProvider
from app.ai.providers.openai_provider import OpenAIProvider

logger = structlog.get_logger(__name__)

Factory = Callable[..., LLMProvider]

_REGISTRY: dict[str, Factory] = {
    OpenAIProvider.name: OpenAIProvider,
    AnthropicProvider.name: AnthropicProvider,
    GeminiProvider.name: GeminiProvider,
    OllamaProvider.name: OllamaProvider,
    OpenAICompatibleProvider.name: OpenAICompatibleProvider,
}


def register_provider(provider_type: str, factory: Factory) -> None:
    """Register an adapter factory (extension point for custom providers)."""
    _REGISTRY[provider_type] = factory
    logger.info("provider.registered", provider_type=provider_type)


def provider_types() -> list[str]:
    """All registered provider types."""
    return sorted(_REGISTRY)


def create_provider(
    provider_type: str,
    *,
    api_key: str = "",
    api_base_url: str | None = None,
    **kwargs: Any,
) -> LLMProvider:
    """Instantiate a provider adapter (fail-loud on unknown types)."""
    factory = _REGISTRY.get(provider_type)
    if factory is None:
        raise ValueError(f"Unknown provider type: {provider_type}. Registered: {provider_types()}")
    return factory(api_key=api_key, api_base_url=api_base_url, **kwargs)
