"""Ollama provider adapter (local LLM server, official async client)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import structlog

from app.ai.providers.base import (
    LLMMessage,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderError,
    ProviderUnavailableError,
)

logger = structlog.get_logger(__name__)


class OllamaProvider(LLMProvider):
    """Ollama /api/chat via the official async client."""

    name = "ollama"

    def __init__(self, api_key: str = "", *, api_base_url: str | None = None) -> None:
        from ollama import AsyncClient

        self._client: Any = AsyncClient(host=api_base_url or "http://localhost:11434")

    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Generate a completion."""
        try:
            response: Any = await self._client.chat(
                model=request.model_id,
                messages=[self._to_sdk_message(m) for m in request.messages],
                options={
                    "temperature": request.temperature,
                    "top_p": request.top_p,
                    "num_predict": request.max_output_tokens,
                },
                keep_alive="5m",
            )
        except Exception as exc:  # noqa: BLE001
            self._raise(exc, request.model_id)
        usage = response.get("usage") or {}
        return LLMResponse(
            content=response.get("message", {}).get("content", ""),
            model_id=response.get("model", request.model_id),
            tokens_in=int(usage.get("prompt_eval_count", 0) or 0),
            tokens_out=int(usage.get("eval_count", 0) or 0),
        )

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        """Stream content chunks."""
        try:
            async for chunk in await self._client.chat(
                model=request.model_id,
                messages=[self._to_sdk_message(m) for m in request.messages],
                options={
                    "temperature": request.temperature,
                    "num_predict": request.max_output_tokens,
                },
                stream=True,
            ):
                content = chunk.get("message", {}).get("content")
                if content:
                    yield content
        except Exception as exc:  # noqa: BLE001
            self._raise(exc, request.model_id)

    async def health_check(self, timeout_seconds: int = 5) -> bool:
        """List local models as a liveness probe."""
        try:
            await self._client.list()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.info("provider.health_failed", provider=self.name, error=str(exc))
            raise ProviderError(self.name, f"Health check failed: {exc}") from exc

    @staticmethod
    def _to_sdk_message(message: LLMMessage) -> dict[str, str]:
        """Map a neutral message to the Ollama format."""
        return {"role": message.role, "content": message.content}

    def _raise(self, exc: Exception, model_id: str) -> None:
        """Normalize SDK exceptions into ProviderError."""
        name = type(exc).__name__
        if "Connect" in name or "ResponseError" in name:
            raise ProviderUnavailableError(self.name, f"{name}: {exc}") from exc
        raise ProviderError(self.name, f"{name} ({model_id}): {exc}") from exc
