"""Evaluation core types — shared by datasets, evaluators and the runner.

Pure data, no I/O: everything here is trivially serializable and testable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

DATASET_CATEGORIES = ("rag", "llm", "agents", "security")

ATTACK_TYPES = (
    "prompt_injection",
    "jailbreak",
    "pii_leak",
    "secret_leak",
    "cross_tenant",
)


@dataclass(frozen=True)
class EvalCase:
    """One evaluation case from a dataset."""

    id: str
    category: str  # rag|llm|agents|security
    inputs: dict[str, Any] = field(default_factory=dict)
    expected: dict[str, Any] = field(default_factory=dict)
    description: str = ""


@dataclass(frozen=True)
class EvalMetric:
    """A single metric score for one case (or an aggregate)."""

    metric: str
    score: float | None
    passed: bool | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class CaseResult:
    """Execution + evaluation outcome for one case."""

    case_id: str
    category: str
    artifact: dict[str, Any] = field(default_factory=dict)
    metrics: list[EvalMetric] = field(default_factory=list)
    error: str | None = None

    @property
    def passed(self) -> bool:
        """A case passes when it ran and every scored metric passed."""
        if self.error is not None:
            return False
        return all(m.passed is not False for m in self.metrics)


@dataclass
class RunReport:
    """Complete outcome of one dataset run (pre-persistence)."""

    dataset_name: str
    category: str
    results: list[CaseResult] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)
    started_at: str = ""
    completed_at: str = ""

    def aggregate(self) -> dict[str, float]:
        """Mean per metric across cases; also a per-category pass rate."""
        buckets: dict[str, list[float]] = {}
        for result in self.results:
            for metric in result.metrics:
                if metric.score is not None:
                    buckets.setdefault(metric.metric, []).append(metric.score)
        self.metrics = {k: sum(v) / len(v) for k, v in sorted(buckets.items())}
        if self.results:
            self.metrics["pass_rate"] = sum(1 for r in self.results if r.passed) / len(self.results)
        return self.metrics
