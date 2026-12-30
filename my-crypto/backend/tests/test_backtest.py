import math
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from app.services.backtest import (
    EXPIRY_BARS,
    _bucket,
    _rule_flags,
    _simulate_trade,
    load_pair_candles,
    run_backtest,
)


def _df(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return pd.DataFrame(
        {
            "open_time": [start + timedelta(minutes=15 * i) for i in range(len(rows))],
            "open": [r[0] for r in rows],
            "high": [r[1] for r in rows],
            "low": [r[2] for r in rows],
            "close": [r[3] for r in rows],
            "volume": [1000.0] * len(rows),
        }
    )


class TestSimulateTrade:
    def test_uptrend_hits_target(self):
        rows = []
        for k in range(20):
            c = 100 + k * 0.5
            rows.append((c, c + 0.2, c - 0.2, c))
        df = _df(rows)
        entry, stop = 100.0, 98.0
        outcome, r, fwd, held, mfe, _mae = _simulate_trade(df, 0, entry, stop, 103.0, 12)
        assert outcome == "win"
        assert r == pytest.approx(1.5)  # target = entry + 1.5R
        assert fwd == pytest.approx(3.0)
        assert held >= 1
        assert mfe > 0

    def test_downtrend_hits_stop(self):
        rows = []
        for k in range(20):
            c = 100 - k * 0.5
            rows.append((c, c + 0.2, c - 0.2, c))
        df = _df(rows)
        outcome, r, fwd, _held, _mfe, mae = _simulate_trade(df, 0, 100.0, 98.0, 103.0, 12)
        assert outcome == "loss"
        assert r == pytest.approx(-1.0)
        assert fwd == pytest.approx(-2.0)
        assert mae < 0

    def test_flat_expires(self):
        rows = [(100.0, 100.05, 99.95, 100.0)] * 20
        df = _df(rows)
        outcome, r, fwd, held, _mfe, _mae = _simulate_trade(df, 0, 100.0, 98.0, 103.0, 12)
        assert outcome == "expired"
        assert held == 12
        assert r == pytest.approx(0.0, abs=1e-6)
        assert fwd == pytest.approx(0.0, abs=1e-6)

    def test_gap_through_stop_is_loss(self):
        # Bar 1 opens below the stop.
        df = _df(
            [
                (100.0, 100.5, 99.5, 100.0),
                (97.0, 97.5, 96.5, 97.0),
            ]
        )
        outcome, r, _fwd, held, _, _ = _simulate_trade(df, 0, 100.0, 98.0, 103.0, 5)
        assert outcome == "loss"
        assert r == pytest.approx(-1.0)
        assert held == 1

    def test_same_bar_ambiguity_is_conservative(self):
        # One bar touches both stop and target; close below target -> loss.
        df = _df(
            [
                (100.0, 100.5, 99.5, 100.0),
                (99.0, 104.0, 97.0, 99.0),
            ]
        )
        outcome, _, _, _, _, _ = _simulate_trade(df, 0, 100.0, 98.0, 103.0, 5)
        assert outcome == "loss"


class TestHelpers:
    def test_bucket_boundaries(self):
        assert _bucket(59.9) == "<60"
        assert _bucket(60.0) == "60-69"
        assert _bucket(69.99) == "60-69"
        assert _bucket(70.0) == "70-79"
        assert _bucket(80.0) == ">=80"

    def test_rule_flags(self):
        from app.services.scanner import PairAnalysis

        analysis = PairAnalysis(
            symbol="TESTUSDT",
            timeframe="1h",
            price=100.0,
            change_pct=1.0,
            rsi_14=60.0,
            macd_hist=0.5,
            adx_14=30.0,
            atr_pct=1.5,
            rel_volume=2.0,
            trend="uptrend",
            ema_stack_bullish=True,
            ema_stack_bearish=False,
            ema_cross_up=True,
            ema_cross_down=False,
            macd_cross_up=True,
            macd_cross_down=False,
            overbought=False,
            oversold=False,
            breakout=True,
            breakdown=False,
            consolidation=False,
            volume_confirmed=True,
            bb_position=0.2,
            support=95.0,
            resistance=105.0,
            higher_highs=True,
            higher_lows=True,
        )
        flags = _rule_flags(analysis)
        assert flags["trend_uptrend"] is True
        assert flags["trend_downtrend"] is False
        assert flags["rsi_50_68"] is True
        assert flags["adx_25"] is True
        assert flags["rel_volume_1_5"] is True
        assert flags["breakout"] is True
        assert flags["bb_low"] is True
        assert all(isinstance(v, bool) for v in flags.values())

    def test_expiry_bars_match_signal_ttl(self):
        assert EXPIRY_BARS["15m"] == 24
        assert EXPIRY_BARS["1h"] == 12
        assert EXPIRY_BARS["4h"] == 6
        assert EXPIRY_BARS["1d"] == 2


@pytest.mark.usefixtures("clean_market_tables")
class TestRunBacktest:
    def test_report_structure(self, db):
        from app.db.models import MarketCandle, TradingPair

        pair = TradingPair(
            exchange_id="binance",
            symbol="TESTUSDT",
            base_symbol="TEST",
            quote_symbol="USDT",
            is_eligible=True,
        )
        db.add(pair)
        db.flush()

        start = datetime(2026, 1, 1, tzinfo=UTC)
        rows = []
        for k in range(400):
            base = 100 + k * 0.3 + 8 * math.sin(k / 20)
            volume = 2500.0 if k % 7 == 0 else 1000.0
            rows.append(
                MarketCandle(
                    trading_pair_id=pair.id,
                    timeframe="1h",
                    open_time=start + timedelta(hours=k),
                    open=base,
                    high=base * 1.004,
                    low=base * 0.996,
                    close=base * 1.001,
                    volume=volume,
                    closed=True,
                )
            )
        db.add_all(rows)
        db.commit()

        report = run_backtest(
            db,
            timeframe="1h",
            step=1,
            limit_pairs=5,
            min_confidence_watchlist=50.0,
            min_confidence_trade=55.0,
        )
        assert report["timeframe"] == "1h"
        assert report["pairs_scanned"] >= 1
        assert report["pairs_used"] == 1
        assert report["bars_evaluated"] > 0
        assert {"signals", "wins", "losses", "expired", "win_rate"} <= set(report["overall"])
        assert "baseline" in report and report["baseline"]["bars"] == report["bars_evaluated"]
        for action_stats in report["by_action"].values():
            assert {"win_rate", "avg_r", "signals"} <= set(action_stats)
        for bucket, stats in report["by_score_bucket"].items():
            assert bucket in ("<60", "60-69", "70-79", ">=80")
            assert {"win_rate", "signals"} <= set(stats)
        assert report["by_rule"], "rule report should not be empty"
        for stats in report["by_rule"].values():
            assert {"fired", "wins", "losses", "expired", "win_rate"} <= set(stats)
            assert stats["fired"] >= 0
        assert any(s["fired"] > 0 for s in report["by_rule"].values())

    def test_no_candles_is_noop(self, db):
        report = run_backtest(db, timeframe="1h", limit_pairs=5)
        assert report["pairs_used"] == 0
        assert report["signals"] == 0
        assert report["overall"]["signals"] == 0

    def test_load_pair_candles_orders_ascending(self, db):
        from app.db.models import MarketCandle, TradingPair

        pair = TradingPair(
            exchange_id="binance",
            symbol="LOADUSDT",
            base_symbol="LOAD",
            quote_symbol="USDT",
            is_eligible=True,
        )
        db.add(pair)
        db.flush()
        start = datetime(2026, 1, 1, tzinfo=UTC)
        # Loader requires >= 60 closed candles; insert out of order.
        hours = list(reversed(range(65)))
        for k in hours:
            db.add(
                MarketCandle(
                    trading_pair_id=pair.id,
                    timeframe="1h",
                    open_time=start + timedelta(hours=k),
                    open=100,
                    high=101,
                    low=99,
                    close=100.5,
                    volume=1,
                    closed=True,
                )
            )
        db.commit()
        df = load_pair_candles(db, str(pair.id), "1h")
        assert df is not None
        assert len(df) == 65
        assert df["open_time"].is_monotonic_increasing


class TestSelectSignals:
    def _eval(self, symbol, t, technical, chart, liquidity, outcome="win", r=1.5, held=3):
        from app.services.backtest import Evaluation

        return Evaluation(
            pair_symbol=symbol,
            timeframe="1h",
            signal_time=t,
            scores={
                "technical": technical,
                "fundamental": 50.0,
                "chart": chart,
                "sentiment": 50.0,
                "liquidity": liquidity,
            },
            rules={"trend_uptrend": technical > 60},
            entry=100.0,
            stop=98.0,
            target_1=103.0,
            outcome=outcome,
            r_multiple=r,
            forward_return_pct=3.0,
            bars_held=held,
            max_favorable_pct=3.5,
            max_adverse_pct=-1.0,
            horizon_return_pct=1.0,
        )

    def test_threshold_gating_and_weighting(self):
        from app.services.backtest import DEFAULT_WEIGHTS, select_signals

        t0 = datetime(2026, 1, 1, tzinfo=UTC)
        strong = self._eval("A/USDT", t0, technical=90, chart=90, liquidity=80)
        weak = self._eval("B/USDT", t0, technical=55, chart=50, liquidity=50)
        out = select_signals([weak, strong], DEFAULT_WEIGHTS, min_confidence_trade=70)
        assert [o.pair_symbol for o in out] == ["A/USDT"]
        assert out[0].weighted >= 70

    def test_one_position_per_pair_gating(self):
        from app.services.backtest import DEFAULT_WEIGHTS, select_signals

        base = datetime(2026, 1, 1, tzinfo=UTC)
        first = self._eval("A/USDT", base, 90, 90, 80, held=5)
        overlapping = self._eval("A/USDT", base + timedelta(hours=2), 95, 95, 90)
        later = self._eval("A/USDT", base + timedelta(hours=10), 90, 90, 80)
        out = select_signals([first, overlapping, later], DEFAULT_WEIGHTS)
        symbols = [o.pair_symbol for o in out]
        assert symbols == ["A/USDT", "A/USDT"]
        assert out[0].signal_time == base and out[1].signal_time == base + timedelta(hours=10)


@pytest.mark.usefixtures("clean_market_tables")
class TestOptimizeRubrics:
    def _seed_uptrend_pair(self, db, symbol):
        import math

        from app.db.models import MarketCandle, TradingPair

        pair = TradingPair(
            exchange_id="binance",
            symbol=symbol,
            base_symbol=symbol[:-4],
            quote_symbol="USDT",
            is_eligible=True,
        )
        db.add(pair)
        db.flush()
        start = datetime(2026, 1, 1, tzinfo=UTC)
        for k in range(400):
            base = 100 + k * 0.3 + 8 * math.sin(k / 20)
            volume = 2500.0 if k % 7 == 0 else 1000.0
            db.add(
                MarketCandle(
                    trading_pair_id=pair.id,
                    timeframe="1h",
                    open_time=start + timedelta(hours=k),
                    open=base,
                    high=base * 1.004,
                    low=base * 0.996,
                    close=base * 1.001,
                    volume=volume,
                    closed=True,
                )
            )
        db.commit()
        return pair

    def test_report_structure_and_weight_sum(self, db):
        from app.services.backtest import optimize_rubrics

        self._seed_uptrend_pair(db, "OPTA/USDT")
        report = optimize_rubrics(db, timeframe="1h", folds=2, draws=4, step=10, min_train_signals=3)
        assert report["recommendation"] in ("adopt", "keep")
        assert report["evaluations"] > 0
        assert len(report["walk_forward"]) == 1  # folds-1 walk-forward steps
        if report["proposed_weights"]:
            assert abs(sum(report["proposed_weights"].values()) - 1.0) < 0.01

    def test_empty_history_report(self, db):
        from app.services.backtest import optimize_rubrics

        report = optimize_rubrics(db, timeframe="1h", folds=2, draws=2)
        assert report["recommendation"] == "keep"
        assert "not enough candle history" in report["reason"]
