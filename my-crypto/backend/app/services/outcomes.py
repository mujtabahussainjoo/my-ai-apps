"""Label trade recommendations with their realized forward outcome.

Walks the candles that existed after each active BUY/STRONG_BUY
recommendation and records whether the planned stop-loss, target-1 or
signal expiry was reached first. Same-bar ambiguity (both hit inside one
candle) is resolved conservatively as a loss — mirroring the backtest
engine. Every outcome also stores the R-multiple so the calibration loop
and rubric optimization can use live outcomes alongside backtests.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    MarketCandle,
    RecommendationAction,
    RecommendationStatus,
    TradeRecommendation,
)

logger = logging.getLogger(__name__)

OUTCOME_WIN = "target_hit"
OUTCOME_LOSS = "stop_hit"
OUTCOME_EXPIRED = "expired"


def _naive_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt


def _outcome_for_rec(
    candles: pd.DataFrame, rec: TradeRecommendation, now: datetime
) -> tuple[str, datetime | None, float | None]:
    """Determine the forward outcome of a recommendation from its candles.

    Candle timestamps are naive UTC (TIMESTAMP WITHOUT TIME ZONE column),
    so all comparisons run in naive UTC.
    """
    entry = float(rec.entry_price) if rec.entry_price else None
    stop = float(rec.stop_loss) if rec.stop_loss else None
    target = float(rec.target_1) if rec.target_1 else None
    if entry is None or stop is None or target is None:
        return OUTCOME_EXPIRED, None, None
    start = _naive_utc(rec.created_at)
    expiry = _naive_utc(rec.expires_at)
    now_naive = _naive_utc(now)
    window = (
        candles[candles["open_time"] >= start].sort_values("open_time")
        if start
        else candles.sort_values("open_time")
    )
    risk = entry - stop
    if risk <= 0:
        return OUTCOME_EXPIRED, None, None
    for _, row in window.iterrows():
        bar_time = row["open_time"]
        if expiry is not None and bar_time > expiry:
            break
        low, high = float(row["low"]), float(row["high"])
        if low <= stop and high >= target:
            return OUTCOME_LOSS, bar_time.to_pydatetime(), -1.0
        if low <= stop:
            return OUTCOME_LOSS, bar_time.to_pydatetime(), -1.0
        if high >= target:
            return OUTCOME_WIN, bar_time.to_pydatetime(), round((target - entry) / risk, 4)
    if expiry is not None and now_naive >= expiry:
        last_close = float(window["close"].iloc[-1]) if len(window) else entry
        return OUTCOME_EXPIRED, expiry, round((last_close - entry) / risk, 4)
    return "", None, None  # still inside its signal window


def label_recommendation_outcomes(db: Session, now: datetime | None = None) -> dict:
    """Resolve active BUY/STRONG_BUY recommendations against candle history."""
    now = now or datetime.now(UTC)
    recs = (
        db.execute(
            select(TradeRecommendation).where(
                TradeRecommendation.status == RecommendationStatus.active,
                TradeRecommendation.action.in_([RecommendationAction.buy, RecommendationAction.strong_buy]),
            )
        )
        .scalars()
        .all()
    )
    labeled = {"target_hit": 0, "stop_hit": 0, "expired": 0, "pending": 0}
    for rec in recs:
        rows = (
            db.execute(
                select(MarketCandle)
                .where(
                    MarketCandle.trading_pair_id == rec.trading_pair_id,
                    MarketCandle.timeframe == rec.timeframe,
                    MarketCandle.closed.is_(True),
                )
                .order_by(MarketCandle.open_time.asc())
            )
            .scalars()
            .all()
        )
        if not rows:
            labeled["pending"] += 1
            continue
        candles = pd.DataFrame(
            {
                "open_time": [r.open_time for r in rows],
                "open": [float(r.open) for r in rows],
                "high": [float(r.high) for r in rows],
                "low": [float(r.low) for r in rows],
                "close": [float(r.close) for r in rows],
                "volume": [float(r.volume) for r in rows],
            }
        )
        outcome, outcome_at, r_multiple = _outcome_for_rec(candles, rec, now)
        if outcome == "":
            labeled["pending"] += 1
            continue
        rec.outcome = outcome
        rec.outcome_at = outcome_at
        rec.outcome_r_multiple = (
            Decimal(str(r_multiple)).quantize(Decimal("0.0001")) if r_multiple is not None else None
        )
        # The signal window is resolved either way; only executed recs keep
        # their executed status.
        if rec.status == RecommendationStatus.active:
            rec.status = RecommendationStatus.expired
        labeled[outcome] += 1
        try:
            from app.services.agent_memory import record_outcome_pattern

            record_outcome_pattern(db, rec, outcome)
        except Exception:
            logger.exception("outcome pattern memory write failed for %s", rec.pair_symbol)
    db.commit()
    summary = {"recs": len(recs), **labeled}
    logger.info("recommendation outcomes labeled: %s", summary)
    return summary
