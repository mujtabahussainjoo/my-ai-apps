"""Regression gate CLI — fails when persisted evaluation runs miss thresholds.

Usage:
    uv run python -m scripts.eval_gate            # check the latest run per dataset
    uv run python -m scripts.eval_gate --all      # check every completed run

Exit codes: 0 = gate passed, 1 = regression detected / no runs available.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from typing import Any

import structlog
from sqlalchemy import select

from database.models import EvaluationDataset, EvaluationRun
from database.session import get_session_factory

logger = structlog.get_logger(__name__)


async def collect_runs(check_all: bool) -> list[dict[str, Any]]:
    """Latest completed run per dataset (or every completed run with --all)."""
    factory = get_session_factory()
    async with factory() as session:
        query = select(EvaluationRun).where(EvaluationRun.status == "completed")
        rows = (await session.execute(query.order_by(EvaluationRun.created_at))).scalars().all()
        if not check_all:
            latest: dict[uuid.UUID, EvaluationRun] = {}
            for row in rows:
                latest[row.dataset_id] = row
            rows = list(latest.values())
        dataset_names = {
            row.id: row.name
            for row in (await session.execute(select(EvaluationDataset))).scalars().all()
        }
        return [
            {
                "run_id": str(run.id),
                "dataset": dataset_names.get(run.dataset_id, str(run.dataset_id)),
                "gate": (run.configuration or {}).get("gate") or {},
                "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            }
            for run in rows
        ]


def main() -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Evaluation regression gate")
    parser.add_argument("--all", action="store_true", help="check every completed run")
    args = parser.parse_args()

    runs = asyncio.run(collect_runs(check_all=args.all))
    if not runs:
        print("No completed evaluation runs found. Sync datasets and run them first.")
        print("  POST /api/v1/evaluations/datasets/sync")
        print("  POST /api/v1/evaluations/runs")
        return 1

    failures = 0
    for run in runs:
        gate = run["gate"]
        passed = bool(gate.get("passed"))
        failures += 0 if passed else 1
        print(f"[{'PASS' if passed else 'FAIL'}] {run['dataset']} (run {run['run_id']})")
        for verdict in gate.get("verdicts") or []:
            marker = "ok" if verdict.get("passed") else "FAIL"
            score = verdict.get("score")
            score_text = "—" if score is None else f"{score:.3f}"
            print(
                f"    {marker:>4}  {verdict['metric']}: {score_text} "
                f"vs {verdict['threshold']:.2f}"
                + (f" ({verdict['reason']})" if verdict.get("reason") else "")
            )
    if failures:
        print(f"\nRegression gate FAILED ({failures} run(s) below thresholds).")
        return 1
    print("\nRegression gate PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
