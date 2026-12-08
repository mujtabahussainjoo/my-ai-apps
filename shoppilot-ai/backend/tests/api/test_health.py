"""Unit tests for the health endpoints and core middleware."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core import middleware as mw
from app.core.config import Settings
from app.main import create_app


@pytest.fixture()
async def client() -> AsyncIterator[AsyncClient]:
    """ASGI test client against a fresh app instance."""
    settings = Settings(
        app_env="development",
        log_json_format=True,
        rate_limit_requests=5,
        rate_limit_window_seconds=60,
    )
    app = create_app(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_liveness(client: AsyncClient) -> None:
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert "version" in body


async def test_readiness_reports_dependencies(client: AsyncClient) -> None:
    resp = await client.get("/api/health/ready")
    # 503 is expected without live DB/Redis; must be structured either way.
    assert resp.status_code in (200, 503)
    body = resp.json()
    assert body["status"] in ("healthy", "unhealthy")
    assert set(body["checks"]) == {"database", "redis"}


async def test_correlation_id_is_returned(client: AsyncClient) -> None:
    resp = await client.get("/api/health", headers={"X-Correlation-ID": "trace-123"})
    assert resp.headers.get("x-correlation-id") == "trace-123"


async def test_correlation_id_generated(client: AsyncClient) -> None:
    resp = await client.get("/api/health")
    assert len(resp.headers.get("x-correlation-id", "")) == 32


async def test_openapi_available_in_dev(client: AsyncClient) -> None:
    resp = await client.get("/api/openapi.json")
    assert resp.status_code == 200


async def test_error_envelope_shape() -> None:
    from app.core.exceptions import error_response

    resp = error_response(503, "configuration_error", "not configured")
    assert resp.status_code == 503
    assert "configuration_error" in resp.body.decode()


async def test_rate_limiter_blocks_after_threshold() -> None:
    limiter = mw.RateLimiter(max_requests=3, window_seconds=60)
    base = 1000.0
    first_three = [await limiter.allow("ip", base + i) for i in range(3)]
    assert first_three == [True, True, True]
    assert not await limiter.allow("ip", base + 4)
    assert await limiter.allow("other-ip", base + 4)
