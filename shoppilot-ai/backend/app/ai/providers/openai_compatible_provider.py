"""Generic OpenAI-compatible provider adapter (self-hosted gateways, vLLM…)."""

from __future__ import annotations

import structlog

from app.ai.providers.base import ProviderError, ProviderUnavailableError
from app.ai.providers.openai_provider import OpenAIProvider

logger = structlog.get_logger(__name__)


class OpenAICompatibleProvider(OpenAIProvider):
    """OpenAI-compatible providers that expose a custom base URL."""

    name = "openai_compatible"

    def __init__(
        self,
        api_key: str = "",
        *,
        api_base_url: str = "http://localhost:8000/v1",
    ) -> None:
        """Reuses the OpenAI SDK pointed at the compatible endpoint."""
        super().__init__(api_key or "not-required", api_base_url=api_base_url)

    def _raise(self, exc: Exception, model_id: str) -> None:
        """Normalize SDK exceptions into ProviderError (base naming)."""
        name = type(exc).__name__
        if "APIConnection" in name or "Connect" in name:
            raise ProviderUnavailableError(self.name, f"{name}: {exc}") from exc
        raise ProviderError(self.name, f"{name} ({model_id}): {exc}") from exc
