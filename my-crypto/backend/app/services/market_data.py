from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Cryptocurrency, MarketCandle, MarketSnapshot, TradingPair
from app.services.ccxt_client import TIMEFRAME_SECONDS, get_exchange
from app.services.http import CoinGeckoClient

logger = logging.getLogger(__name__)

STABLECOIN_SYMBOLS = {
    "USDT", "USDC", "DAI", "TUSD", "FDUSD", "USDP", "BUSD", "PYUSD", "USDE",
    "USDS", "SUSD", "USD1", "EURC", "USDD", "GUSD", "HUSD", "ALUSD", "CUSD",
    "CRVUSD", "MIM", "DOLA", "LUSD", "XUSD", "RLUSD", "USDG",
}
WRAPPED_SYMBOLS = {
    "WBTC", "WETH", "WSTETH", "STETH", "RETH", "CBETH", "WEETH", "WBNB", "WAVAX",
    "WSOL", "WMATIC", "WFTM", "MATIC", "RENBTC", "HBTC", "TBTC", "SBTC", "LBTC",
    "PBTC", "SOBTC", "ANKRRETH", "OSETH", "MSOL", "JITOSOL", "BSOL", "STSOL",
}
LEVERAGED_PATTERN_ENDINGS = ("3L", "3S", "2L", "2S", "5L", "5S", "UP", "DOWN", "BULL", "BEAR")


def classify_asset(symbol: str, name: str, categories: list | None, rank: int | None) -> str | None:
    upper = symbol.upper()
    if upper in STABLECOIN_SYMBOLS:
        return "stablecoin"
    if upper in WRAPPED_SYMBOLS:
        return "wrapped_or_staked"
    if upper.endswith(LEVERAGED_PATTERN_ENDINGS) and len(upper) > 3:
        return "leveraged_token"
    if categories:
        lowered = {str(c).lower() for c in categories}
        if any("stablecoin" in c for c in lowered):
            return "stablecoin"
        if any("wrapped" in c or "liquid staking" in c for c in lowered):
            return "wrapped_or_staked"
    if name and "leveraged" in name.lower():
        return "leveraged_token"
    return None


def liquidity_score(quote_volume_24h: float | None) -> float:
    if not quote_volume_24h or quote_volume_24h <= 0:
        return 0.0
    volume = float(quote_volume_24h)
    if volume < 1e4:
        return 0.0
    import math

    ratio = math.log10(volume / 1e4) / math.log10(1e9 / 1e4)
    return round(min(100.0, max(0.0, ratio * 100.0)), 3)


