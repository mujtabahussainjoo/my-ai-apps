"""Observability façade — canonical import surface for metrics/tracing.

The registry itself lives in ``app/core/metrics.py`` (single source of truth
for the counters); this package groups observability concerns (metrics,
tracing, health) and is the module new dashboards/alerts should reference.
"""

from __future__ import annotations

from app.core.metrics import (
    CHAT_TURNS,
    EVALUATION_RUNS,
    GUARDRAIL_BLOCKS,
    HTTP_LATENCY_MS,
    HTTP_REQUESTS,
    REGISTRY,
    TOKENS,
    TOOL_EXECUTIONS,
    WORKER_TASKS,
)

__all__ = [
    "CHAT_TURNS",
    "EVALUATION_RUNS",
    "GUARDRAIL_BLOCKS",
    "HTTP_LATENCY_MS",
    "HTTP_REQUESTS",
    "REGISTRY",
    "TOOL_EXECUTIONS",
    "TOKENS",
    "WORKER_TASKS",
]
