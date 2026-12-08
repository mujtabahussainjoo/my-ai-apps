"""In-process Prometheus-compatible metrics registry.

Counters/gauges live per process (scrape-merge is Prometheus's job). Metric
cardinality stays bounded: route labels use route templates, not raw paths.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator, Mapping
from typing import Any


class Metric:
    """A labeled counter (Prometheus text exposition)."""

    def __init__(self, name: str, documentation: str, label_names: tuple[str, ...]) -> None:
        self.name = name
        self.documentation = documentation
        self.label_names = label_names
        self._values: dict[tuple[str, ...], float] = {}
        self._lock = threading.Lock()

    def inc(self, labels: tuple[str, ...] | None = None, value: float = 1.0) -> None:
        """Increment the counter for the given label values."""
        key = labels or ()
        if len(key) != len(self.label_names):
            raise ValueError(
                f"{self.name}: expected {len(self.label_names)} labels, got {len(key)}"
            )
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + value

    def value(self, labels: tuple[str, ...] | None = None) -> float:
        """Current value for the label set (0.0 when untouched)."""
        key = labels or ()
        with self._lock:
            return self._values.get(key, 0.0)

    def snapshot(self) -> dict[tuple[str, ...], float]:
        """Copy of all label sets → values."""
        with self._lock:
            return dict(self._values)


class MetricsRegistry:
    """Process-wide metric collection with stable exposition order."""

    def __init__(self) -> None:
        self._metrics: dict[str, Metric] = {}
        self._lock = threading.Lock()

    def counter(self, name: str, documentation: str, label_names: tuple[str, ...] = ()) -> Metric:
        """Register (or return) a counter by name."""
        with self._lock:
            metric = self._metrics.get(name)
            if metric is None:
                metric = Metric(name, documentation, label_names)
                self._metrics[name] = metric
            return metric

    def __iter__(self) -> Iterator[Metric]:
        return iter(list(self._metrics.values()))

    def render(self) -> str:
        """Render the Prometheus text exposition format."""
        lines: list[str] = []
        for metric in self:
            lines.append(f"# HELP {metric.name} {metric.documentation}")
            lines.append(f"# TYPE {metric.name} counter")
            if metric.label_names:
                for labels, value in metric.snapshot().items():
                    label_text = ",".join(
                        f'{name}="{value_label}"'
                        for name, value_label in zip(metric.label_names, labels, strict=True)
                    )
                    lines.append(f"{metric.name}{{{label_text}}} {value}")
            else:
                lines.append(f"{metric.name} {metric.value()}")
        return "\n".join(lines) + "\n"


REGISTRY = MetricsRegistry()

HTTP_REQUESTS = REGISTRY.counter(
    "http_requests_total", "HTTP requests processed.", ("method", "route", "status")
)
HTTP_LATENCY_MS = REGISTRY.counter(
    "http_request_latency_ms_total",
    "Cumulative request latency in milliseconds.",
    ("route",),
)
CHAT_TURNS = REGISTRY.counter("chat_turns_total", "Completed chat turns.", ("intent", "agent"))
GUARDRAIL_BLOCKS = REGISTRY.counter(
    "guardrail_blocks_total", "Guardrail blocks (input or output).", ("stage",)
)
TOOL_EXECUTIONS = REGISTRY.counter("tool_executions_total", "Tool executions.", ("tool", "status"))
TOKENS = REGISTRY.counter("llm_tokens_total", "LLM tokens consumed.", ("direction",))
EVALUATION_RUNS = REGISTRY.counter(
    "evaluation_runs_total", "Evaluation runs executed.", ("category", "status")
)
WORKER_TASKS = REGISTRY.counter(
    "worker_tasks_total", "Background task outcomes.", ("task", "status")
)


def normalize_route(scope: Mapping[str, Any]) -> str:
    """Route template for labels (raw paths would explode cardinality)."""
    route = scope.get("route")
    template = getattr(route, "path", None)
    if template:
        return str(template)
    # Fallback: collapse ids so /widget/chat/x stays bounded.
    import re

    return re.sub(r"/[0-9a-f-]{16,}", "/:id", str(scope.get("path", "unknown")))
