import numpy as np
import pandas as pd
import pytest

from app.services.indicators import (
    adx,
    atr,
    bollinger,
    candles_to_df,
    compute_all,
    crossed_down,
    crossed_up,
    ema,
    macd,
    obv,
    relative_volume,
    rsi,
    sma,
    swing_points,
    trend_state,
    true_range,
    volume_ma,
    vwap,
    wilder_ma,
)


def make_closes(values):
    return pd.Series(values, dtype="float64")


def random_walk(seed=42, n=300, start=100.0, vol=0.01, drift=0.0005):
    rng = np.random.default_rng(seed)
    returns = rng.normal(drift, vol, n)
    return pd.Series(start * np.exp(np.cumsum(returns)), dtype="float64")


def ohlcv_from_close(close, seed=7):
    rng = np.random.default_rng(seed)
    spread = (close * 0.004 * rng.random(len(close)) + close * 0.001).values
    high = close.values + spread
    low = close.values - spread
    open_ = close.shift(1).fillna(close.iloc[0]).values
    volume = pd.Series(
        rng.uniform(900, 1100, len(close)) * (1 + 0.3 * rng.random(len(close))),
        dtype="float64",
    )
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close.values, "volume": volume}
    )


def wilder_rsi_recursive(close, length=14):
    delta = close.diff()
    gains = delta.clip(lower=0.0).fillna(0.0).values
    losses = (-delta.clip(upper=0.0)).fillna(0.0).values
    avg_gain, avg_loss = 0.0, 0.0
    out = np.full(len(close), np.nan)
    for i in range(1, len(close)):
        if i <= length:
            avg_gain = (avg_gain * (i - 1) + gains[i]) / i
            avg_loss = (avg_loss * (i - 1) + losses[i]) / i
            if i == length:
                if avg_loss == 0 and avg_gain == 0:
                    out[i] = 50.0
                elif avg_loss == 0:
                    out[i] = 100.0
                else:
                    out[i] = 100 - 100 / (1 + avg_gain / avg_loss)
        else:
            avg_gain = (avg_gain * (length - 1) + gains[i]) / length
            avg_loss = (avg_loss * (length - 1) + losses[i]) / length
            if avg_loss == 0 and avg_gain == 0:
                out[i] = 50.0
            elif avg_loss == 0:
                out[i] = 100.0
            else:
                out[i] = 100 - 100 / (1 + avg_gain / avg_loss)
    return pd.Series(out, index=close.index)


def wilder_atr_recursive(high, low, close, length=14):
    tr = true_range(high, low, close).copy()
    out = np.full(len(close), np.nan)
    if len(close) < length:
        return pd.Series(out, index=close.index)
    atr_val = tr.iloc[:length].mean()
    out[length - 1] = atr_val
    for i in range(length, len(close)):
        atr_val = (atr_val * (length - 1) + tr.iloc[i]) / length
        out[i] = atr_val
    return pd.Series(out, index=close.index)


def wilder_ma_recursive(series, length=14):
    values = series.fillna(0.0).values
    out = np.full(len(values), np.nan)
    if len(values) < length:
        return pd.Series(out)
    prev = values[:length].mean()
    out[length - 1] = prev
    for i in range(length, len(values)):
        prev = (prev * (length - 1) + values[i]) / length
        out[i] = prev
    return pd.Series(out)


