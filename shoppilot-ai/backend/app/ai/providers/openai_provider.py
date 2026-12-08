"""OpenAI provider adapter (async SDK)."""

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


class OpenAIProvider(LLMProvider):
    """OpenAI Chat Completions via the official async SDK."""

    name = "openai"

    def __init__(self, api_key: str, *, api_base_url: str | None = None) -> None:
        from openai import AsyncOpenAI

        self._client: Any = AsyncOpenAI(api_key=api_key, base_url=api_base_url, timeout=120.0)

    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Generate a completion."""
        try:
            response: Any = await self._client.chat.completions.create(
                model=request.model_id,
                messages=[self._to_sdk_message(m) for m in request.messages],
                temperature=request.temperature,
                top_p=request.top_p,
                max_tokens=request.max_output_tokens,
                timeout=request.timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001 — normalized into ProviderError
            self._raise(exc, request.model_id)
        choice: Any = response.choices[0]
        usage: Any = getattr(response, "usage", None)
        return LLMResponse(
            content=choice.message.content or "",
            model_id=getattr(response, "model", request.model_id),
            tokens_in=getattr(usage, "prompt_tokens", 0) or 0,
            tokens_out=getattr(usage, "completion_tokens", 0) or 0,
            finish_reason=getattr(choice, "finish_reason", "stop") or "stop",
            raw={"id": getattr(response, "id", None)},
        )

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        """Stream content chunks."""
        try:
            stream: Any = await self._client.chat.completions.create(
                model=request.model_id,
                messages=[self._to_sdk_message(m) for m in request.messages],
                temperature=request.temperature,
                top_p=request.top_p,
                max_tokens=request.max_output_tokens,
                timeout=request.timeout_seconds,
                stream=True,
            )
            async for event in stream:
                if event.choices and event.choices[0].delta.content:
                    yield event.choices[0].delta.content
        except Exception as exc:  # noqa: BLE001
            self._raise(exc, request.model_id)

    async def health_check(self, timeout_seconds: int = 5) -> bool:
        """Verify connectivity + auth with a trivial model list call."""
        try:
            await self._client.models.list(timeout=timeout_seconds)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.info("provider.health_failed", provider=self.name, error=str(exc))
            raise ProviderError(self.name, f"Health check failed: {exc}") from exc

    @staticmethod
    def _to_sdk_message(message: LLMMessage) -> dict[str, str]:
        """Map a neutral message to the SDK format."""
        return {"role": message.role, "content": message.content}

    def _raise(self, exc: Exception, model_id: str) -> None:
        """Normalize SDK exceptions into ProviderError."""
        name = type(exc).__name__
        if "APIConnection" in name or "Connect" in name:
            raise ProviderUnavailableError(self.name, f"{name}: {exc}") from exc
        raise ProviderError(self.name, f"{name} ({model_id}): {exc}") from exc
