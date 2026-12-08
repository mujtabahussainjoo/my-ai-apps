"""Document ingestion service + Celery task.

Pipeline: parse → clean → chunk → embed → store (pgvector on PostgreSQL,
JSON embeddings everywhere) → status surfaced in the dashboard.
"""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy import text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rag.embeddings import EmbeddingProvider, HashingEmbeddingProvider
from app.ai.rag.ingestion import chunk_text, parse_document
from database.models import Document, DocumentChunk, KnowledgeCollection

logger = structlog.get_logger(__name__)


def is_postgres(db: AsyncSession) -> bool:
    """True when the session runs against PostgreSQL (pgvector available)."""
    return db.bind is not None and db.bind.dialect.name == "postgresql"


class IngestionService:
    """End-to-end document ingestion."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.embedder: EmbeddingProvider = HashingEmbeddingProvider()

    async def ingest_document(self, document_id: uuid.UUID) -> Document:
        """Process one document row (already uploaded with raw content)."""
        document = await self.db.get(Document, document_id)
        if document is None:
            raise ValueError(f"Document not found: {document_id}")
        collection = await self.db.get(KnowledgeCollection, document.collection_id)
        if collection is None:
            raise ValueError(f"Collection not found: {document.collection_id}")

        document.ingestion_status = "processing"
        await self.db.flush()
        try:
            raw = self._raw_content(document)
            parsed = parse_document(raw, document.mime_type, document.title)
            chunks = chunk_text(
                parsed,
                chunk_size=collection.chunk_size,
                chunk_overlap=collection.chunk_overlap,
            )
            # Remove previous chunks (re-ingestion).
            existing = (
                (
                    await self.db.execute(
                        select(DocumentChunk).where(DocumentChunk.document_id == document.id)
                    )
                )
                .scalars()
                .all()
            )
            for old in existing:
                await self.db.delete(old)

            embeddings = self.embedder.embed([c.content for c in chunks])
            for chunk, embedding in zip(chunks, embeddings, strict=False):
                record = DocumentChunk(
                    document_id=document.id,
                    chunk_index=chunk.index,
                    content=chunk.content,
                    token_count=chunk.token_estimate,
                    metadata_json={"embedding": embedding},
                )
                self.db.add(record)
                await self.db.flush()
                await self._sync_pgvector(record.id, embedding)

            document.ingestion_status = "completed"
            document.chunk_count = len(chunks)
            document.ingestion_error = None
        except Exception as exc:  # noqa: BLE001 — status surfaced to the dashboard
            document.ingestion_status = "failed"
            document.ingestion_error = str(exc)[:2000]
            logger.exception("ingestion.failed", document_id=str(document_id))
        await self.db.flush()
        logger.info(
            "ingestion.completed",
            document_id=str(document_id),
            status=document.ingestion_status,
            chunks=document.chunk_count,
        )
        return document

    def _raw_content(self, document: Document) -> bytes | str:
        """Content bytes for the parser (DB-stored payload or source URI)."""
        raw = (document.metadata_json or {}).get("raw_content")
        if raw:
            return str(raw)
        if document.source_uri:
            return document.source_uri  # fetched content handled at upload time
        raise ValueError("Document has no stored content to parse.")

    async def _sync_pgvector(self, chunk_id: uuid.UUID, embedding: list[float]) -> None:
        """Mirror the JSON embedding into the pgvector column (PostgreSQL only)."""
        if not is_postgres(self.db):
            return
        vector_literal = "[" + ",".join(f"{v:.6f}" for v in embedding) + "]"
        await self.db.execute(
            sa_text("UPDATE document_chunks SET embedding = CAST(:vec AS vector) WHERE id = :id"),
            {"vec": vector_literal, "id": str(chunk_id)},
        )


async def ingest_document_task(db: Any, document_id: uuid.UUID) -> Document:
    """Entry point used by the Celery task and the API fallback path."""
    return await IngestionService(db).ingest_document(document_id)
