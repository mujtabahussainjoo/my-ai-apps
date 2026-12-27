from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import settings
from app.utils.cache import cache_get_json, cache_set_json

logger = logging.getLogger(__name__)

FNG_URL = "https://api.alternative.me/fng/"
POSITIVE_KEYWORDS = [
    "partnership", "launch", "listing", "adoption", "upgrade", "integration",
    "approval", "etf", "inflow", "accumulation", "milestone", "expansion",
    "record", "surge", "rally", "breakout", "bullish",
]
NEGATIVE_KEYWORDS = [
    "hack", "exploit", "breach", "lawsuit", "sued", "sec", "regulation crackdown",
    "ban", "fraud", "scam", "rug", "liquidation", "outflow", "delisting",
    "bankruptcy", "insolvency", "crash", "plunge", "bearish", "warning", "dump",
]
MANIPULATION_KEYWORDS = ["pump", "moonshot", "guaranteed", "insider", "leak", "whale alert", "100x", "soon"]


def fetch_fear_and_greed() -> dict | None:
    cached = cache_get_json("sentiment:fng")
    if cached is not None:
        return cached
    try:
        resp = httpx.get(FNG_URL, params={"limit": 1}, timeout=15)
        resp.raise_for_status()
        data = resp.json()["data"][0]
        result = {
            "value": int(data["value"]),
            "classification": data["value_classification"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source": "alternative.me",
        }
        cache_set_json("sentiment:fng", result, ttl_seconds=1800)
        return result
    except Exception:
        logger.exception("fear and greed fetch failed")
        return None


def fetch_trending() -> list[str]:
    cached = cache_get_json("sentiment:trending")
    if cached is not None:
        return cached
    try:
        resp = httpx.get(
            f"{settings.coingecko_base_url}/search/trending", timeout=15
        )
        resp.raise_for_status()
        coins = resp.json().get("coins", [])
        result = [c["item"]["symbol"] for c in coins][:15]
        cache_set_json("sentiment:trending", result, ttl_seconds=1800)
        return result
    except Exception:
        logger.exception("trending fetch failed")
        return []


def _parse_rss(xml_text: str, max_items: int = 40) -> list[dict]:
    items: list[dict] = []
    try:
        root = ET.fromstring(xml_text)
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            description = (item.findtext("description") or "").strip()
            items.append({"title": title, "link": link, "published": pub, "description": description[:500]})
            if len(items) >= max_items:
                break
    except ET.ParseError:
        logger.warning("failed to parse RSS feed")
    return items


def fetch_news(rss_urls: list[str] | None = None) -> list[dict]:
    configured = getattr(settings, "news_rss_urls", "") or ""
    urls = rss_urls or [u.strip() for u in configured.split(",") if u.strip()]
    if not urls:
        urls = [
            "https://www.coindesk.com/arc/outboundfeeds/rss/",
            "https://cointelegraph.com/rss",
        ]
    cached = cache_get_json("sentiment:news")
    if cached is not None:
        return cached
    articles: list[dict] = []
    with httpx.Client(timeout=15, follow_redirects=True) as client:
        for url in urls:
            try:
                resp = client.get(url)
                resp.raise_for_status()
                for item in _parse_rss(resp.text):
                    item["source"] = url.split("/")[2]
                    articles.append(item)
            except Exception:
                logger.exception("news fetch failed for %s", url)
    cache_set_json("sentiment:news", articles, ttl_seconds=900)
    return articles


def analyze_news_for_symbol(symbol: str, articles: list[dict]) -> dict:
    coin = symbol.upper().replace("/USDT", "").strip()
    pattern = re.compile(rf"\b{re.escape(coin)}\b", re.IGNORECASE)
    positive, negative, suspicious = 0, 0, 0
    matched: list[dict] = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=3)
    for article in articles:
        text = f"{article.get('title', '')} {article.get('description', '')}"
        if not pattern.search(text):
            continue
        lowered = text.lower()
        pos = sum(1 for kw in POSITIVE_KEYWORDS if kw in lowered)
        neg = sum(1 for kw in NEGATIVE_KEYWORDS if kw in lowered)
        sus = sum(1 for kw in MANIPULATION_KEYWORDS if kw in lowered)
        positive += pos
        negative += neg
        suspicious += sus
        matched.append(
            {
                "title": article.get("title"),
                "source": article.get("source"),
                "published": article.get("published"),
                "tone": "positive" if pos > neg else "negative" if neg > pos else "neutral",
                "manipulation_suspected": sus > 0,
            }
        )
    matched = matched[:10]
    return {
        "coin": coin,
        "total": len(matched),
        "positive_count": positive,
        "negative_count": negative,
        "manipulation_suspected": suspicious >= 2,
        "items": matched,
        "verified_vs_speculation": {
            "note": "headline keyword analysis; treat as leads, not verified facts",
            "manipulation_signals": suspicious,
        },
    }


def sentiment_evidence(coin_name: str, symbol: str) -> dict[str, Any]:
    fng = fetch_fear_and_greed()
    trending = fetch_trending()
    articles = fetch_news()
    news = analyze_news_for_symbol(symbol, articles)
    return {
        "status": "ok" if fng else "partial",
        "coin": symbol,
        "coin_name": coin_name,
        "fear_and_greed": fng,
        "trending": trending,
        "news": news,
        "sources": [
            {"provider": "alternative.me", "detail": "fear & greed index"},
            {"provider": "coingecko", "detail": "trending coins"},
            {"provider": "rss", "detail": "coindesk/cointelegraph headlines"},
        ],
    }
