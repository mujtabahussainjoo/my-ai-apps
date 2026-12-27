"""Deterministic technical indicator calculations.

All functions are pure, use pandas/numpy only, and never look ahead beyond
the current bar. LLMs consume these outputs; they never compute them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd


def candles_to_df(candles: list[dict | tuple]) -> pd.DataFrame:
    rows = []
    for c in candles:
        if isinstance(c, dict):
            rows.append(
                {
                    "open_time": c.get("open_time") or c.get("ts"),
                    "open": c["open"],
                    "high": c["high"],
                    "low": c["low"],
                    "close": c["close"],
                    "volume": c["volume"],
                }
            )
        else:
            ts, o, h, low, cl, v = c[:6]
            rows.append(
                {"open_time": ts, "open": o, "high": h, "low": low, "close": cl, "volume": v}
            )
    df = pd.DataFrame(rows)
    df = df.astype(
        {
            "open": "float64",
            "high": "float64",
            "low": "float64",
            "close": "float64",
            "volume": "float64",
        }
    )
    return df.sort_values("open_time").reset_index(drop=True)


def sma(close: pd.Series, length: int) -> pd.Series:
    return close.rolling(length, min_periods=length).mean()


def ema(close: pd.Series, length: int) -> pd.Series:
    values = close.astype("float64").to_numpy()
    out = np.full(len(values), np.nan)
    valid_start = int(np.argmax(~np.isnan(values))) if (~np.isnan(values)).any() else -1
    if valid_start == -1 or len(values) - valid_start < length:
        return pd.Series(out, index=close.index)
    k = 2.0 / (length + 1)
    seed_end = valid_start + length - 1
    prev = float(np.nanmean(values[valid_start : seed_end + 1]))
    out[seed_end] = prev
    for i in range(seed_end + 1, len(values)):
        if np.isnan(values[i]):
            out[i] = prev
            continue
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return pd.Series(out, index=close.index)


def wilder_ma(series: pd.Series, length: int) -> pd.Series:
    s = series.astype("float64")
    values = s.to_numpy()
    mask = ~np.isnan(values)
    out = np.full(len(values), np.nan)
    count = 0
    seed_end = -1
    for i, ok in enumerate(mask):
        if ok:
            count += 1
        if count == length:
            seed_end = i
            break
    if seed_end == -1:
        return pd.Series(out, index=s.index)
    out[seed_end] = np.nanmean(values[: seed_end + 1])
    prev = out[seed_end]
    for i in range(seed_end + 1, len(values)):
        if mask[i]:
            prev = (prev * (length - 1) + values[i]) / length
        out[i] = prev
    return pd.Series(out, index=s.index)


def rsi(close: pd.Series, length: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = wilder_ma(gain, length)
    avg_loss = wilder_ma(loss, length)
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - (100.0 / (1.0 + rs))
    out = out.where(avg_loss != 0, 100.0)
    flat = (avg_gain == 0) & (avg_loss == 0)
    out = out.where(~flat, 50.0)
    out.iloc[:length] = np.nan
    return out


def macd(
    close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> pd.DataFrame:
    macd_line = ema(close, fast) - ema(close, slow)
    signal_line = ema(macd_line, signal)
    hist = macd_line - signal_line
    return pd.DataFrame({"macd": macd_line, "signal": signal_line, "hist": hist})


def bollinger(close: pd.Series, length: int = 20, ndev: float = 2.0) -> pd.DataFrame:
    mid = sma(close, length)
    std = close.rolling(length, min_periods=length).std(ddof=0)
    upper = mid + ndev * std
    lower = mid - ndev * std
    width = (upper - lower) / mid * 100.0
    pctb = (close - lower) / (upper - lower).replace(0.0, np.nan)
    return pd.DataFrame(
        {"bb_upper": upper, "bb_middle": mid, "bb_lower": lower, "bb_width": width, "bb_pctb": pctb}
    )


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev_close = close.shift(1)
    ranges = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    )
    return ranges.max(axis=1)


def atr(high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14) -> pd.Series:
    tr = true_range(high, low, close)
    return wilder_ma(tr, length)


def vwap(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series) -> pd.Series:
    typical = (high + low + close) / 3.0
    pv = typical * volume
    vol = volume.replace(0.0, np.nan)
    return pv.cumsum() / vol.cumsum()


def adx(
    high: pd.Series, low: pd.Series, close: pd.Series, length: int = 14
) -> pd.DataFrame:
    up = high.diff()
    down = -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    tr = true_range(high, low, close)
    atr_s = wilder_ma(tr, length)
    plus_di = 100.0 * wilder_ma(plus_dm, length) / atr_s
    minus_di = 100.0 * wilder_ma(minus_dm, length) / atr_s
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
    adx_line = wilder_ma(dx, length)
    return pd.DataFrame({"adx": adx_line, "plus_di": plus_di, "minus_di": minus_di})


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    direction = np.sign(close.diff()).fillna(0.0)
    return (direction * volume).cumsum()


def volume_ma(volume: pd.Series, length: int = 20) -> pd.Series:
    return volume.rolling(length, min_periods=max(1, length // 2)).mean()


def relative_volume(volume: pd.Series, length: int = 20) -> pd.Series:
    ma = volume_ma(volume.shift(1), length)
    return volume / ma.replace(0.0, np.nan)


def compute_all(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["rsi_14"] = rsi(out["close"])
    macd_df = macd(out["close"])
    out["macd"], out["macd_signal"], out["macd_hist"] = (
        macd_df["macd"],
        macd_df["signal"],
        macd_df["hist"],
    )
    for length in (9, 21, 50, 200):
        out[f"ema_{length}"] = ema(out["close"], length)
    out["sma_50"] = sma(out["close"], 50)
    out["sma_200"] = sma(out["close"], 200)
    bb = bollinger(out["close"])
    for col in bb.columns:
        out[col] = bb[col]
    out["atr_14"] = atr(out["high"], out["low"], out["close"])
    out["vwap"] = vwap(out["high"], out["low"], out["close"], out["volume"])
    adx_df = adx(out["high"], out["low"], out["close"])
    out["adx_14"], out["plus_di"], out["minus_di"] = (
        adx_df["adx"],
        adx_df["plus_di"],
        adx_df["minus_di"],
    )
    out["obv"] = obv(out["close"], out["volume"])
    out["volume_ma_20"] = volume_ma(out["volume"])
    out["rel_volume"] = relative_volume(out["volume"])
    return out


def crossed_up(fast: pd.Series, slow: pd.Series, lookback: int = 3) -> bool:
    if len(fast) < lookback + 1:
        return False
    diff = (fast - slow).tail(lookback + 1)
    return bool((diff.iloc[-1] > 0) and (diff.shift(1).iloc[-lookback:] <= 0).any())


def crossed_down(fast: pd.Series, slow: pd.Series, lookback: int = 3) -> bool:
    if len(fast) < lookback + 1:
        return False
    diff = (fast - slow).tail(lookback + 1)
    return bool((diff.iloc[-1] < 0) and (diff.shift(1).iloc[-lookback:] >= 0).any())


@dataclass
class Swing:
    index: int
    price: float
    kind: Literal["high", "low"]


def swing_points(high: pd.Series, low: pd.Series, left: int = 2, right: int = 2) -> list[Swing]:
    swings: list[Swing] = []
    h, l = high.values, low.values
    for i in range(left, len(h) - right):
        if h[i] == max(h[i - left : i + right + 1]):
            swings.append(Swing(index=i, price=float(h[i]), kind="high"))
        if l[i] == min(l[i - left : i + right + 1]):
            swings.append(Swing(index=i, price=float(l[i]), kind="low"))
    return swings


def trend_state(
    close: float,
    ema_9: float | None,
    ema_21: float | None,
    ema_50: float | None,
    ema_200: float | None,
    adx_value: float | None,
) -> Literal["uptrend", "downtrend", "range", "insufficient"]:
    if any(v is None or (isinstance(v, float) and np.isnan(v)) for v in (ema_9, ema_21, ema_50)):
        return "insufficient"
    bullish_stack = close > ema_9 > ema_21
    bearish_stack = close < ema_9 < ema_21
    if ema_200 is not None and not np.isnan(ema_200):
        bullish_stack = bullish_stack and ema_21 > ema_50 and ema_50 > ema_200 * 0.995
        bearish_stack = bearish_stack and ema_21 < ema_50 and ema_50 < ema_200 * 1.005
    strong = adx_value is None or np.isnan(adx_value) or adx_value >= 20
    if bullish_stack and strong:
        return "uptrend"
    if bearish_stack and strong:
        return "downtrend"
    return "range"
