"""Dependency health checks used by the readiness probe."""

from __future__ import annotations

from typing import Any

import structlog

from app.core.config import get_settings

logger = structlog.get_logger(__name__)

# Health checks must fail fast so readiness probes stay responsive.
_CHECK_TIMEOUT_SECONDS = 3.0


async def check_database() -> tuple[bool, str]:
    """Verify PostgreSQL connectivity by running a trivial SELECT."""
    settings = get_settings()
    try:
        if settings.database_url.startswith("postgresql+asyncpg"):
            import asyncio

            import asyncpg  # type: ignore[import-untyped]

            dsn = settings.database_url.replace("postgresql+asyncpg", "postgresql", 1)
            conn: Any = await asyncio.wait_for(asyncpg.connect(dsn), timeout=_CHECK_TIMEOUT_SECONDS)
            try:
                await conn.fetchval("SELECT 1")
            finally:
                await conn.close()
        else:
            import sqlite3

            conn = sqlite3.connect(settings.database_url)
            try:
                conn.execute("SELECT 1")
            finally:
                conn.close()
        return True, "healthy"
    except Exception as exc:  # noqa: BLE001 - any failure means unhealthy
        logger.warning("health.check_failed", dependency="database", error=str(exc))
        return False, f"database unreachable: {exc}"


async def check_redis() -> tuple[bool, str]:
    """Verify Redis connectivity with a PING."""
    try:
        import asyncio

        import redis.asyncio as aioredis

        client: Any = aioredis.from_url(get_settings().redis_url, socket_timeout=2.0)  # type: ignore[no-untyped-call]
        try:
            await asyncio.wait_for(client.ping(), timeout=_CHECK_TIMEOUT_SECONDS)
        finally:
            await client.aclose()
        return True, "healthy"
    except Exception as exc:  # noqa: BLE001
        logger.warning("health.check_failed", dependency="redis", error=str(exc))
        return False, f"redis unreachable: {exc}"
