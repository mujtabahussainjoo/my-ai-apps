"""Embedding providers — pluggable per the model registry.

``HashingEmbeddingProvider`` is a real, deterministic feature-hashing
embedder (no API keys, consistent across processes) used as the dev/default.
``OpenAIEmbeddingProvider`` is selected when an embedding model is configured.
"""

from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any, ClassVar

import structlog

logger = structlog.get_logger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


class EmbeddingProvider(ABC):
    """Contract for embedding generation."""

    name: ClassVar[str]
    dimensions: ClassVar[int]

    @abstractmethod
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of texts (L2-normalized)."""


class HashingEmbeddingProvider(EmbeddingProvider):
    """Feature-hashing bag-of-words embeddings (deterministic, offline).

    Real technique (hashing trick): tokens are hashed into a fixed-dimensional
    space with term frequency weighting and L2 normalization. Semantically
    shallow (lexical) but consistent — used as the default dev embedder.
    """

    name = "hashing_local"
    dimensions = 256

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed each text."""
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        """Hash tokens into the vector space."""
        vec = [0.0] * self.dimensions
        tokens = _TOKEN_RE.findall(text.lower())
        for token in tokens:
            idx = int(hashlib.sha1(token.encode()).hexdigest(), 16) % self.dimensions
            vec[idx] += 1.0
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """OpenAI embeddings via the official SDK."""

    name = "openai"
    dimensions = 1536

    def __init__(self, api_key: str, *, api_base_url: str | None = None) -> None:
        from openai import AsyncOpenAI

        self._client: Any = AsyncOpenAI(api_key=api_key, base_url=api_base_url)

    async def aembed(self, texts: Sequence[str]) -> list[list[float]]:
        """Async embedding generation."""
        response: Any = await self._client.embeddings.create(
            model="text-embedding-3-small",
            input=list(texts),
        )
        return [item.embedding for item in response.data]

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Sync wrapper for interface parity (rarely used; async preferred)."""
        import asyncio

        return asyncio.run(self.aembed(texts))
