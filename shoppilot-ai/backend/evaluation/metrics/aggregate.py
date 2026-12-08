"""Aggregate metric helpers over evaluation results.

Pure functions over ``EvaluationResult``-shaped rows / run reports so the
dashboard and reports share one implementation (single metric vocabulary).
"""

from __future__ import annotations

from typing import Any


def aggregate_metric(rows: list[dict[str, Any]], metric: str) -> float | None:
    """Mean score of one metric across result rows (None when absent)."""
    scores = [r["score"] for r in rows if r.get("metric") == metric and r.get("score") is not None]
    if not scores:
        return None
    return sum(scores) / len(scores)


def pass_rate(rows: list[dict[str, Any]]) -> float | None:
    """Fraction of cases whose metrics all passed (execution errors fail)."""
    by_case: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_case.setdefault(str(row.get("case_id")), []).append(row)
    if not by_case:
        return None
    passed = 0
    for case_rows in by_case.values():
        if all(row.get("passed") is not False for row in case_rows):
            passed += 1
    return passed / len(by_case)


def metric_summary(rows: list[dict[str, Any]]) -> dict[str, float]:
    """All aggregate metrics for a result set, sorted by name (stable keys)."""
    metrics = {
        k: v
        for k, v in (
            (metric, aggregate_metric(rows, metric))
            for metric in {str(r.get("metric")) for r in rows}
        )
        if v is not None
    }
    rate = pass_rate(rows)
    if rate is not None:
        metrics["pass_rate"] = rate
    return dict(sorted(metrics.items()))
