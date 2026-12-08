"""Celery tasks for evaluation runs (``evaluations`` queue)."""

from __future__ import annotations

import uuid
from typing import Any

import structlog

from app.worker import celery_app
from database.session import get_session_factory

logger = structlog.get_logger(__name__)


@celery_app.task(name="evaluation.run_dataset", bind=True, max_retries=0)  # type: ignore[misc]
def run_dataset_task(self: Any, dataset_id: str, tenant_id: str) -> dict[str, Any]:
    """Execute an evaluation run in the worker and persist the report."""
    import asyncio

    from app.services.evaluation_service import EvaluationService

    async def _run() -> dict[str, Any]:
        factory = get_session_factory()
        async with factory() as session:
            try:
                report = await EvaluationService(session).create_run(
                    tenant_id=uuid.UUID(tenant_id),
                    dataset_id=uuid.UUID(dataset_id),
                )
                await session.commit()
                return report
            except Exception:
                await session.rollback()
                raise

    report = asyncio.run(_run())
    logger.info("evaluation.run_completed", dataset_id=dataset_id, run_id=report.get("run_id"))
    return report


__all__ = ["run_dataset_task"]
