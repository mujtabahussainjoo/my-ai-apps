"""Evaluation runner — executes cases, evaluates artifacts, aggregates metrics.

Pure orchestration: the runner never touches the database. It accepts an
``executor`` callable (case → artifact); binding it to the live application is
the service's responsibility.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

import structlog

from evaluation.core import DATASET_CATEGORIES, CaseResult, RunReport
from evaluation.datasets.loader import EvalDatasetFile
from evaluation.evaluators.registry import get_evaluator

logger = structlog.get_logger(__name__)

Executor = Callable[[Any], Awaitable[dict[str, Any]]]


async def run_dataset(
    dataset: EvalDatasetFile,
    executor: Executor,
) -> RunReport:
    """Execute every case and evaluate the artifacts.

    A case failure is captured per-case (never aborts the run) so one broken
    integration cannot hide the rest of the report.
    """
    evaluator = get_evaluator(dataset.category)
    report = RunReport(
        dataset_name=dataset.name,
        category=dataset.category,
        started_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    )
    for case in dataset.cases:
        try:
            artifact = await executor(case)
            result = evaluator(case, artifact)
        except Exception as exc:  # noqa: BLE001 — per-case isolation by design
            logger.warning("evaluation.case_failed", case_id=case.id, error=str(exc))
            result = CaseResult(case_id=case.id, category=case.category, error=str(exc))
        report.results.append(result)
    report.aggregate()
    report.completed_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return report


def validate_category(category: str) -> str:
    """Guard against unknown dataset categories at ingestion time."""
    if category not in DATASET_CATEGORIES:
        raise ValueError(f"Unknown dataset category '{category}'.")
    return category
