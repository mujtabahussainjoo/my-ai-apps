"""Anthropic provider adapter (async SDK)."""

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


class AnthropicProvider(LLMProvider):
    """Claude Messages API via the official async SDK."""

    name = "anthropic"

    def __init__(self, api_key: str, *, api_base_url: str | None = None) -> None:
        from anthropic import AsyncAnthropic

        self._client: Any = AsyncAnthropic(api_key=api_key, base_url=api_base_url)

    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Generate a completion (system prompt passed separately)."""
        system, messages = self._split(request.messages)
        try:
            response: Any = await self._client.messages.create(
                model=request.model_id,
                system=system,
                messages=messages,
                temperature=request.temperature,
                top_p=request.top_p,
                max_tokens=request.max_output_tokens,
                timeout=request.timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001
            self._raise(exc, request.model_id)
        content = "".join(block.text for block in response.content if block.type == "text")
        usage: Any = getattr(response, "usage", None)
        return LLMResponse(
            content=content,
            model_id=getattr(response, "model", request.model_id),
            tokens_in=getattr(usage, "input_tokens", 0) or 0,
            tokens_out=getattr(usage, "output_tokens", 0) or 0,
            finish_reason=getattr(response, "stop_reason", "stop") or "stop",
        )

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        """Stream content chunks."""
        system, messages = self._split(request.messages)
        try:
            async with self._client.messages.stream(
                model=request.model_id,
                system=system,
                messages=messages,
                temperature=request.temperature,
                top_p=request.top_p,
                max_tokens=request.max_output_tokens,
                timeout=request.timeout_seconds,
            ) as stream:
                async for text in stream.text_stream:
                    yield text
        except Exception as exc:  # noqa: BLE001
            self._raise(exc, request.model_id)

    async def health_check(self, timeout_seconds: int = 5) -> bool:
        """Verify connectivity + auth with a tiny completion."""
        try:
            await self._client.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=1,
                messages=[{"role": "user", "content": "ping"}],
                timeout=timeout_seconds,
            )
            return True
        except Exception as exc:  # noqa: BLE001
            logger.info("provider.health_failed", provider=self.name, error=str(exc))
            raise ProviderError(self.name, f"Health check failed: {exc}") from exc

    @staticmethod
    def _split(messages: list[LLMMessage]) -> tuple[str | None, list[dict[str, str]]]:
        """Anthropic requires the system prompt as a top-level parameter."""
        system = "\n".join(m.content for m in messages if m.role == "system") or None
        chat = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        return system, chat

    def _raise(self, exc: Exception, model_id: str) -> None:
        """Normalize SDK exceptions into ProviderError."""
        name = type(exc).__name__
        if "Connection" in name:
            raise ProviderUnavailableError(self.name, f"{name}: {exc}") from exc
        raise ProviderError(self.name, f"{name} ({model_id}): {exc}") from exc
