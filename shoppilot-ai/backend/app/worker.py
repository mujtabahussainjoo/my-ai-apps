"""Celery application for background jobs (real wiring, configured from env).

Runs against Redis as broker/result backend. Jobs (document ingestion,
evaluations, notifications) are registered here in later phases; Phase 1
ships the operational wiring with a heartbeat task.
"""

from __future__ import annotations

from typing import Any

from celery import Celery
from kombu.entity import Queue as KombuQueue

from app.core.config import get_settings


def create_celery_app() -> Celery:
    """Build the Celery app from application settings."""
    settings = get_settings()
    app: Celery = Celery(
        "shoppilot",
        broker=settings.redis_url,
        backend=settings.redis_url,
        include=["app.worker", "app.ai.rag.pipelines.tasks", "app.services.evaluation_tasks"],
    )
    app.conf.update(
        task_queues=(
            KombuQueue("default"),
            KombuQueue("rag"),
            KombuQueue("evaluations"),
        ),
        default_queue="default",
        task_default_queue="default",
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        broker_connection_retry_on_startup=True,
        # Graceful shutdown: finish in-flight tasks, then exit
        worker_prefetch_multiplier=1,
        task_acks_late=True,
    )

    from celery.signals import task_postrun

    from app.core.metrics import WORKER_TASKS

    @task_postrun.connect  # type: ignore[misc]
    def _track_task_outcome(**kwargs: Any) -> None:
        """Increment worker task outcome counters (observability §16)."""
        state = str(kwargs.get("state") or "unknown").lower()
        task = kwargs.get("task")
        name = getattr(task, "name", "unknown")
        WORKER_TASKS.inc((name, state))

    return app


celery_app = create_celery_app()


def heartbeat_impl(task: Any) -> dict[str, str]:
    """Trivial task used by health checks to verify the worker round-trip."""
    return {"status": "ok", "worker": str(task.request.hostname)}


heartbeat = celery_app.task(name="worker.heartbeat", bind=True, max_retries=0)(heartbeat_impl)
