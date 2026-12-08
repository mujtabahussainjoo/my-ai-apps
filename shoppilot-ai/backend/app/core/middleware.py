"""Pure ASGI middleware: correlation IDs, request logging, rate limiting.

Pure ASGI (not BaseHTTPMiddleware) so Starlette keeps ``yield``-dependencies
open until streaming responses finish — required for the SSE widget endpoint.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable

import structlog
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings

logger = structlog.get_logger(__name__)

CORRELATION_HEADER = "X-Correlation-ID"

type ASGI3 = Callable[[Scope, Receive, Send], Awaitable[None]]


def _headers(scope: Scope) -> dict[str, str]:
    """Lowercased request headers."""
    return {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}


class CorrelationIdMiddleware:
    """Assign/propagate a correlation ID for tracing across services."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        correlation_id = _headers(scope).get("x-correlation-id", uuid.uuid4().hex)
        structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
        scope.setdefault("state", {})["correlation_id"] = correlation_id

        async def send_with_correlation(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                headers.append((CORRELATION_HEADER.lower().encode(), correlation_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_with_correlation)
        finally:
            structlog.contextvars.unbind_contextvars("correlation_id")


class RequestLoggingMiddleware:
    """Log every request with method, path, status and latency."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        status_holder: dict[str, int] = {"status": 0}

        async def capture_status(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, capture_status)
        finally:
            duration_ms = (time.perf_counter() - start) * 1000
            path = scope.get("path", "")
            from app.core.metrics import HTTP_LATENCY_MS, HTTP_REQUESTS, normalize_route

            route = normalize_route(scope)
            HTTP_REQUESTS.inc((str(scope.get("method", "")), route, str(status_holder["status"])))
            HTTP_LATENCY_MS.inc((route,), duration_ms)
            if not path.startswith("/api/health"):
                logger.info(
                    "http.request",
                    method=scope.get("method"),
                    path=path,
                    status=status_holder["status"],
                    latency_ms=round(duration_ms, 2),
                )


class RateLimiter:
    """Sliding-window in-memory rate limiter keyed by client identity.

    Default for single-process deployments and tests; select the Redis-backed
    limiter for multi-replica production via ``rate_limit_backend="redis"``.
    """

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def allow(self, key: str, now: float) -> bool:
        """Return True if *key* may perform a request at time *now*."""
        async with self._lock:
            window_start = now - self.window_seconds
            hits = self._hits[key]
            while hits and hits[0] < window_start:
                hits.pop(0)
            if len(hits) >= self.max_requests:
                return False
            hits.append(now)
            return True


class RedisRateLimiter:
    """Fixed-window Redis rate limiter — shared across all replicas.

    Uses atomic INCR + EXPIRE. Falls back to in-memory sliding-window
    accounting when Redis is unreachable (availability over strictness).
    """

    def __init__(self, redis_url: str, max_requests: int, window_seconds: int) -> None:
        import redis.asyncio as aioredis

        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._redis = aioredis.from_url(redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
        self._fallback = RateLimiter(max_requests, window_seconds)

    async def allow(self, key: str, now: float) -> bool:
        """Return True if *key* may perform a request at time *now*."""
        import time as _time

        window = int(_time.time()) // self.window_seconds
        redis_key = f"ratelimit:{key}:{window}"
        try:
            count = await self._redis.incr(redis_key)
            if count == 1:
                await self._redis.expire(redis_key, self.window_seconds)
            return int(count) <= self.max_requests
        except Exception:  # noqa: BLE001 — degrade to in-memory, never fail open
            return await self._fallback.allow(key, now)


class RateLimitMiddleware:
    """Reject requests exceeding the per-client rate limit."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.limiter: RateLimiter | RedisRateLimiter
        if settings.rate_limit_backend == "redis":
            self.limiter = RedisRateLimiter(
                redis_url=settings.redis_url,
                max_requests=settings.rate_limit_requests,
                window_seconds=settings.rate_limit_window_seconds,
            )
        else:
            self.limiter = RateLimiter(
                max_requests=settings.rate_limit_requests,
                window_seconds=settings.rate_limit_window_seconds,
            )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        headers = _headers(scope)
        forwarded = headers.get("x-forwarded-for")
        identity = (
            forwarded.split(",")[0].strip()
            if forwarded
            else f"{client[0]}:{client[1]}"
            if client
            else "anonymous"
        )
        allowed = await self.limiter.allow(identity, time.monotonic())
        if not allowed:
            response = JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limit_exceeded",
                        "message": "Too many requests. Please retry later.",
                    }
                },
                headers={"Retry-After": str(self.limiter.window_seconds)},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
