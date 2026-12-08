"""Correlation-based trace helpers (OTel-ready).

Every request already carries an ``X-Correlation-ID`` (pure-ASGI middleware)
and structured JSON logs are keyed by it. These helpers give code a single
place to add span-like breadcrumbs now, and OpenTelemetry can replace the
exporter later without touching call sites (settings:
``otel_exporter_otlp_endpoint`` — wired in settings, exporter pending).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[dict[str, Any]]:
    """Structured span: start/end log events + duration, correlated by request ID."""
    span_ctx: dict[str, Any] = {"name": name, **attributes}
    started = perf_counter()
    logger.info("trace.span.start", **span_ctx)
    try:
        yield span_ctx
    except Exception as exc:
        span_ctx["error"] = repr(exc)
        logger.error("trace.span.error", **span_ctx)
        raise
    finally:
        duration_ms = round((perf_counter() - started) * 1000, 2)
        logger.info("trace.span.end", duration_ms=duration_ms, **span_ctx)


def breadcrumb(message: str, **attributes: Any) -> None:
    """Point-in-time trace event (cheaper than a span)."""
    logger.info("trace.breadcrumb", message=message, **attributes)
