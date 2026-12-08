"""Regression gate — compare run metrics against declared thresholds.

Thresholds are scoped per dataset category (a run only produces the metrics
its category evaluates; unrelated thresholds must not fail the gate).
Metric keys are stable across runs so reports stay comparable.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# Repo-root config (works regardless of the process working directory).
_REPO_ROOT = Path(__file__).resolve().parents[3]
THRESHOLDS_FILE = _REPO_ROOT / "config" / "evaluation" / "thresholds.yaml"


@dataclass(frozen=True)
class GateVerdict:
    """Outcome of one threshold check."""

    metric: str
    score: float | None
    threshold: float
    passed: bool
    reason: str = ""


def load_thresholds(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Load per-category gate configuration (minimums + maximums)."""
    source = path or THRESHOLDS_FILE
    if not source.exists():
        return {}
    raw = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
    categories = raw.get("categories")
    if not isinstance(categories, dict):
        return {}
    return {
        str(category): {
            "thresholds": _numeric(config.get("thresholds")),
            "maximums": _numeric(config.get("maximums")),
        }
        for category, config in categories.items()
        if isinstance(config, dict)
    }


def _numeric(section: Any) -> dict[str, float]:
    """Extract a numeric metric → value mapping."""
    mapping = section if isinstance(section, dict) else {}
    return {str(k): float(v) for k, v in mapping.items() if isinstance(v, int | float)}


def check_thresholds(
    metrics: dict[str, float],
    category: str,
    config: dict[str, dict[str, Any]] | None = None,
) -> list[GateVerdict]:
    """Check run metrics against the category thresholds (missing = explicit fail)."""
    limits = config if config is not None else load_thresholds()
    scope = limits.get(category) or limits.get("default") or {}
    verdicts: list[GateVerdict] = []
    for metric, minimum in sorted((scope.get("thresholds") or {}).items()):
        verdicts.append(_verdict(metric, metrics.get(metric), minimum, lower_is_better=False))
    for metric, maximum in sorted((scope.get("maximums") or {}).items()):
        verdicts.append(_verdict(metric, metrics.get(metric), maximum, lower_is_better=True))
    return verdicts


def _verdict(
    metric: str, score: float | None, limit: float, *, lower_is_better: bool
) -> GateVerdict:
    """Build one verdict (missing metrics fail explicitly, never silently)."""
    if score is None:
        return GateVerdict(
            metric=metric,
            score=None,
            threshold=limit,
            passed=False,
            reason="metric missing from run",
        )
    ok = score <= limit if lower_is_better else score >= limit
    direction = ">" if lower_is_better else "<"
    note = " (lower is better)" if lower_is_better else ""
    return GateVerdict(
        metric=metric,
        score=score,
        threshold=limit,
        passed=ok,
        reason="" if ok else f"{score:.3f} {direction} {limit:.3f}{note}",
    )


def gate_passes(verdicts: list[GateVerdict]) -> bool:
    """The gate passes only when every verdict passes (no thresholds = pass)."""
    return all(verdict.passed for verdict in verdicts)
