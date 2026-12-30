import numpy as np
import pandas as pd
import pytest
from datetime import datetime, timezone
from sqlalchemy import select

from app.db.models import Cryptocurrency, MarketSnapshot, TradingPair
from app.services.scanner import analyze_pair, scan_market


def build_uptrend_candles(n=320, start=100.0, end=150.0, spike_last_volume=True):
    rng = np.random.default_rng(11)
    closes = np.linspace(start, end, n)
    noise = rng.normal(0, 0.4, n)
    closes = closes + noise
    rows = []
    base_time = pd.Timestamp("2026-11-01", tz="UTC")
    for i in range(n):
        close = float(closes[i])
        open_ = float(closes[i - 1]) if i > 0 else close
        high = max(open_, close) + abs(rng.normal(0, 0.3))
        low = min(open_, close) - abs(rng.normal(0, 0.3))
        volume = 1000.0 + rng.uniform(0, 200)
        if spike_last_volume and i == n - 1:
            volume = 4000.0
        rows.append(
            {
                "open_time": base_time + pd.Timedelta(hours=i),
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
            }
        )
    return pd.DataFrame(rows)


def build_downtrend_candles(n=320):
    rng = np.random.default_rng(5)
    closes = np.linspace(150.0, 100.0, n) + rng.normal(0, 0.4, n)
    rows = []
    base_time = pd.Timestamp("2026-11-01", tz="UTC")
    for i in range(n):
        close = float(closes[i])
        open_ = float(closes[i - 1]) if i > 0 else close
        high = max(open_, close) + abs(rng.normal(0, 0.3))
        low = min(open_, close) - abs(rng.normal(0, 0.3))
        rows.append(
            {
                "open_time": base_time + pd.Timedelta(hours=i),
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": 1000.0 + rng.uniform(0, 200),
            }
        )
    return pd.DataFrame(rows)


def build_consolidation_candles(n=320):
    rng = np.random.default_rng(9)
    closes = 100 + 2 * np.sin(np.linspace(0, 40, n)) + rng.normal(0, 0.3, n)
    rows = []
    base_time = pd.Timestamp("2026-11-01", tz="UTC")
    for i in range(n):
        close = float(closes[i])
        open_ = float(closes[i - 1]) if i > 0 else close
        high = max(open_, close) + abs(rng.normal(0, 0.2))
        low = min(open_, close) - abs(rng.normal(0, 0.2))
        rows.append(
            {
                "open_time": base_time + pd.Timedelta(hours=i),
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": 1000.0 + rng.uniform(0, 100),
            }
        )
    return pd.DataFrame(rows)


class TestAnalyzePair:
    def test_uptrend_detected(self):
        df = build_uptrend_candles()
        result = analyze_pair(df, "TEST/USDT", "1h")
        assert result.trend == "uptrend"
        assert result.ema_stack_bullish
        assert result.rsi_14 is not None and result.rsi_14 > 50
        assert result.support is not None and result.resistance is not None

    def test_downtrend_detected(self):
        df = build_downtrend_candles()
        result = analyze_pair(df, "TEST/USDT", "1h")
        assert result.trend == "downtrend"
        assert result.ema_stack_bearish
        assert result.ema_cross_up is False

    def test_volume_spike_confirms_breakout(self):
        df = build_uptrend_candles()
        result = analyze_pair(df, "TEST/USDT", "1h")
        assert result.volume_confirmed
        assert result.rel_volume is not None and result.rel_volume > 1.5
        assert result.notes

    def test_breakout_implies_no_breakdown(self):
        # Regression: breakdown was populated from breakout (copy-paste bug),
        # marking every volume-confirmed breakout as a breakdown too.
        df = build_uptrend_candles()
        result = analyze_pair(df, "TEST/USDT", "1h")
        if result.breakout:
            assert result.breakdown is False

    def test_downtrend_breakdown_not_breakout(self):
        df = build_downtrend_candles()
        # Force a volume spike on the last bar so breakdown volume check passes.
        df = df.copy()
        df.loc[df.index[-1], "volume"] = 4000.0
        result = analyze_pair(df, "TEST/USDT", "1h")
        if result.breakdown:
            assert result.breakout is False

    def test_consolidation_detected(self):
        df = build_consolidation_candles()
        result = analyze_pair(df, "TEST/USDT", "1h")
        assert result.consolidation

    def test_insufficient_data(self):
        df = build_uptrend_candles(n=30)
        result = analyze_pair(df, "TEST/USDT", "1h")
        assert result.trend == "insufficient"

    def test_analysis_dict_serializable(self):
        df = build_uptrend_candles()
        result = analyze_pair(df, "TEST/USDT", "1h")
        import dataclasses

        payload = dataclasses.asdict(result)
        import json

        assert json.loads(json.dumps(payload, default=str))


@pytest.fixture
def seeded_pair(db, clean_market_tables):
    coin = Cryptocurrency(
        coingecko_id="testcoin", symbol="TEST", name="Test Coin", market_cap_rank=10, is_eligible=True
    )
    db.add(coin)
    pair = TradingPair(
        exchange_id="binance",
        symbol="TEST/USDT",
        base_symbol="TEST",
        quote_symbol="USDT",
        cryptocurrency_id=coin.id,
        is_eligible=True,
    )
    db.add(pair)
    db.flush()
    return pair


def seed_candles(db, pair, df):
    from app.services.market_data import upsert_candles

    rows = [
        [int(r.open_time.timestamp() * 1000), r.open, r.high, r.low, r.close, r.volume]
        for r in df.itertuples()
    ]
    upsert_candles(db, str(pair.id), "1h", rows)


class TestScanMarket:
    def test_scan_returns_uptrend_candidate(self, db, seeded_pair):
        df = build_uptrend_candles()
        seed_candles(db, seeded_pair, df)
        db.add(
            MarketSnapshot(
                trading_pair_id=seeded_pair.id,
                price=150.0,
                change_pct_24h=2.0,
                volume_24h=50_000_000,
                liquidity_score=80,
                snapshot_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        candidates = scan_market(db)
        assert len(candidates) >= 1
        top = candidates[0]
        assert top.symbol == "TEST/USDT"
        assert top.trend == "uptrend"
        assert top.scan_score > 30
        assert top.reasons
        snapshot = db.execute(
            select(MarketSnapshot).where(MarketSnapshot.trading_pair_id == seeded_pair.id)
        ).scalars().first()
        assert snapshot.raw["scan"]["score"] == top.scan_score

    def test_low_volume_pair_filtered(self, db, seeded_pair):
        df = build_uptrend_candles()
        seed_candles(db, seeded_pair, df)
        db.add(
            MarketSnapshot(
                trading_pair_id=seeded_pair.id,
                price=150.0,
                volume_24h=100_000,
                liquidity_score=10,
                snapshot_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        candidates = scan_market(db)
        assert all(c.symbol != "TEST/USDT" for c in candidates)

    def test_no_candles_means_no_candidate(self, db, seeded_pair):
        db.add(
            MarketSnapshot(
                trading_pair_id=seeded_pair.id,
                price=150.0,
                volume_24h=50_000_000,
                snapshot_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        candidates = scan_market(db)
        assert candidates == []
