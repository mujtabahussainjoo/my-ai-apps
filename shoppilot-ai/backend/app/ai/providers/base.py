"""LLM provider abstraction.

Agents depend on this interface only — adding a provider never touches agent
code. Implementations live in sibling modules and register in ``registry.py``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, ClassVar


@dataclass(frozen=True)
class LLMMessage:
    """Provider-neutral chat message."""

    role: str  # system | user | assistant | tool
    content: str


@dataclass(frozen=True)
class LLMRequest:
    """Provider-neutral completion request."""

    messages: list[LLMMessage]
    model_id: str
    temperature: float = 0.3
    top_p: float = 1.0
    max_output_tokens: int = 1024
    timeout_seconds: int = 60
    stream: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMResponse:
    """Provider-neutral completion result with usage accounting."""

    content: str
    model_id: str
    tokens_in: int = 0
    tokens_out: int = 0
    finish_reason: str = "stop"
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def total_tokens(self) -> int:
        """Total tokens billed for the call."""
        return self.tokens_in + self.tokens_out


class ProviderError(Exception):
    """Provider-neutral error raised by adapters."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.message = message


class ProviderUnavailableError(ProviderError):
    """Network/connectivity failure against the provider."""


class LLMProvider(ABC):
    """Contract every provider adapter must satisfy."""

    name: ClassVar[str]

    @abstractmethod
    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Generate a completion for *request*."""

    @abstractmethod
    def stream(self, request: LLMRequest) -> AsyncIterator[str]:
        """Stream content chunks for *request* (async generator)."""

    @abstractmethod
    async def health_check(self, timeout_seconds: int = 5) -> bool:
        """Cheap liveness probe (auth/connectivity)."""

    async def close(self) -> None:  # noqa: B027 — optional lifecycle hook
        """Release provider-managed resources (optional; default no-op)."""