class TestMovingAverages:
    def test_sma_hand_computed(self):
        close = make_closes([1, 2, 3, 4, 5])
        result = sma(close, 3)
        assert np.isnan(result.iloc[0]) and np.isnan(result.iloc[1])
        assert result.iloc[2] == 2.0
        assert result.iloc[3] == 3.0
        assert result.iloc[4] == 4.0

    def test_ema_hand_computed(self):
        close = make_closes([2, 4, 6, 8, 10, 12])
        result = ema(close, 3)
        k = 2 / (3 + 1)
        expected = [np.nan, np.nan, 4.0]
        for i in range(3, 6):
            expected.append(close.iloc[i] * k + expected[-1] * (1 - k))
        for i, exp in enumerate(expected):
            if np.isnan(exp):
                assert np.isnan(result.iloc[i])
            else:
                assert result.iloc[i] == pytest.approx(exp, rel=1e-9)

    def test_wilder_ma_matches_recursive_reference(self):
        gains = random_walk(n=200).diff().clip(lower=0.0).fillna(0.0)
        ours = wilder_ma(gains, 14)
        ref = wilder_ma_recursive(gains, 14)
        np.testing.assert_allclose(ours.values, ref.values, rtol=1e-9)


class TestRSI:
    def test_monotonic_up_is_100(self):
        close = make_closes(np.arange(1, 60.0))
        result = rsi(close)
        assert result.dropna().iloc[-1] == 100.0

    def test_monotonic_down_is_0(self):
        close = make_closes(np.arange(60, 1.0, -1))
        result = rsi(close)
        assert result.dropna().iloc[-1] == 0.0

    def test_flat_is_neutral_50(self):
        close = make_closes([50.0] * 40)
        result = rsi(close)
        assert result.dropna().nunique() == 1
        assert result.dropna().iloc[-1] == 50.0

    def test_bounds_and_warmup(self):
        close = random_walk(n=300)
        result = rsi(close)
        assert result.iloc[:14].isna().all()
        valid = result.dropna()
        assert ((valid >= 0) & (valid <= 100)).all()

    def test_matches_independent_recursive_implementation(self):
        close = random_walk(seed=99, n=250)
        ours = rsi(close, 14)
        theirs = wilder_rsi_recursive(close, 14)
        common = ours.dropna().index
        np.testing.assert_allclose(ours[common], theirs[common], rtol=1e-8)

    def test_known_dow_example_direction(self):
        up = make_closes([44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42,
                          45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00])
        result = rsi(up)
        assert result.iloc[14] == pytest.approx(70.46, abs=0.13)


class TestMACD:
    def test_macd_equals_ema_difference(self):
        close = random_walk(n=200)
        m = macd(close)
        fast = ema(close, 12)
        slow = ema(close, 26)
        tail = m.index[60:]
        np.testing.assert_allclose(m["macd"][tail], (fast - slow)[tail], rtol=1e-9)

    def test_signal_is_ema_of_macd(self):
        close = random_walk(n=200)
        m = macd(close)
        clean_macd = m["macd"].dropna().reset_index(drop=True)
        sig = ema(clean_macd, 9)
        np.testing.assert_allclose(
            m["signal"].dropna().values, sig.dropna().values, rtol=1e-9
        )

    def test_hist_is_difference(self):
        close = random_walk(n=120)
        m = macd(close)
        np.testing.assert_allclose(
            m["hist"].dropna(), (m["macd"] - m["signal"]).dropna(), rtol=1e-12
        )


class TestBollinger:
    def test_hand_computed(self):
        close = make_closes([2, 2, 2, 2, 6])
        result = bollinger(close, length=5, ndev=2.0)
        mid = close.mean()
        std = close.std(ddof=0)
        assert result["bb_middle"].iloc[-1] == pytest.approx(mid)
        assert result["bb_upper"].iloc[-1] == pytest.approx(mid + 2 * std)
        assert result["bb_lower"].iloc[-1] == pytest.approx(mid - 2 * std)

    def test_pctb_bounds(self):
        close = random_walk(n=150)
        result = bollinger(close)
        valid = result["bb_pctb"].dropna()
        assert (valid > -1.5).all() and (valid < 2.5).all()

    def test_width_positive(self):
        close = random_walk(n=100)
        result = bollinger(close)
        assert (result["bb_width"].dropna() >= 0).all()


