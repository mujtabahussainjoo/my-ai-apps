"""Seed evaluation fixtures: demo KB corpus + built-in evaluation datasets.

Run inside Docker:  docker compose exec backend python -m scripts.seed_eval_data

Idempotent — safe to run repeatedly. Creates (for the demo tenant):
- the "demo-policies" knowledge collection with the fixture policy corpus
  (shipping/returns/warranty markdown, ingested through the real pipeline),
- the built-in evaluation datasets.
Both are prerequisites for meaningful rag/llm category evaluation runs.
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.ai.rag.pipelines import IngestionService
from app.core.config import get_settings
from database.models import Document, KnowledgeCollection, Tenant
from evaluation.datasets.loader import load_builtin_datasets

CORPUS_DIR = Path(__file__).resolve().parent.parent / "evaluation" / "fixtures" / "corpus"
COLLECTION_NAME = "demo-policies"


async def _demo_tenant(session: AsyncSession) -> uuid.UUID:
    """The demo tenant (created by seed_dev_data)."""
    tenant = (
        await session.execute(select(Tenant).where(Tenant.slug == "demo-tenant"))
    ).scalar_one_or_none()
    if tenant is None:
        raise SystemExit("Demo tenant missing — run scripts.seed_dev_data first.")
    return tenant.id


async def seed_collection(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Idempotently create the fixture collection and ingest the corpus."""
    collection = (
        await session.execute(
            select(KnowledgeCollection).where(
                KnowledgeCollection.tenant_id == tenant_id,
                KnowledgeCollection.name == COLLECTION_NAME,
            )
        )
    ).scalar_one_or_none()
    if collection is None:
        collection = KnowledgeCollection(tenant_id=tenant_id, name=COLLECTION_NAME)
        session.add(collection)
        await session.flush()
        print(f"[eval-seed] created collection {COLLECTION_NAME}")

    existing_titles: set[str] = set()
    if collection.id is not None:
        rows = await session.execute(
            select(Document.title).where(Document.collection_id == collection.id)
        )
        existing_titles = {row[0] for row in rows.all()}

    files: Sequence[Path] = sorted(CORPUS_DIR.glob("*.md"))
    if not files:
        raise SystemExit(f"No fixture corpus files found in {CORPUS_DIR}.")
    service = IngestionService(session)
    for path in files:
        if path.name in existing_titles:
            print(f"[eval-seed] {path.name} already ingested")
            continue
        payload = path.read_text(encoding="utf-8")
        document = Document(
            collection_id=collection.id,
            title=path.name,
            mime_type="text/markdown",
            size_bytes=len(payload),
            ingestion_status="pending",
            metadata_json={"raw_content": payload},
        )
        session.add(document)
        await session.flush()
        document = await service.ingest_document(document.id)
        status = document.ingestion_status or "unknown"
        print(f"[eval-seed] ingested {path.name} -> {status}")
        if status != "completed":
            raise SystemExit(f"Ingestion failed for {path.name}: {document.ingestion_error}")


async def seed_datasets(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Idempotently upsert the built-in evaluation datasets."""
    from database.models import EvaluationDataset

    for dataset in load_builtin_datasets():
        row = (
            await session.execute(
                select(EvaluationDataset).where(
                    EvaluationDataset.tenant_id == tenant_id,
                    EvaluationDataset.name == dataset.name,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            row = EvaluationDataset(
                tenant_id=tenant_id,
                name=dataset.name,
                category=dataset.category,
                version=dataset.version,
                cases=dataset.to_rows(),
            )
            session.add(row)
            print(f"[eval-seed] dataset {dataset.name}")
        else:
            row.category = dataset.category
            row.version = dataset.version
            row.cases = dataset.to_rows()
            print(f"[eval-seed] dataset {dataset.name} updated")


async def main() -> None:
    """Entry point."""
    settings = get_settings()
    if settings.is_production and not os.environ.get("ALLOW_SEED_IN_PROD"):
        print("Refusing to seed in production. Set ALLOW_SEED_IN_PROD=1 to override.")
        return
    engine = create_async_engine(settings.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session, session.begin():
            tenant_id = await _demo_tenant(session)
            await seed_collection(session, tenant_id)
            await seed_datasets(session, tenant_id)
        print("[eval-seed] done")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
