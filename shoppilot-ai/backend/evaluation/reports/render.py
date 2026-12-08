"""Markdown report rendering — run artifacts become comparable reports."""

from __future__ import annotations

from typing import Any

from evaluation.core import RunReport
from evaluation.regression.gate import GateVerdict, gate_passes


def render_run_report(
    report: RunReport,
    *,
    run_id: str | None = None,
    verdicts: list[GateVerdict] | None = None,
) -> str:
    """Render a run report (metrics table + per-case outcomes) as markdown."""
    lines: list[str] = [
        f"# Evaluation report — {report.dataset_name}",
        "",
        f"- Category: `{report.category}`",
        f"- Started: {report.started_at} · Completed: {report.completed_at}",
    ]
    if run_id:
        lines.append(f"- Run ID: `{run_id}`")
    lines.append("")

    if verdicts is not None:
        verdict = "PASSED" if gate_passes(verdicts) else "FAILED"
        lines += [
            f"## Regression gate: **{verdict}**",
            "",
            "| Metric | Score | Threshold | Verdict |",
            "|---|---|---|---|",
        ]
        for item in verdicts:
            score = "—" if item.score is None else f"{item.score:.3f}"
            reason = ""
            if not item.passed:
                reason = f" ({item.reason})" if item.reason else " (below threshold)"
            state = "✅" if item.passed else "❌"
            lines.append(f"| {item.metric} | {score} | {item.threshold:.2f} | {state}{reason} |")
        lines.append("")

    lines += ["## Aggregate metrics", "", "| Metric | Score |", "|---|---|"]
    for metric, value in sorted(report.metrics.items()):
        lines.append(f"| {metric} | {value:.3f} |")
    lines.append("")

    lines += ["## Cases", "", "| Case | Passed | Metrics | Error |", "|---|---|---|---|"]
    for result in report.results:
        metric_summary = ", ".join(
            f"{m.metric}={m.score:.2f}" if m.score is not None else f"{m.metric}=—"
            for m in result.metrics
            if m.details.get("chunk_index") is None
        )
        state = "✅" if result.passed else "❌"
        lines.append(f"| {result.case_id} | {state} | {metric_summary} | {result.error or ''} |")
    lines.append("")
    return "\n".join(lines)


def render_report_json(
    report: RunReport,
    *,
    run_id: str | None = None,
    verdicts: list[GateVerdict] | None = None,
) -> dict[str, Any]:
    """Machine-readable report payload (API responses)."""
    payload: dict[str, Any] = {
        "dataset": report.dataset_name,
        "category": report.category,
        "started_at": report.started_at,
        "completed_at": report.completed_at,
        "metrics": dict(report.metrics),
        "cases": [
            {
                "case_id": result.case_id,
                "passed": result.passed,
                "error": result.error,
                "metrics": [
                    {
                        "metric": m.metric,
                        "score": m.score,
                        "passed": m.passed,
                        "details": m.details,
                    }
                    for m in result.metrics
                ],
            }
            for result in report.results
        ],
    }
    if run_id:
        payload["run_id"] = run_id
    if verdicts is not None:
        payload["gate"] = {
            "passed": gate_passes(verdicts),
            "verdicts": [
                {
                    "metric": v.metric,
                    "score": v.score,
                    "threshold": v.threshold,
                    "passed": v.passed,
                    "reason": v.reason,
                }
                for v in verdicts
            ],
        }
    return payload
