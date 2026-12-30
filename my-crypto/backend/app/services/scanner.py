from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import MarketCandle, MarketSnapshot, TradingPair
from app.services import indicators as ind

logger = logging.getLogger(__name__)


@dataclass
class PairAnalysis:
    symbol: str
    timeframe: str
    price: float
    change_pct: float | None
    rsi_14: float | None
    macd_hist: float | None
    adx_14: float | None
    atr_pct: float | None
    rel_volume: float | None
    trend: str
    ema_stack_bullish: bool
    ema_stack_bearish: bool
    ema_cross_up: bool
    ema_cross_down: bool
    macd_cross_up: bool
    macd_cross_down: bool
    overbought: bool
    oversold: bool
    breakout: bool
    breakdown: bool
    consolidation: bool
    volume_confirmed: bool
    bb_position: float | None
    support: float | None
    resistance: float | None
    higher_highs: bool | None
    higher_lows: bool | None
    notes: list[str] = field(default_factory=list)


def load_candles_df(db: Session, pair_id: str, timeframe: str, limit: int = 400) -> pd.DataFrame | None:
    rows = db.execute(
        select(MarketCandle)
        .where(
            MarketCandle.trading_pair_id == pair_id,
            MarketCandle.timeframe == timeframe,
            MarketCandle.closed.is_(True),
        )
        .order_by(MarketCandle.open_time.desc())
        .limit(limit)
    ).scalars().all()
    if len(rows) < 60:
        return None
    rows = list(reversed(rows))
    return pd.DataFrame(
        {
            "open_time": [r.open_time for r in rows],
            "open": [float(r.open) for r in rows],
            "high": [float(r.high) for r in rows],
            "low": [float(r.low) for r in rows],
            "close": [float(r.close) for r in rows],
            "volume": [float(r.volume) for r in rows],
        }
    )


def analyze_pair(df: pd.DataFrame, symbol: str, timeframe: str) -> PairAnalysis:
    enriched = ind.compute_all(df)
    last = enriched.iloc[-1]
    price = float(last["close"])
    change_pct = (price / float(df["close"].iloc[-2]) - 1) * 100 if len(df) > 1 else None
    rsi_val = _f(last["rsi_14"])
    macd_hist = _f(last["macd_hist"])
    adx_val = _f(last["adx_14"])
    atr_pct = (
        float(last["atr_14"]) / price * 100
        if last["atr_14"] is not None and not np.isnan(last["atr_14"])
        else None
    )
    rel_vol = _f(last["rel_volume"])

    trend = ind.trend_state(
        price, _f(last["ema_9"]), _f(last["ema_21"]), _f(last["ema_50"]), _f(last["ema_200"]), adx_val
    )
    ema_bull = all(
        _f(last[k]) is not None and _f(last[v]) is not None and _f(last[k]) > _f(last[v])
        for k, v in (("ema_9", "ema_21"), ("ema_21", "ema_50"))
    )
    ema_bear = all(
        _f(last[k]) is not None and _f(last[v]) is not None and _f(last[k]) < _f(last[v])
        for k, v in (("ema_9", "ema_21"), ("ema_21", "ema_50"))
    )

    bb_width_series = enriched["bb_width"].dropna()
    consolidation = False
    if len(bb_width_series) >= 60:
        current_width = float(bb_width_series.iloc[-1])
        percentile = float((bb_width_series < current_width).mean() * 100)
        consolidation = percentile <= 25
    overbought = rsi_val is not None and rsi_val >= 70
    oversold = rsi_val is not None and rsi_val <= 30
    volume_confirmed = rel_vol is not None and rel_vol >= 1.5

    lookback_high = float(df["high"].iloc[-30:-1].max())
    lookback_low = float(df["low"].iloc[-30:-1].min())
    breakout = price > lookback_high and bool(volume_confirmed)
    breakdown = price < lookback_low and bool(volume_confirmed)

    swings = ind.swing_points(df["high"], df["low"], left=3, right=3)
    recent_highs = [s for s in swings if s.kind == "high"][-2:]
    recent_lows = [s for s in swings if s.kind == "low"][-2:]
    higher_highs = (
        len(recent_highs) == 2 and recent_highs[1].price > recent_highs[0].price
    ) if len(recent_highs) >= 2 else None
    higher_lows = (
        len(recent_lows) == 2 and recent_lows[1].price > recent_lows[0].price
    ) if len(recent_lows) >= 2 else None

    support = lookback_low
    resistance = lookback_high

    notes: list[str] = []
    if trend == "uptrend":
        notes.append("EMA stack bullish with price above key EMAs")
    if trend == "downtrend":
        notes.append("EMA stack bearish with price below key EMAs")
    if breakout:
        notes.append(f"Closed above 30-bar high {lookback_high:.6g} on elevated volume")
    if breakdown:
        notes.append(f"Closed below 30-bar low {lookback_low:.6g} on elevated volume")
    if consolidation:
        notes.append("Bollinger width compressed; consolidation regime")
    if overbought:
        notes.append("RSI overbought (>=70)")
    if oversold:
        notes.append("RSI oversold (<=30)")

    return PairAnalysis(
        symbol=symbol,
        timeframe=timeframe,
        price=price,
        change_pct=change_pct,
        rsi_14=rsi_val,
        macd_hist=macd_hist,
        adx_14=adx_val,
        atr_pct=atr_pct,
        rel_volume=rel_vol,
        trend=trend,
        ema_stack_bullish=ema_bull,
        ema_stack_bearish=ema_bear,
        ema_cross_up=ind.crossed_up(enriched["ema_9"], enriched["ema_21"]),
        ema_cross_down=ind.crossed_down(enriched["ema_9"], enriched["ema_21"]),
        macd_cross_up=ind.crossed_up(enriched["macd"], enriched["macd_signal"]),
        macd_cross_down=ind.crossed_down(enriched["macd"], enriched["macd_signal"]),
        overbought=overbought,
        oversold=oversold,
        breakout=breakout,
        breakdown=breakdown,
        consolidation=consolidation,
        volume_confirmed=volume_confirmed,
        bb_position=_f(last["bb_pctb"]),
        support=support,
        resistance=resistance,
        higher_highs=higher_highs,
        higher_lows=higher_lows,
        notes=notes,
    )


