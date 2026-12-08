"""Performance smoke test — async load against a running backend.

Measures latency percentiles and error rate for a set of endpoints.
Usage:
    uv run python -m scripts.load_test --base-url http://localhost:8000 \\
        --concurrency 10 --requests 100 --endpoint /api/health

Exit code is non-zero when the error budget is exceeded (default 1%).
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
from typing import Any

import httpx

DEFAULT_ENDPOINTS = ("/api/health", "/api/v1/auth/login", "/api/v1/chat")


async def hit(client: httpx.AsyncClient, method: str, url: str) -> tuple[int, float]:
    """One request; returns (status, latency_ms)."""
    start = time.perf_counter()
    try:
        response = await client.request(method, url, timeout=10.0)
        status = response.status_code
    except httpx.HTTPError:
        status = 0
    return status, (time.perf_counter() - start) * 1000


async def run(
    base_url: str,
    endpoint: str,
    total: int,
    concurrency: int,
    method: str = "GET",
) -> dict[str, Any]:
    """Execute the load pattern and summarize."""
    url = f"{base_url.rstrip('/')}{endpoint}"
    semaphore = asyncio.Semaphore(concurrency)
    results: list[tuple[int, float]] = []

    async def worker(request_index: int) -> None:
        async with semaphore, httpx.AsyncClient() as client:
            results.append(await hit(client, method, url))

    started = time.perf_counter()
    await asyncio.gather(*(worker(i) for i in range(total)))
    wall = time.perf_counter() - started

    latencies = [ms for _, ms in results]
    errors = sum(1 for status, _ in results if status >= 500 or status == 0)
    latencies.sort()

    def percentile(p: float) -> float:
        if not latencies:
            return 0.0
        index = min(int(p / 100 * len(latencies)), len(latencies) - 1)
        return latencies[index]

    return {
        "endpoint": endpoint,
        "requests": total,
        "concurrency": concurrency,
        "wall_seconds": round(wall, 2),
        "rps": round(total / wall, 1) if wall > 0 else 0.0,
        "status_counts": dict(
            sorted(
                {
                    str(s): sum(1 for st, _ in results if st == s)
                    for s in {st for st, _ in results}
                }.items()
            )
        ),
        "errors": errors,
        "error_rate": round(errors / total, 4) if total else 0.0,
        "latency_avg_ms": round(statistics.mean(latencies), 1) if latencies else 0.0,
        "p50_ms": round(percentile(50), 1),
        "p95_ms": round(percentile(95), 1),
        "p99_ms": round(percentile(99), 1),
    }


def main() -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Performance smoke test")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--endpoint", default="/api/health")
    parser.add_argument("--method", default="GET")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--max-error-rate", type=float, default=0.01)
    args = parser.parse_args()

    summary: dict[str, Any] = asyncio.run(
        run(args.base_url, args.endpoint, args.requests, args.concurrency, args.method)
    )
    print(
        f"{summary['endpoint']}: {summary['rps']} req/s · "
        f"avg {summary['latency_avg_ms']} ms · "
        f"p50 {summary['p50_ms']} / p95 {summary['p95_ms']} / p99 {summary['p99_ms']} ms · "
        f"errors {summary['errors']}/{summary['requests']} "
        f"({summary['error_rate']:.2%}) · {summary['status_counts']}"
    )
    if summary["error_rate"] > args.max_error_rate:
        print(f"FAILED: error rate exceeds budget {args.max_error_rate:.2%}")
        return 1
    print("PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
