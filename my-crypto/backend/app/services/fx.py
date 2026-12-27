from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from app.services.http import CoinGeckoClient

logger = logging.getLogger(__name__)

_FX_CACHE_KEY = "fx:usd:inr"
_FX_TTL_SECONDS = 300


def _rate_from_coingecko(cg: CoinGeckoClient) -> float | None:
    data: dict[str, Any] = cg._get_cached(
        "/simple/price",
        {"ids": "bitcoin", "vs_currencies": "usd,inr"},
        f"{_FX_CACHE_KEY}:cg",
        ttl=_FX_TTL_SECONDS,
    )
    bitcoin = data.get("bitcoin") or {}
    usd = bitcoin.get("usd")
    inr = bitcoin.get("inr")
    if not usd or not inr:
        return None
    return float(inr) / float(usd)


def _rate_from_erapi() -> float | None:
    response = httpx.get(
        "https://open.er-api.com/v6/latest/USD",
        timeout=httpx.Timeout(15.0, connect=10.0),
    )
    response.raise_for_status()
    inr = response.json().get("rates", {}).get("INR")
    if not inr:
        return None
    return float(inr)


def get_usd_inr_rate_safe() -> dict | None:
    try:
        return get_usd_inr_rate()
    except Exception as exc:  # noqa: BLE001
        logger.warning("usd/inr rate unavailable: %s", exc)
        return None


def get_usd_inr_rate() -> dict:
    rate: float | None = None
    source = ""
    try:
        rate = _rate_from_coingecko(CoinGeckoClient())
        source = "coingecko"
    except Exception as exc:  # noqa: BLE001
        logger.warning("coingecko fx lookup failed: %s", exc)
    if rate is None:
        try:
            rate = _rate_from_erapi()
            source = "open.er-api.com"
        except Exception as exc:  # noqa: BLE001
            logger.warning("er-api fx lookup failed: %s", exc)
    if rate is None:
        raise RuntimeError("unable to fetch USD/INR rate")
    return {
        "base": "USD",
        "quote": "INR",
        "rate": round(rate, 4),
        "source": source,
        "fetched_at": datetime.now(UTC).isoformat(),
    }
