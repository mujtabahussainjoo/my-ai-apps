"""Metric snapshot helpers — structured views over the Prometheus registry.

Used by the admin Observability page and the /api/metrics scrape endpoint.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from app.core.metrics import REGISTRY, Metric, MetricsRegistry


def metric_families(registry: MetricsRegistry = REGISTRY) -> Iterator[Metric]:
    """Iterate registered metric families in stable name order."""
    return iter(sorted(registry, key=lambda m: m.name))


def snapshot(registry: MetricsRegistry = REGISTRY) -> list[dict[str, Any]]:
    """JSON-friendly metric snapshot for the admin UI.

    Returns one entry per metric family with its label series:
    ``{name, help, labels, series: [{labels: {...}, value}]}``
    """
    families: list[dict[str, Any]] = []
    for metric in metric_families(registry):
        series = [
            {
                "labels": dict(zip(metric.label_names, labels, strict=True)),
                "value": value,
            }
            for labels, value in sorted(metric.snapshot().items())
        ]
        families.append(
            {
                "name": metric.name,
                "help": metric.documentation,
                "labels": list(metric.label_names),
                "series": series,
            }
        )
    return families
