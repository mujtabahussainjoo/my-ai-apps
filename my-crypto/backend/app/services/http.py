import logging
import time
from typing import Any

import httpx
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings
from app.core.deps import get_redis
from app.utils.cache import cache_get_json, cache_set_json

logger = logging.getLogger(__name__)


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (429, 500, 502, 503, 504)
    return False


def _log_retry(state: RetryCallState) -> None:
    logger.warning(
        "http retry %s after failure: %s", state.fn.__name__ if state.fn else "?", state.outcome
    )


retry_policy = retry(
    retry=retry_if_exception(_retryable),
    wait=wait_exponential(multiplier=1, min=2, max=30),
    stop=stop_after_attempt(4),
    before_sleep=_log_retry,
    reraise=True,
)


def wait_for_rate_limit(bucket: str, calls_per_minute: int) -> None:
    client = get_redis()
    window = int(time.time() // 60)
    key = f"ratelimit:{bucket}:{window}"
    while True:
        current = client.incr(key)
        if current == 1:
            client.expire(key, 90)
        if current <= calls_per_minute:
            return
        seconds_left = 60 - (time.time() % 60)
        logger.info("rate limit reached for %s, waiting %.0fs", bucket, seconds_left)
        time.sleep(min(seconds_left + 0.5, 62))


class BaseHTTPClient:
    def __init__(self, base_url: str, headers: dict | None = None, transport: httpx.BaseTransport | None = None):
        self._client = httpx.Client(
            base_url=base_url,
            headers=headers or {},
            timeout=httpx.Timeout(30.0, connect=10.0),
            transport=transport,
        )

    @retry_policy
    def _get_json(self, path: str, params: dict | None = None) -> Any:
        response = self._client.get(path, params=params)
        response.raise_for_status()
        return response.json()

    def _get_cached(self, path: str, params: dict | None, cache_key: str, ttl: int) -> Any:
        cached = cache_get_json(cache_key)
        if cached is not None:
            return cached
        data = self._get_json(path, params)
        cache_set_json(cache_key, data, ttl)
        return data

    def close(self) -> None:
        self._client.close()


class CoinGeckoClient(BaseHTTPClient):
    BUCKET = "coingecko"

    def __init__(self, transport: httpx.BaseTransport | None = None):
        headers = {}
        if settings.coingecko_api_key:
            headers["x-cg-demo-api-key"] = settings.coingecko_api_key
        super().__init__(settings.coingecko_base_url, headers, transport)

    def markets_page(self, page: int = 1, per_page: int = 250) -> list[dict]:
        wait_for_rate_limit(self.BUCKET, settings.rate_limit_calls_per_minute)
        params: dict = {
            "vs_currency": "usd",
            "order": "market_cap_desc",
            "per_page": per_page,
            "page": page,
            "sparkline": "false",
            "price_change_percentage": "1h,24h,7d",
        }
        return self._get_cached(
            "/coins/markets",
            params,
            f"cg:markets:{page}:{per_page}",
            ttl=settings.market_cache_ttl_seconds,
        )

    def coin_detail(self, coin_id: str) -> dict:
        wait_for_rate_limit(self.BUCKET, settings.rate_limit_calls_per_minute)
        return self._get_cached(
            f"/coins/{coin_id}",
            {
                "localization": "false",
                "tickers": "false",
                "market_data": "true",
                "community_data": "true",
                "developer_data": "true",
            },
            f"cg:coin:{coin_id}",
            ttl=settings.fundamental_refresh_hours * 3600,
        )

    def global_data(self) -> dict:
        wait_for_rate_limit(self.BUCKET, settings.rate_limit_calls_per_minute)
        return self._get_cached("/global", None, "cg:global", ttl=600)