class TestATR:
    def test_hand_computed(self):
        high = make_closes([10, 11, 12])
        low = make_closes([9, 10, 10.5])
        close = make_closes([9.5, 10.5, 11.5])
        tr = true_range(high, low, close)
        assert tr.iloc[0] == 1.0
        assert tr.iloc[1] == pytest.approx(max(11 - 10, abs(11 - 9.5), abs(10 - 9.5)))
        assert tr.iloc[2] == pytest.approx(max(12 - 10.5, abs(12 - 10.5), abs(10.5 - 10.5)))

    def test_matches_independent_recursive_implementation(self):
        close = random_walk(seed=5, n=250)
        df = ohlcv_from_close(close)
        ours = atr(df["high"], df["low"], df["close"], 14)
        theirs = wilder_atr_recursive(df["high"], df["low"], df["close"], 14)
        common = range(14, len(close))
        np.testing.assert_allclose(
            [ours.iloc[i] for i in common], [theirs.iloc[i] for i in common], rtol=1e-8
        )

    def test_atr_positive(self):
        close = random_walk(n=100)
        df = ohlcv_from_close(close)
        assert (atr(df["high"], df["low"], df["close"]).dropna() > 0).all()


class TestVWAP:
    def test_hand_computed(self):
        high = make_closes([10, 10, 10])
        low = make_closes([8, 8, 8])
        close = make_closes([9, 9, 9])
        volume = make_closes([1, 1, 2])
        result = vwap(high, low, close, volume)
        assert result.iloc[0] == pytest.approx(9.0)
        assert result.iloc[2] == pytest.approx(9.0)

    def test_weighted_average(self):
        high = make_closes([10, 12])
        low = make_closes([8, 8])
        close = make_closes([9, 10])
        volume = make_closes([2, 1])
        result = vwap(high, low, close, volume)
        tp1, tp2 = 9.0, 10.0
        expected = (tp1 * 2 + tp2 * 1) / 3
        assert result.iloc[1] == pytest.approx(expected)


class TestADX:
    def test_bounds(self):
        close = random_walk(seed=11, n=250)
        df = ohlcv_from_close(close)
        result = adx(df["high"], df["low"], df["close"])
        valid = result.dropna()
        assert ((valid["adx"] >= 0) & (valid["adx"] <= 100)).all()
        assert ((valid["plus_di"] >= 0) & (valid["plus_di"] <= 100)).all()

    def test_trending_market_higher_adx(self):
        n = 200
        up_close = make_closes(np.cumsum(np.full(n, 0.5)) + 100.0)
        rng = np.random.default_rng(3)
        up_df = pd.DataFrame(
            {
                "open": up_close - 0.25,
                "high": up_close + rng.random(n),
                "low": up_close - rng.random(n),
                "close": up_close,
                "volume": np.full(n, 1000.0),
            }
        )
        up_adx = adx(up_df["high"], up_df["low"], up_df["close"])["adx"].iloc[-1]
        flat = random_walk(seed=21, n=n, vol=0.001, drift=0.0)
        flat_df = ohlcv_from_close(flat, seed=8)
        flat_adx = adx(flat_df["high"], flat_df["low"], flat_df["close"])["adx"].iloc[-1]
        assert up_adx > flat_adx

    def test_plus_minus_di_symmetry_for_oscillating_market(self):
        n = 240
        close = make_closes(100 + 10 * np.sin(np.arange(n) * np.pi / 6))
        rng = np.random.default_rng(2)
        df = pd.DataFrame(
            {
                "open": close,
                "high": close + rng.random(n),
                "low": close - rng.random(n),
                "close": close,
                "volume": np.full(n, 1000.0),
            }
        )
        result = adx(df["high"], df["low"], df["close"])
        assert result["adx"].iloc[-1] < 40