@dataclass
class ScanCandidate:
    symbol: str
    pair_id: str
    cryptocurrency_id: str | None
    price: float
    change_pct_24h: float | None
    volume_24h_usd: float | None
    liquidity_score: float
    rel_volume: float | None
    volatility_pct: float | None
    trend: str
    rsi_14: float | None
    adx_14: float | None
    unusual_volume: bool
    volatility_expansion: bool
    breakout: bool
    consolidation: bool
    scan_score: float
    analysis: dict
    reasons: list[str]


def scan_market(db: Session, timeframe: str = "1h") -> list[ScanCandidate]:
    pairs = db.execute(
        select(TradingPair).where(
            TradingPair.is_eligible.is_(True), TradingPair.quote_symbol == "USDT"
        )
    ).scalars().all()
    latest_snapshots = _latest_snapshots(db, [p.id for p in pairs])
    candidates: list[ScanCandidate] = []
    scanned = 0
    for pair in pairs:
        snapshot = latest_snapshots.get(pair.id)
        volume_24h = float(snapshot.volume_24h) if snapshot and snapshot.volume_24h else None
        if volume_24h is not None and volume_24h < settings.min_pair_volume_usd:
            continue
        df = load_candles_df(db, str(pair.id), timeframe)
        if df is None:
            continue
        scanned += 1
        analysis = analyze_pair(df, pair.symbol, timeframe)
        volatility_expansion = _volatility_expansion(df)
        candidate = _build_candidate(pair, snapshot, analysis, volatility_expansion)
        candidates.append(candidate)
        _write_snapshot_analysis(db, pair.id, candidate)
    candidates.sort(key=lambda c: c.scan_score, reverse=True)
    top = candidates[: settings.scan_top_candidates]
    logger.info("scan complete: %s scanned, %s candidates, top %s kept", scanned, len(candidates), len(top))
    return top


