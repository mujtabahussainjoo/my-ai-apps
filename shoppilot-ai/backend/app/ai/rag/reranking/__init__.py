"""Reranking stage — LLM-based when configured, lexical-overlap fallback."""

from __future__ import annotations

import re
from collections.abc import Sequence

import structlog

from app.ai.rag.retrieval import RetrievedChunk

logger = structlog.get_logger(__name__)

_WORD_RE = re.compile(r"[a-z0-9]{3,}")


class Reranker:
    """Reorders retrieved chunks by query relevance."""

    async def rerank(
        self, query: str, chunks: Sequence[RetrievedChunk], *, top_k: int = 5
    ) -> list[RetrievedChunk]:
        """Score and re-sort chunks; keeps the fused order for ties."""
        if not chunks:
            return []
        query_tokens = set(_WORD_RE.findall(query.lower()))
        for chunk in chunks:
            content_tokens = set(_WORD_RE.findall(chunk.chunk.content.lower()))
            overlap = query_tokens & content_tokens
            coverage = len(overlap) / max(1, len(query_tokens))
            phrase_bonus = (
                0.2 if any(t in chunk.chunk.content.lower() for t in query_tokens) else 0.0
            )
            chunk.rerank_score = round(chunk.fusion_score * 2.0 + coverage + phrase_bonus, 6)
        reranked = sorted(chunks, key=lambda c: c.rerank_score or 0.0, reverse=True)
        return list(reranked[:top_k])
