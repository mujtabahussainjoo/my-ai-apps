from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import FundamentalMetric, MarketCandle, TechnicalIndicator, TradingPair, Cryptocurrency
from app.services import indicators as ind
from app.services.defillama import DefiLlamaClient
from app.services.http import CoinGeckoClient
from app.services.scanner import analyze_pair, load_candles_df

logger = logging.getLogger(__name__)


def persist_technical_indicators(db: Session, pair: TradingPair, timeframe: str) -> dict | None:
    df = load_candles_df(db, str(pair.id), timeframe, limit=settings.candle_lookback_bars)
    if df is None:
        return None
    analysis = analyze_pair(df, pair.symbol, timeframe)
    enriched = ind.compute_all(df)
    last = enriched.iloc[-1]
    computed_at = df["open_time"].iloc[-1]
    computed_at = computed_at.to_pydatetime() if hasattr(computed_at, "to_pydatetime") else computed_at
    values = {
        "trading_pair_id": pair.id,
        "timeframe": timeframe,
        "computed_at": computed_at,
        "rsi_14": _dec(last.get("rsi_14")),
        "macd": _dec(last.get("macd")),
        "macd_signal": _dec(last.get("macd_signal")),
        "macd_histogram": _dec(last.get("macd_hist")),
        "ema_9": _dec(last.get("ema_9")),
        "ema_21": _dec(last.get("ema_21")),
        "ema_50": _dec(last.get("ema_50")),
        "ema_200": _dec(last.get("ema_200")),
        "sma_50": _dec(last.get("sma_50")),
        "sma_200": _dec(last.get("sma_200")),
        "bb_upper": _dec(last.get("bb_upper")),
        "bb_middle": _dec(last.get("bb_middle")),
        "bb_lower": _dec(last.get("bb_lower")),
        "atr_14": _dec(last.get("atr_14")),
        "vwap": _dec(last.get("vwap")),
        "adx_14": _dec(last.get("adx_14")),
        "obv": _dec(last.get("obv")),
        "volume_ma_20": _dec(last.get("volume_ma_20")),
        "analysis": {
            "trend": analysis.trend,
            "rel_volume": analysis.rel_volume,
            "ema_stack_bullish": analysis.ema_stack_bullish,
            "ema_stack_bearish": analysis.ema_stack_bearish,
            "ema_cross_up": analysis.ema_cross_up,
            "ema_cross_down": analysis.ema_cross_down,
            "macd_cross_up": analysis.macd_cross_up,
            "macd_cross_down": analysis.macd_cross_down,
            "overbought": analysis.overbought,
            "oversold": analysis.oversold,
            "breakout": analysis.breakout,
            "breakdown": analysis.breakdown,
            "consolidation": analysis.consolidation,
            "volume_confirmed": analysis.volume_confirmed,
            "support": analysis.support,
            "resistance": analysis.resistance,
            "higher_highs": analysis.higher_highs,
            "higher_lows": analysis.higher_lows,
            "notes": analysis.notes,
        },
    }
    statement = pg_insert(TechnicalIndicator).values(**values)
    statement = statement.on_conflict_do_update(
        index_elements=["trading_pair_id", "timeframe", "computed_at"],
        set_={k: getattr(statement.excluded, k) for k in values if k not in ("trading_pair_id", "timeframe", "computed_at")},
    )
    db.execute(statement)
    return values["analysis"]


def compute_all_indicators(db: Session, pair_limit: int | None = None) -> dict:
    pair_limit = pair_limit or settings.candle_sync_pairs_limit
    pairs = db.execute(
        select(TradingPair)
        .where(TradingPair.is_eligible.is_(True))
        .limit(pair_limit)
    ).scalars().all()
    computed = 0
    for pair in pairs:
        for timeframe in settings.timeframe_list:
            try:
                if persist_technical_indicators(db, pair, timeframe) is not None:
                    computed += 1
            except Exception:
                logger.exception("indicator computation failed %s %s", pair.symbol, timeframe)
    db.commit()
    return {"pairs": len(pairs), "timeframe_rows": computed}


