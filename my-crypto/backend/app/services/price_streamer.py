"""Live price streamer.

Connects to the exchange WebSocket (via ccxt.pro) and continuously writes the
latest prices into Redis (`price:{pair_id}`, `bid:{pair_id}`, `ask:{pair_id}`),
so the demo engine, risk checks and dashboards always see live market prices
even when no browser is open. Runs as its own container in docker-compose.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from decimal import Decimal

import ccxt.pro as ccxtpro
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import get_redis
from app.db.models import MarketSnapshot, TradingPair
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)


def _load_pairs() -> tuple[list[str], dict[str, str]]:
    db = SessionLocal()
    try:
        pairs = (
            db.execute(
                select(TradingPair).where(
                    TradingPair.exchange_id == settings.exchange_id,
                    TradingPair.is_eligible.is_(True),
                    TradingPair.quote_symbol == "USDT",
                ).limit(40)
            )
            .scalars()
            .all()
        )
        return [p.symbol for p in pairs], {p.symbol: str(p.id) for p in pairs}
    finally:
        db.close()


async def stream() -> None:
    symbols, pair_ids = _load_pairs()
    if not symbols:
        logger.warning("no eligible pairs found; exiting (compose restart will retry)")
        return

    redis = get_redis()
    # TTL on every price key: if a symbol's feed stops ticking, the stale
    # cache expires and readers fall back to the freshest DB snapshot
    # instead of trading against a dead price.
    price_ttl = max(settings.market_cache_ttl_seconds * 2, 120)
    latest: dict[str, dict] = {}
    lock = asyncio.Lock()

    async def watch_chunk(chunk: list[str], exchange) -> None:
        nonlocal latest, last_snapshot
        while True:
            try:
                tickers = await exchange.watch_tickers(chunk)
                for symbol, ticker in tickers.items():
                    last = ticker.get("last") or ticker.get("close")
                    if not last:
                        continue
                    latest[symbol] = ticker
                    pair_id = pair_ids.get(symbol)
                    if not pair_id:
                        continue
                    redis.set(f"price:{pair_id}", str(last), ex=price_ttl)
                    if ticker.get("bid"):
                        redis.set(f"bid:{pair_id}", str(ticker["bid"]), ex=price_ttl)
                    if ticker.get("ask"):
                        redis.set(f"ask:{pair_id}", str(ticker["ask"]), ex=price_ttl)
            except Exception as exc:
                logger.warning("ticker stream error (%s) — reconnecting in 5s", exc)
                try:
                    await exchange.close()
                except Exception:
                    pass
                await asyncio.sleep(5)
                exchange = getattr(ccxtpro, settings.exchange_id)({"enableRateLimit": True})

    now = datetime.now(timezone.utc)
    last_snapshot = now

    async def snapshot_writer() -> None:
        nonlocal last_snapshot, latest
        while True:
            await asyncio.sleep(30)
            now = datetime.now(timezone.utc)
            if not latest or (now - last_snapshot).total_seconds() < 30:
                continue
            last_snapshot = now
            db = SessionLocal()
            try:
                async with lock:
                    items = list(latest.items())
                for symbol, ticker in items:
                    last = ticker.get("last") or ticker.get("close")
                    if not last or symbol not in pair_ids:
                        continue
                    db.add(
                        MarketSnapshot(
                            trading_pair_id=pair_ids[symbol],
                            price=Decimal(str(last)),
                            volume_24h=Decimal(str(ticker.get("quoteVolume") or 0)),
                            snapshot_at=now,
                        )
                    )
                db.commit()
            except Exception:
                db.rollback()
            finally:
                db.close()

    chunks = [symbols[i : i + 10] for i in range(0, len(symbols), 10)]
    logger.info("streaming %s symbols in %s chunk(s) from %s", len(symbols), len(chunks), settings.exchange_id)
    tasks = [watch_chunk(chunk, getattr(ccxtpro, settings.exchange_id)({"enableRateLimit": True})) for chunk in chunks]
    tasks.append(snapshot_writer())
    await asyncio.gather(*tasks)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        asyncio.run(stream())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