def sync_universe(db: Session, top_n: int | None = None) -> dict:
    from app.db.models import AuditLog

    top_n = top_n or settings.crypto_scan_top_n
    cg = CoinGeckoClient()
    exchange = get_exchange()
    coins: list[dict] = []
    page = 1
    while len(coins) < top_n and page <= 10:
        chunk = cg.markets_page(page=page)
        if not chunk:
            break
        coins.extend(chunk)
        page += 1
    coins = coins[:top_n]

    coin_by_id: dict[str, Cryptocurrency] = {}
    excluded_count = 0
    for coin in coins:
        exclusion = classify_asset(
            coin["symbol"], coin["name"], coin.get("categories"), coin.get("market_cap_rank")
        )
        is_eligible = exclusion is None
        if not is_eligible:
            excluded_count += 1
        row = db.scalar(
            select(Cryptocurrency).where(Cryptocurrency.coingecko_id == coin["id"])
        )
        if row is None:
            row = Cryptocurrency(coingecko_id=coin["id"])
            db.add(row)
        row.symbol = coin["symbol"].upper()
        row.name = coin["name"]
        row.image_url = coin.get("image")
        row.market_cap_rank = coin.get("market_cap_rank")
        row.categories = coin.get("categories") or []
        row.is_eligible = is_eligible
        row.excluded_reason = exclusion
        coin_by_id[coin["id"]] = row
    db.flush()

    base_to_coin: dict[str, Cryptocurrency] = {}
    for coin in coin_by_id.values():
        base_to_coin.setdefault(coin.symbol, coin)

    spot_markets = exchange.spot_markets()
    pair_count = 0
    for market in spot_markets:
        symbol = market["symbol"]
        pair = db.scalar(
            select(TradingPair).where(
                TradingPair.exchange_id == exchange.exchange_id,
                TradingPair.symbol == symbol,
            )
        )
        if pair is None:
            pair = TradingPair(exchange_id=exchange.exchange_id, symbol=symbol)
            db.add(pair)
        pair.base_symbol = market["base"]
        pair.quote_symbol = market["quote"]
        pair.min_notional = (
            Decimal(str(market["min_notional"])) if market.get("min_notional") else None
        )
        pair.tick_size = (
            Decimal(str(market["tick_size"])) if market.get("tick_size") else None
        )
        pair.step_size = (
            Decimal(str(market["step_size"])) if market.get("step_size") else None
        )
        pair.is_spot = True
        matched = base_to_coin.get(market["base"])
        pair.cryptocurrency_id = matched.id if matched else None
        eligible = (
            matched is not None
            and matched.is_eligible
            and market["quote"] == "USDT"
            and (matched.market_cap_rank or 9999) <= top_n
        )
        pair.is_eligible = eligible
        pair.status = "active"
        pair_count += 1
    db.flush()
    db.add(AuditLog(action="market_universe_sync", entity_type="system", details={"coins": len(coins), "pairs": pair_count, "excluded": excluded_count}))
    summary = {"coins": len(coins), "pairs": pair_count, "excluded": excluded_count}
    logger.info("universe synced: %s", summary)
    return summary


def _candle_closed(open_time: datetime, timeframe: str) -> bool:
    end = open_time + timedelta(seconds=TIMEFRAME_SECONDS[timeframe])
    return end <= datetime.now(UTC)


def upsert_candles(db: Session, pair_id: str, timeframe: str, ohlcv: list[list]) -> int:
    rows = []
    for entry in ohlcv:
        ts, o, h, low, c, v = entry[:6]
        open_time = datetime.fromtimestamp(ts / 1000, tz=UTC)
        rows.append(
            {
                "trading_pair_id": pair_id,
                "timeframe": timeframe,
                "open_time": open_time,
                "open": o,
                "high": h,
                "low": low,
                "close": c,
                "volume": v,
                "closed": _candle_closed(open_time, timeframe),
            }
        )
    if not rows:
        return 0
    statement = pg_insert(MarketCandle).values(rows)
    statement = statement.on_conflict_do_update(
        index_elements=["trading_pair_id", "timeframe", "open_time"],
        set_={
            "open": statement.excluded.open,
            "high": statement.excluded.high,
            "low": statement.excluded.low,
            "close": statement.excluded.close,
            "volume": statement.excluded.volume,
            "closed": statement.excluded.closed,
        },
    )
    db.execute(statement)
    return len(rows)


def update_candles(db: Session, pair_limit: int | None = None) -> dict:
    pair_limit = pair_limit or settings.candle_sync_pairs_limit
    pairs = db.execute(
        select(TradingPair)
        .where(TradingPair.is_eligible.is_(True), TradingPair.quote_symbol == "USDT")
        .order_by(TradingPair.last_scanned_at.asc().nullsfirst())
        .limit(pair_limit)
    ).scalars().all()
    exchange = get_exchange()
    updated = 0
    errors = 0
    for pair in pairs:
        for timeframe in settings.timeframe_list:
            try:
                ohlcv = exchange.fetch_ohlcv(pair.symbol, timeframe, settings.candle_lookback_bars)
                upsert_candles(db, str(pair.id), timeframe, ohlcv)
                updated += 1
            except Exception:
                logger.exception("candle fetch failed %s %s", pair.symbol, timeframe)
                errors += 1
    db.commit()
    logger.info("candles updated: %s frames, %s errors", updated, errors)
    return {"pairs": len(pairs), "timeframes_updated": updated, "errors": errors}


