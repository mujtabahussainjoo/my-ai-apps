"""Prometheus scrape endpoint (operational + AI performance metrics)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.core.metrics import REGISTRY

router = APIRouter(prefix="/metrics", tags=["Metrics"])


@router.get("", response_class=PlainTextResponse, include_in_schema=False)
async def metrics() -> PlainTextResponse:
    """Expose counters in the Prometheus text exposition format."""
    return PlainTextResponse(REGISTRY.render(), media_type="text/plain; version=0.0.4")
