"""Celery task for async document ingestion (runs in the worker)."""

from __future__ import annotations

import asyncio
import uuid

import structlog
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.worker import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(name="rag.ingest_document", bind=True, max_retries=2)  # type: ignore[misc]
def ingest_document(self: object, document_id: str) -> dict[str, str]:
    """Ingest one document: parse → chunk → embed → pgvector."""
    settings = get_settings()

    async def run() -> dict[str, str]:
        from app.ai.rag.pipelines import IngestionService

        engine = create_async_engine(settings.database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with factory() as session, session.begin():
                document = await IngestionService(session).ingest_document(uuid.UUID(document_id))
                return {"status": document.ingestion_status or "unknown"}
        finally:
            await engine.dispose()

    result = asyncio.run(run())
    logger.info("rag.task_ingested", document_id=document_id, **result)
    return result