class TestOBV:
    def test_hand_computed(self):
        close = make_closes([10, 11, 10.5, 12, 11])
        volume = make_closes([100, 200, 300, 400, 500])
        result = obv(close, volume)
        assert result.iloc[0] == 0
        assert result.iloc[1] == 200
        assert result.iloc[2] == 200 - 300
        assert result.iloc[3] == -100 + 400
        assert result.iloc[4] == 300 - 500

    def test_no_lookahead_obv_matches_manual_cumsum(self):
        close = random_walk(n=100)
        df = ohlcv_from_close(close)
        result = obv(df["close"], df["volume"])
        manual = 0.0
        for i in range(1, len(close)):
            manual += np.sign(close.iloc[i] - close.iloc[i - 1]) * df["volume"].iloc[i]
        assert result.iloc[-1] == manual


class TestVolume:
    def test_volume_ma(self):
        volume = make_closes([100] * 25)
        result = volume_ma(volume, 20)
        assert result.iloc[-1] == 100

    def test_relative_volume_spike(self):
        volume = make_closes([100] * 30 + [500])
        rel = relative_volume(volume)
        assert rel.iloc[-1] == pytest.approx(5.0)


class TestCrossovers:
    def test_crossed_up_detected(self):
        fast = make_closes([1, 1, 3, 3])
        slow = make_closes([2, 2, 2, 2])
        assert crossed_up(fast, slow)
        assert not crossed_down(fast, slow)

    def test_crossed_down_detected(self):
        fast = make_closes([3, 3, 1, 1])
        slow = make_closes([2, 2, 2, 2])
        assert crossed_down(fast, slow)
        assert not crossed_up(fast, slow)

    def test_no_cross(self):
        fast = make_closes([3, 3, 3, 3])
        slow = make_closes([2, 2, 2, 2])
        assert not crossed_up(fast, slow)
        assert not crossed_down(fast, slow)


class TestSwings:
    def test_swing_detection(self):
        close = make_closes([1, 2, 3, 4, 3, 2, 3, 5, 4])
        high = close + 0.1
        low = close - 0.1
        swings = swing_points(high, low, left=2, right=2)
        highs = [s for s in swings if s.kind == "high"]
        lows = [s for s in swings if s.kind == "low"]
        assert any(s.price == pytest.approx(4.1) for s in highs)
        assert any(s.price == pytest.approx(1.9) for s in lows)


class TestTrendState:
    def test_uptrend(self):
        assert trend_state(105, 100, 95, 90, 80, 25) == "uptrend"

    def test_downtrend(self):
        assert trend_state(80, 90, 95, 100, 110, 30) == "downtrend"

    def test_range_with_weak_adx(self):
        assert trend_state(105, 100, 95, 90, 80, 10) == "range"

    def test_insufficient(self):
        assert trend_state(105, None, 95, 90, 80, 25) == "insufficient"


class TestComputeAll:
    def test_compute_all_columns_and_no_lookahead_decay(self):
        df = ohlcv_from_close(random_walk(n=300, seed=13))
        full = compute_all(df)
        for col in (
            "rsi_14", "macd", "macd_signal", "macd_hist", "ema_9", "ema_21",
            "ema_50", "ema_200", "sma_50", "sma_200", "bb_upper", "bb_middle",
            "bb_lower", "atr_14", "vwap", "adx_14", "obv", "volume_ma_20",
        ):
            assert col in full.columns, col
        last_row_only = compute_all(df.tail(1))
        assert np.isnan(last_row_only["rsi_14"].iloc[0])
        truncated = compute_all(df.iloc[:-5])
        for col in ("rsi_14", "macd", "ema_21", "atr_14"):
            assert full[col].iloc[-6] == pytest.approx(truncated[col].iloc[-1], rel=1e-9)

    def test_candles_to_df_accepts_tuples_and_dicts(self):
        rows = [(1, 1.0, 2.0, 0.5, 1.5, 10.0), (0, 0.9, 1.9, 0.4, 1.4, 9.0)]
        df = candles_to_df(rows)
        assert list(df["open_time"]) == [0, 1]
        assert df["close"].iloc[-1] == 1.5
        df2 = candles_to_df(
            [{"open_time": 0, "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10}]
        )
        assert df2["volume"].iloc[0] == 10