def backfill_candles(
    db: Session,
    timeframe: str,
    days: int,
    pair_limit: int | None = None,
    batch_size: int = 1000,
) -> dict:
    """Deep-pull historical candles, paging from `days` ago up to now.

    Complements update_candles (which only fetches the trailing
    candle_lookback_bars). Safe to re-run: upserts are idempotent.
    """
    if timeframe not in TIMEFRAME_SECONDS:
        raise ValueError(f"unsupported timeframe: {timeframe}")
    tf_ms = TIMEFRAME_SECONDS[timeframe] * 1000
    now_ms = int(datetime.now(UTC).timestamp() * 1000)
    since_ms = now_ms - days * 86_400_000

    pairs = db.execute(
        select(TradingPair)
        .where(TradingPair.is_eligible.is_(True), TradingPair.quote_symbol == "USDT")
        .order_by(TradingPair.last_scanned_at.asc().nullsfirst())
        .limit(pair_limit or settings.candle_sync_pairs_limit)
    ).scalars().all()
    exchange = get_exchange()
    upserted = 0
    errors = 0
    for pair in pairs:
        cursor = since_ms
        try:
            while cursor < now_ms:
                ohlcv = exchange.fetch_ohlcv(pair.symbol, timeframe, batch_size, since=cursor)
                if not ohlcv:
                    break
                upserted += upsert_candles(db, str(pair.id), timeframe, ohlcv)
                last_ts = ohlcv[-1][0]
                if last_ts <= cursor:
                    break
                cursor = last_ts + tf_ms
                if len(ohlcv) < batch_size:
                    break
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("candle backfill failed %s %s", pair.symbol, timeframe)
            errors += 1
    summary = {"pairs": len(pairs), "timeframe": timeframe, "days": days, "candles": upserted, "errors": errors}
    logger.info("candles backfilled: %s", summary)
    return summary


def snapshot_markets(db: Session) -> dict:
    pairs = db.execute(
        select(TradingPair).where(
            TradingPair.is_eligible.is_(True), TradingPair.quote_symbol == "USDT"
        )
    ).scalars().all()
    if not pairs:
        return {"snapshots": 0}
    exchange = get_exchange()
    tickers = exchange.fetch_tickers([p.symbol for p in pairs])
    now = datetime.now(UTC)
    count = 0
    for pair in pairs:
        ticker = tickers.get(pair.symbol) or {}
        price = ticker.get("last") or ticker.get("close")
        if price is None:
            continue
        quote_volume = ticker.get("quoteVolume") or (
            (ticker.get("baseVolume") or 0) * price if ticker.get("baseVolume") else None
        )
        bid, ask = ticker.get("bid"), ticker.get("ask")
        spread_bps = None
        if bid and ask and bid > 0:
            spread_bps = Decimal(str((ask - bid) / ((ask + bid) / 2) * 1e4))
        snapshot = MarketSnapshot(
            trading_pair_id=pair.id,
            price=Decimal(str(price)),
            change_pct_1h=None,
            change_pct_24h=Decimal(str(ticker["percentage"])) if ticker.get("percentage") is not None else None,
            volume_24h=Decimal(str(quote_volume)) if quote_volume else None,
            volume_to_market_cap=None,
            spread_bps=spread_bps,
            liquidity_score=Decimal(str(liquidity_score(quote_volume))),
            snapshot_at=now,
            raw={
                "symbol": pair.symbol,
                "bid": bid,
                "ask": ask,
                "high": ticker.get("high"),
                "low": ticker.get("low"),
                "source": f"ccxt:{exchange.exchange_id}",
            },
        )
        pair.last_scanned_at = now
        db.add(snapshot)
        count += 1
    db.commit()
    logger.info("snapshots written: %s", count)
    return {"snapshots": count}
