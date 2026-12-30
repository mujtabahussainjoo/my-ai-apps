from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.services.outcomes import (
    OUTCOME_EXPIRED,
    OUTCOME_LOSS,
    OUTCOME_WIN,
    label_recommendation_outcomes,
)


def _seed_rec_and_candles(db, symbol, candles, entry=100.0, stop=98.0, target=103.0, tf="1h"):
    """Seed an active BUY recommendation plus candles AFTER its creation."""
    from app.db.models import (
        Cryptocurrency,
        MarketCandle,
        RecommendationAction,
        RecommendationStatus,
        TradeRecommendation,
        TradingPair,
    )

    coin = Cryptocurrency(
        coingecko_id=symbol.lower().replace("/", "-"),
        symbol=symbol[:-4],
        name=symbol[:-4],
        market_cap_rank=10,
        is_eligible=True,
    )
    db.add(coin)
    pair = TradingPair(
        exchange_id="binance",
        symbol=symbol,
        base_symbol=symbol[:-4],
        quote_symbol="USDT",
        is_eligible=True,
        cryptocurrency_id=coin.id,
    )
    db.add(pair)
    db.flush()
    start = datetime(2026, 1, 1, tzinfo=UTC)
    rec = TradeRecommendation(
        cryptocurrency_id=coin.id,
        trading_pair_id=pair.id,
        crypto_name=symbol[:-4],
        pair_symbol=symbol,
        action=RecommendationAction.buy,
        status=RecommendationStatus.active,
        current_price=Decimal(str(entry)),
        entry_price=Decimal(str(entry)),
        stop_loss=Decimal(str(stop)),
        target_1=Decimal(str(target)),
        confidence=Decimal(75),
        timeframe=tf,
        technical_explanation="test",
        created_at=start,
        expires_at=start + timedelta(hours=12),
    )
    db.add(rec)
    for i, (high, low, close) in enumerate(candles):
        db.add(
            MarketCandle(
                trading_pair_id=pair.id,
                timeframe=tf,
                open_time=start + timedelta(hours=i + 1),
                open=entry,
                high=high,
                low=low,
                close=close,
                volume=1000,
                closed=True,
            )
        )
    db.commit()
    return rec


@pytest.mark.usefixtures("clean_market_tables")
class TestOutcomeLabeling:
    def test_target_hit(self, db):
        rec = _seed_rec_and_candles(db, "WIN/USDT", [(101, 99.5, 100.5), (104, 100, 103.5)])
        summary = label_recommendation_outcomes(db, now=datetime(2026, 1, 2, tzinfo=UTC))
        db.refresh(rec)
        assert rec.outcome == OUTCOME_WIN
        assert float(rec.outcome_r_multiple) == pytest.approx(1.5)
        assert summary["target_hit"] == 1
        assert rec.status.value == "expired"

    def test_stop_hit(self, db):
        rec = _seed_rec_and_candles(db, "LOSS/USDT", [(100.5, 97.5, 98.2)])
        label_recommendation_outcomes(db, now=datetime(2026, 1, 2, tzinfo=UTC))
        db.refresh(rec)
        assert rec.outcome == OUTCOME_LOSS
        assert float(rec.outcome_r_multiple) == -1.0

    def test_same_bar_ambiguity_conservative_loss(self, db):
        # One candle touches both SL and TP; close below target -> loss.
        rec = _seed_rec_and_candles(db, "AMB/USDT", [(104.0, 97.0, 99.0)])
        label_recommendation_outcomes(db, now=datetime(2026, 1, 2, tzinfo=UTC))
        db.refresh(rec)
        assert rec.outcome == OUTCOME_LOSS

    def test_expired_at_window_end(self, db):
        rec = _seed_rec_and_candles(db, "EXP/USDT", [(101, 99, 100.8), (100.9, 99.2, 100.4)])
        label_recommendation_outcomes(db, now=datetime(2026, 1, 2, tzinfo=UTC))
        db.refresh(rec)
        assert rec.outcome == OUTCOME_EXPIRED
        assert rec.outcome_at is not None

    def test_pending_when_still_inside_window(self, db):
        rec = _seed_rec_and_candles(db, "PEND/USDT", [(100.5, 99.5, 100.2)])
        label_recommendation_outcomes(db, now=datetime(2026, 1, 1, 2, tzinfo=UTC))
        db.refresh(rec)
        assert rec.outcome is None
        assert rec.status.value == "active"

    def test_idempotent(self, db):
        _seed_rec_and_candles(db, "IDEM/USDT", [(101, 99.5, 100.5), (104, 100, 103.5)])
        label_recommendation_outcomes(db, now=datetime(2026, 1, 2, tzinfo=UTC))
        summary2 = label_recommendation_outcomes(db, now=datetime(2026, 1, 2, tzinfo=UTC))
        assert summary2["recs"] == 0  # no active BUY recs remain
