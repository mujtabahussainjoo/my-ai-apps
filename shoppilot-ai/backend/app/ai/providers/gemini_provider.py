"""Google Gemini provider adapter (google-genai SDK)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import structlog

from app.ai.providers.base import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderError,
    ProviderUnavailableError,
)

logger = structlog.get_logger(__name__)


class GeminiProvider(LLMProvider):
    """Gemini generateContent via the google-genai SDK."""

    name = "gemini"

    def __init__(self, api_key: str, *, api_base_url: str | None = None) -> None:
        from google import genai

        client_kwargs: dict[str, Any] = {"api_key": api_key}
        if api_base_url:
            client_kwargs["http_options"] = {"base_url": api_base_url}
        self._client: Any = genai.Client(**client_kwargs)

    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Generate a completion."""
        contents = [
            {"role": "user" if m.role != "assistant" else "model", "parts": [{"text": m.content}]}
            for m in request.messages
        ]
        config: dict[str, Any] = {
            "temperature": request.temperature,
            "top_p": request.top_p,
            "max_output_tokens": request.max_output_tokens,
        }
        system = "\n".join(m.content for m in request.messages if m.role == "system")
        if system:
            config["system_instruction"] = system
        try:
            response: Any = await self._client.aio.models.generate_content(
                model=request.model_id,
                contents=contents,
                config=config,
            )
        except Exception as exc:  # noqa: BLE001
            self._raise(exc, request.model_id)
        usage: Any = getattr(response, "usage_metadata", None)
        return LLMResponse(
            content=response.text or "",
            model_id=request.model_id,
            tokens_in=getattr(usage, "prompt_token_count", 0) or 0,
            tokens_out=getattr(usage, "candidates_token_count", 0) or 0,
        )

    async def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        """Stream content chunks."""
        try:
            async for chunk in await self._client.aio.models.generate_content_stream(
                model=request.model_id,
                contents=[
                    {
                        "role": "user" if m.role != "assistant" else "model",
                        "parts": [{"text": m.content}],
                    }
                    for m in request.messages
                ],
                config={
                    "temperature": request.temperature,
                    "max_output_tokens": request.max_output_tokens,
                },
            ):
                if chunk.text:
                    yield chunk.text
        except Exception as exc:  # noqa: BLE001
            self._raise(exc, request.model_id)

    async def health_check(self, timeout_seconds: int = 5) -> bool:
        """Verify auth/connectivity with a tiny completion."""
        try:
            await self._client.aio.models.generate_content(
                model="gemini-2.0-flash-lite",
                contents="ping",
                config={"max_output_tokens": 1},
            )
            return True
        except Exception as exc:  # noqa: BLE001
            logger.info("provider.health_failed", provider=self.name, error=str(exc))
            raise ProviderError(self.name, f"Health check failed: {exc}") from exc

    def _raise(self, exc: Exception, model_id: str) -> None:
        """Normalize SDK exceptions into ProviderError."""
        name = type(exc).__name__
        if "Connect" in name or "Timeout" in name:
            raise ProviderUnavailableError(self.name, f"{name}: {exc}") from exc
        raise ProviderError(self.name, f"{name} ({model_id}): {exc}") from exc
