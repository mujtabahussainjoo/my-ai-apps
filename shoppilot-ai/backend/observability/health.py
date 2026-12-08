"""Health snapshot helper — readiness of the runtime dependencies."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def dependency_snapshot(db: AsyncSession) -> dict[str, Any]:
    """DB + (optionally) Redis health flags for the observability page."""
    snapshot: dict[str, Any] = {"database": "ok", "redis": "unknown"}
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 — health reporting must not raise
        snapshot["database"] = f"error: {exc}"
    return snapshot