def _build_candidate(
    pair: TradingPair,
    snapshot: MarketSnapshot | None,
    analysis: PairAnalysis,
    volatility_expansion: bool,
) -> ScanCandidate:
    rel_vol = analysis.rel_volume or 0.0
    unusual_volume = rel_vol >= 2.0
    score = 0.0
    reasons: list[str] = []

    if rel_vol >= 1.5:
        score += min(25.0, (rel_vol - 1.0) * 12)
        reasons.append(f"relative volume {rel_vol:.2f}x vs 20-bar average")
    if analysis.trend == "uptrend":
        score += 20
        reasons.append("bullish trend structure")
    elif analysis.trend == "downtrend":
        score += 10
        reasons.append("bearish trend structure")
    if analysis.breakout:
        score += 20
        reasons.append("volume-confirmed breakout")
    if analysis.ema_cross_up or analysis.macd_cross_up:
        score += 10
        reasons.append("recent bullish momentum cross")
    if volatility_expansion:
        score += 10
        reasons.append("volatility expansion")
    if analysis.consolidation:
        score += 10
        reasons.append("tight consolidation (potential setup)")
    if analysis.oversold:
        score += 8
        reasons.append("RSI oversold")

    liquidity = float(snapshot.liquidity_score) if snapshot and snapshot.liquidity_score else 0.0
    score += liquidity * 0.15
    score = round(min(100.0, score), 2)

    return ScanCandidate(
        symbol=pair.symbol,
        pair_id=str(pair.id),
        cryptocurrency_id=str(pair.cryptocurrency_id) if pair.cryptocurrency_id else None,
        price=analysis.price,
        change_pct_24h=_snap_change(snapshot),
        volume_24h_usd=_snap_volume(snapshot),
        liquidity_score=liquidity,
        rel_volume=analysis.rel_volume,
        volatility_pct=analysis.atr_pct,
        trend=analysis.trend,
        rsi_14=analysis.rsi_14,
        adx_14=analysis.adx_14,
        unusual_volume=unusual_volume,
        volatility_expansion=volatility_expansion,
        breakout=analysis.breakout,
        consolidation=analysis.consolidation,
        scan_score=score,
        analysis=asdict(analysis),
        reasons=reasons,
    )


def _volatility_expansion(df: pd.DataFrame, length: int = 50) -> bool:
    high, low, close = df["high"], df["low"], df["close"]
    atr_series = ind.atr(high, low, close)
    atr_pct = atr_series / close * 100
    if len(atr_pct.dropna()) < length:
        return False
    current = float(atr_pct.iloc[-1])
    mean = float(atr_pct.iloc[-length:-1].mean())
    return current >= mean * 1.5


def _write_snapshot_analysis(db: Session, pair_id: str, candidate: ScanCandidate) -> None:
    snapshot = (
        db.execute(
            select(MarketSnapshot)
            .where(MarketSnapshot.trading_pair_id == pair_id)
            .order_by(MarketSnapshot.snapshot_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if snapshot is None:
        return
    raw = dict(snapshot.raw or {})
    raw["scan"] = {
        "score": candidate.scan_score,
        "trend": candidate.trend,
        "rel_volume": candidate.rel_volume,
        "unusual_volume": candidate.unusual_volume,
        "volatility_expansion": candidate.volatility_expansion,
        "breakout": candidate.breakout,
        "consolidation": candidate.consolidation,
        "reasons": candidate.reasons,
    }
    snapshot.raw = raw


def _latest_snapshots(db: Session, pair_ids: list) -> dict:
    if not pair_ids:
        return {}
    rows = db.execute(
        select(MarketSnapshot)
        .where(MarketSnapshot.trading_pair_id.in_(pair_ids))
        .order_by(MarketSnapshot.trading_pair_id, MarketSnapshot.snapshot_at.desc())
        .distinct(MarketSnapshot.trading_pair_id)
    ).scalars().all()
    return {s.trading_pair_id: s for s in rows}


def _snap_change(snapshot: MarketSnapshot | None) -> float | None:
    return float(snapshot.change_pct_24h) if snapshot and snapshot.change_pct_24h else None


def _snap_volume(snapshot: MarketSnapshot | None) -> float | None:
    return float(snapshot.volume_24h) if snapshot and snapshot.volume_24h else None


def _f(value) -> float | None:
    if value is None:
        return None
    try:
        if np.isnan(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