def _dec(value) -> float | None:
    if value is None:
        return None
    try:
        if isinstance(value, float) and np.isnan(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def technical_evidence(db: Session, pair: TradingPair) -> dict[str, Any]:
    evidence: dict[str, Any] = {
        "pair": pair.symbol,
        "timeframes": {},
        "sources": [],
    }
    for timeframe in settings.timeframe_list:
        df = load_candles_df(db, str(pair.id), timeframe, limit=settings.candle_lookback_bars)
        if df is None:
            evidence["timeframes"][timeframe] = {"status": "insufficient_data"}
            continue
        analysis = analyze_pair(df, pair.symbol, timeframe)
        evidence["timeframes"][timeframe] = {
            "status": "ok",
            "bars": len(df),
            "analysis": {
                "trend": analysis.trend,
                "rsi_14": analysis.rsi_14,
                "macd_hist": analysis.macd_hist,
                "adx_14": analysis.adx_14,
                "atr_pct": analysis.atr_pct,
                "rel_volume": analysis.rel_volume,
                "ema_stack_bullish": analysis.ema_stack_bullish,
                "ema_stack_bearish": analysis.ema_stack_bearish,
                "ema_cross_up": analysis.ema_cross_up,
                "ema_cross_down": analysis.ema_cross_down,
                "macd_cross_up": analysis.macd_cross_up,
                "macd_cross_down": analysis.macd_cross_down,
                "overbought": analysis.overbought,
                "oversold": analysis.oversold,
                "breakout": analysis.breakout,
                "breakdown": analysis.breakdown,
                "consolidation": analysis.consolidation,
                "volume_confirmed": analysis.volume_confirmed,
                "bb_position": analysis.bb_position,
                "support": analysis.support,
                "resistance": analysis.resistance,
                "higher_highs": analysis.higher_highs,
                "higher_lows": analysis.higher_lows,
                "notes": analysis.notes,
            },
        }
        evidence["sources"].append({"provider": "exchange_candles", "detail": f"{pair.exchange_id} {pair.symbol} {timeframe}"})
    trends = [
        v["analysis"]["trend"]
        for v in evidence["timeframes"].values()
        if isinstance(v.get("analysis"), dict) and v["analysis"].get("trend") in ("uptrend", "downtrend", "range")
    ]
    evidence["trend_alignment"] = {
        "uptrend_count": trends.count("uptrend"),
        "downtrend_count": trends.count("downtrend"),
        "range_count": trends.count("range"),
    }
    return evidence


def fundamental_evidence(db: Session, coin: Cryptocurrency, force_refresh: bool = False) -> dict[str, Any]:
    stale_after = timedelta(hours=settings.fundamental_refresh_hours)
    latest = (
        db.execute(
            select(FundamentalMetric)
            .where(FundamentalMetric.cryptocurrency_id == coin.id)
            .order_by(FundamentalMetric.fetched_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    is_stale = latest is None or (datetime.now(timezone.utc) - latest.fetched_at) > stale_after
    if not is_stale and not force_refresh:
        return _fundamental_pack(db, coin, latest)

    try:
        return _fetch_and_store_fundamentals(db, coin, llama_lookup=True)
    except Exception:
        logger.exception("fundamentals fetch failed for %s (%s)", coin.symbol, coin.coingecko_id)
        if latest is not None:
            return _fundamental_pack(db, coin, latest)
        return {"status": "no_data", "coin": coin.symbol, "sources": []}


def _fetch_and_store_fundamentals(db: Session, coin: Cryptocurrency, llama_lookup: bool = True) -> dict:
    cg = CoinGeckoClient()
    detail = cg.coin_detail(coin.coingecko_id)
    market_data = detail.get("market_data", {}) or {}
    links = detail.get("links", {}) or {}
    developer = detail.get("developer_data", {}) or {}
    community = detail.get("community_data", {}) or {}

    def num(x):
        try:
            return float(x) if x is not None else None
        except (TypeError, ValueError):
            return None

    categories = detail.get("categories", []) or []
    llama = None
    if llama_lookup:
        try:
            llama = DefiLlamaClient().protocol_tvl(coin.name, coin.symbol)
        except Exception:
            logger.exception("defillama lookup failed for %s", coin.symbol)

    fetched_at = datetime.now(timezone.utc)
    metric = FundamentalMetric(
        cryptocurrency_id=coin.id,
        source="coingecko+defillama",
        fetched_at=fetched_at,
        market_cap=_optional(num(market_data.get("market_cap", {}).get("usd"))),
        fully_diluted_valuation=_optional(num(market_data.get("fully_diluted_valuation", {}).get("usd"))),
        circulating_supply=_optional(num(market_data.get("circulating_supply"))),
        total_supply=_optional(num(market_data.get("total_supply"))),
        max_supply=_optional(num(market_data.get("max_supply"))),
        tvl=_optional(float(llama["tvl"])) if llama and llama.get("tvl") else None,
        github_commits_30d=_optional(developer.get("commit_count_4_weeks")) if developer.get("commit_count_4_weeks") is not None else None,
        data={
            "categories": categories,
            "homepage": (links.get("homepage") or [None])[0] if links.get("homepage") else None,
            "github_url": links.get("homepage") and developer.get("homepage"),
            "stars": developer.get("stars"),
            "forks": developer.get("forks"),
            "commit_count_4_weeks": developer.get("commit_count_4_weeks"),
            "sentiment_votes_up": community.get("sentiment_votes_up_percentage"),
            "watchlist_users": community.get("watchlist_users"),
            "tvl_detail": llama,
            "coingecko_url": f"https://www.coingecko.com/en/coins/{coin.coingecko_id}",
            "fetched_at": fetched_at.isoformat(),
        },
    )
    db.add(metric)
    db.commit()
    return _fundamental_pack(db, coin, metric)


def _fundamental_pack(db: Session, coin: Cryptocurrency, metric: FundamentalMetric | None) -> dict[str, Any]:
    if metric is None:
        return {"status": "no_data", "coin": coin.symbol, "sources": []}
    data = metric.data or {}
    circulating = _fl(metric.circulating_supply)
    total = _fl(metric.total_supply)
    max_supply = _fl(metric.max_supply)
    market_cap = _fl(metric.market_cap)
    fdv = _fl(metric.fully_diluted_valuation)
    tvl = _fl(metric.tvl)
    supply_gap_pct = (
        (total - circulating) / circulating * 100
        if circulating and total and circulating > 0
        else None
    )
    unlock_pressure = "high" if (supply_gap_pct or 0) > 50 else "medium" if (supply_gap_pct or 0) > 15 else "low" if supply_gap_pct is not None else None
    fdv_to_mcap = fdv / market_cap if fdv and market_cap else None
    tvl_to_mcap = tvl / market_cap if tvl and market_cap else None
    return {
        "status": "ok",
        "coin": coin.symbol,
        "name": coin.name,
        "market_cap": market_cap,
        "market_cap_rank": coin.market_cap_rank,
        "fully_diluted_valuation": fdv,
        "fdv_to_mcap": fdv_to_mcap,
        "circulating_supply": circulating,
        "total_supply": total,
        "max_supply": max_supply,
        "supply_gap_pct": supply_gap_pct,
        "unlock_pressure": unlock_pressure,
        "tvl": tvl,
        "tvl_to_mcap": tvl_to_mcap,
        "github_commits_30d": metric.github_commits_30d,
        "categories": data.get("categories", []),
        "sentiment_votes_up": data.get("sentiment_votes_up"),
        "fetched_at": metric.fetched_at.isoformat(),
        "sources": [
            {"provider": "coingecko", "url": data.get("coingecko_url"), "fetched_at": data.get("fetched_at")},
            {"provider": "defillama", "detail": data.get("tvl_detail"), "fetched_at": data.get("fetched_at")},
        ],
    }


def _fl(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _optional(value):
    return value


def cleanup_old_indicators(db: Session, keep: int = 40) -> int:
    deleted = 0
    pairs = db.execute(select(TradingPair.id)).scalars().all()
    for pair_id in pairs:
        for timeframe in settings.timeframe_list:
            rows = db.execute(
                select(TechnicalIndicator.id)
                .where(
                    TechnicalIndicator.trading_pair_id == pair_id,
                    TechnicalIndicator.timeframe == timeframe,
                )
                .order_by(TechnicalIndicator.computed_at.desc())
                .offset(keep)
            ).scalars().all()
            if rows:
                db.execute(delete(TechnicalIndicator).where(TechnicalIndicator.id.in_(rows)))
                deleted += len(rows)
    db.commit()
    return deleted
