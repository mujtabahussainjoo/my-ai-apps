import json
from typing import Any

from app.core.deps import get_redis


def cache_get_json(key: str) -> Any | None:
    value = get_redis().get(key)
    if value is None:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return None


def cache_set_json(key: str, value: Any, ttl_seconds: int) -> None:
    get_redis().setex(key, ttl_seconds, json.dumps(value, default=str))


def cache_delete_pattern(pattern: str) -> None:
    client = get_redis()
    for key in client.scan_iter(match=pattern, count=100):
        client.delete(key)


def acquire_rate_limit_token(bucket_key: str, calls_per_minute: int) -> bool:
    client = get_redis()
    key = f"ratelimit:{bucket_key}:{int(__import__('time').time() // 60)}"
    current = client.incr(key)
    if current == 1:
        client.expire(key, 90)
    return current <= calls_per_minute
