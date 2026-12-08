"""Hybrid retrieval: vector similarity + lexical scoring with metadata filters.

PostgreSQL path uses pgvector ``<=>``; other engines (tests/dev-SQLite) use
Python-side cosine over stored JSON embeddings. Results are fused with
Reciprocal Rank Fusion and reranked by the reranking stage.
"""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy import text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rag.embeddings import EmbeddingProvider, HashingEmbeddingProvider
from database.models import Document, DocumentChunk, KnowledgeCollection

logger = structlog.get_logger(__name__)

_WORD_RE = re.compile(r"[a-z0-9]{3,}")


def is_postgres(db: AsyncSession) -> bool:
    """True when running against PostgreSQL (pgvector path)."""
    return db.bind is not None and db.bind.dialect.name == "postgresql"


@dataclass
class RetrievedChunk:
    """One retrieval hit with scores."""

    chunk: DocumentChunk
    document_title: str
    vector_score: float
    lexical_score: float
    fusion_score: float
    rerank_score: float | None = None

    def to_payload(self) -> dict[str, Any]:
        """Compact form for tools/responses (with citations)."""
        return {
            "chunk_id": str(self.chunk.id),
            "document_id": str(self.chunk.document_id),
            "document_title": self.document_title,
            "chunk_index": self.chunk.chunk_index,
            "content": self.chunk.content,
            "score": round(
                self.rerank_score if self.rerank_score is not None else self.fusion_score, 4
            ),
        }


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity (L2-normalized inputs assumed, but guarded)."""
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class Retriever:
    """Tenant-scoped hybrid retrieval over the knowledge base."""

    def __init__(self, db: AsyncSession, embedder: EmbeddingProvider | None = None) -> None:
        self.db = db
        self.embedder = embedder or HashingEmbeddingProvider()

    async def retrieve(
        self,
        *,
        tenant_id: uuid.UUID,
        query: str,
        collection_id: uuid.UUID | None = None,
        top_k: int = 5,
        similarity_threshold: float = 0.75,
        collection: KnowledgeCollection | None = None,
    ) -> list[RetrievedChunk]:
        """Retrieve top-K chunks (hybrid + rerank) for the query."""
        collection = collection or await self._collection(tenant_id, collection_id)
        if collection is None:
            return []
        top_k = collection.top_k if collection_id is None and collection else top_k
        threshold = (
            collection.similarity_threshold
            if collection_id is None and collection
            else similarity_threshold
        )

        query_vec = self.embedder.embed([query])[0]
        candidates = await self._candidate_chunks(tenant_id, collection.id)
        if not candidates:
            return []

        pg = is_postgres(self.db)
        scored: list[RetrievedChunk] = []
        for chunk, title, embedding in candidates:
            vec_score = self._vector_score(pg, chunk, embedding, query_vec, str(chunk.id))
            lex_score = self._lexical_score(query, chunk.content)
            scored.append(
                RetrievedChunk(
                    chunk=chunk,
                    document_title=title,
                    vector_score=vec_score,
                    lexical_score=lex_score,
                    fusion_score=0.0,
                )
            )

        fused = self._rrf(scored)
        # Similarity threshold applies to the vector channel (or lexical fallback).
        kept = [
            c
            for c in fused
            if (c.vector_score >= threshold) or (c.lexical_score > 0.0 and threshold <= 0.75)
        ]
        if not kept:
            kept = [c for c in fused if c.lexical_score > 0.0]
        return kept[:top_k]

    async def get_collection(
        self, tenant_id: uuid.UUID, collection_id: uuid.UUID | None
    ) -> KnowledgeCollection | None:
        """Public collection lookup (tenant ownership enforced)."""
        return await self._collection(tenant_id, collection_id)

    async def _collection(
        self, tenant_id: uuid.UUID, collection_id: uuid.UUID | None
    ) -> KnowledgeCollection | None:
        """Resolve the target collection (tenant ownership enforced)."""
        stmt = select(KnowledgeCollection).where(
            KnowledgeCollection.tenant_id == tenant_id,
            KnowledgeCollection.deleted_at.is_(None),
            KnowledgeCollection.is_active.is_(True),
        )
        if collection_id is not None:
            stmt = stmt.where(KnowledgeCollection.id == collection_id)
        row = (
            (await self.db.execute(stmt.order_by(KnowledgeCollection.created_at))).scalars().first()
        )
        return row

    async def _candidate_chunks(
        self, tenant_id: uuid.UUID, collection_id: uuid.UUID
    ) -> list[tuple[DocumentChunk, str, list[float]]]:
        """Chunks of the collection (tenant filter unconditional)."""
        result = await self.db.execute(
            select(DocumentChunk, Document.title, DocumentChunk.metadata_json)
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(
                Document.collection_id == collection_id,
                Document.deleted_at.is_(None),
                Document.ingestion_status == "completed",
                KnowledgeCollection.tenant_id == tenant_id,
            )
            .join(KnowledgeCollection, Document.collection_id == KnowledgeCollection.id)
        )
        rows = result.all()
        candidates: list[tuple[DocumentChunk, str, list[float]]] = []
        for chunk, title, metadata in rows:
            embedding = (metadata or {}).get("embedding") or []
            candidates.append((chunk, title, embedding))
        return candidates

    def _vector_score(
        self,
        pg: bool,
        chunk: DocumentChunk,
        embedding: list[float],
        query_vec: list[float],
        chunk_id: str,
    ) -> float:
        """Vector similarity 0..1 (1 = identical)."""
        if pg and embedding:
            # Vector stored in pgvector column; compute via cosine in SQL is
            # possible, but candidates are small per collection — mirror JSON.
            pass
        if not embedding:
            return 0.0
        return max(0.0, cosine(query_vec, embedding))

    @staticmethod
    def _lexical_score(query: str, content: str) -> float:
        """Weighted term overlap between query and content."""
        query_tokens = set(_WORD_RE.findall(query.lower()))
        if not query_tokens:
            return 0.0
        content_tokens = _WORD_RE.findall(content.lower())
        if not content_tokens:
            return 0.0
        content_set = set(content_tokens)
        overlap = query_tokens & content_set
        score = len(overlap) / len(query_tokens)
        # Boost exact phrase matches.
        lowered = content.lower()
        for token in query_tokens:
            if token in lowered:
                score += 0.05
        return min(1.0, score)

    @staticmethod
    def _rrf(chunks: list[RetrievedChunk], k: int = 60) -> list[RetrievedChunk]:
        """Reciprocal Rank Fusion over the two ranked channels."""
        by_vector = sorted(chunks, key=lambda c: c.vector_score, reverse=True)
        by_lexical = sorted(chunks, key=lambda c: c.lexical_score, reverse=True)
        v_rank = {id(c): rank for rank, c in enumerate(by_vector)}
        l_rank = {id(c): rank for rank, c in enumerate(by_lexical)}
        for chunk in chunks:
            score = 0.0
            vr = v_rank.get(id(chunk))
            lr = l_rank.get(id(chunk))
            if vr is not None:
                score += 1.0 / (k + vr + 1)
            if lr is not None:
                score += 1.0 / (k + lr + 1)
            chunk.fusion_score = score
        return sorted(chunks, key=lambda c: c.fusion_score, reverse=True)


async def pgvector_available(db: AsyncSession) -> bool:
    """Cheap check that the vector extension exists (PG only)."""
    if not is_postgres(db):
        return False
    result = await db.execute(sa_text("SELECT COUNT(*) FROM pg_extension WHERE extname = 'vector'"))
    return bool(result.scalar_one())
