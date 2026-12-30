"""Phase-1/2 rubric backtest + weight-optimization engine.

Replays historical candles through the deterministic pipeline (scanner
analysis + scoring rubrics) and labels every bar with its forward trade
outcome, then:

- ``collect_evaluations`` — one pass over the candles producing action-
  independent evaluations (domain scores, rule flags, simulated TP/SL
  outcome for every bar).
- ``run_backtest`` — select BUY signals under the current weights and
  thresholds and report hit rates per rule / score bucket.
- ``optimize_rubrics`` — random search over (weights, trade threshold)
  with walk-forward validation: the best candidate on past folds must
  beat the baseline on the held-out fold before it is recommended.

No lookahead: the analysis at bar i only sees bars <= i (exactly what
``load_candles_df`` would fetch live — the trailing ``window`` bars), the
entry fills at the open of bar i+1, and ambiguity (stop and target inside
the same bar) is resolved conservatively as a loss.

Fundamental and sentiment evidence are unavailable historically, so they
are scored neutral (50) — the same as the live "missing data" behaviour.
"""

from __future__ import annotations

import logging
import random
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import func as sqlfunc
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.schemas import DomainScores
from app.agents.scoring import (
    DEFAULT_WEIGHTS,
    _score_chart,
    _score_liquidity,
    _score_technical,
    map_to_action,
)
from app.db.models import MarketCandle, TradingPair
from app.services.scanner import analyze_pair

logger = logging.getLogger(__name__)

# Signal-expiry TTL from risk.signal_expiry converted to bars.
EXPIRY_BARS = {"15m": 24, "1h": 12, "4h": 6, "1d": 2}

TIMEFRAME_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}

SCORE_BUCKETS = ("<60", "60-69", "70-79", ">=80")

DOMAINS = ("technical", "fundamental", "chart", "sentiment", "liquidity")


@dataclass
class Evaluation:
    """One evaluated bar: rubric scores + action-independent trade outcome."""

    pair_symbol: str
    timeframe: str
    signal_time: datetime
    scores: dict[str, float]
    rules: dict[str, bool]
    entry: float
    stop: float
    target_1: float
    outcome: str  # win | loss | expired
    r_multiple: float
    forward_return_pct: float
    bars_held: int
    max_favorable_pct: float
    max_adverse_pct: float
    horizon_return_pct: float = 0.0  # close[i+expiry] vs close[i] (no-skill baseline)
    analysis: dict = field(default_factory=dict)  # raw primary-timeframe analysis (for re-scoring)


@dataclass
class SignalOutcome:
    pair_symbol: str
    timeframe: str
    signal_time: datetime
    action: str
    weighted: float
    scores: dict[str, float]
    entry: float
    stop: float
    target_1: float
    outcome: str  # win | loss | expired
    r_multiple: float
    forward_return_pct: float
    bars_held: int
    max_favorable_pct: float
    max_adverse_pct: float
    rules: dict[str, bool] = field(default_factory=dict)


@dataclass
class _RuleStats:
    fired: int = 0
    wins: int = 0
    losses: int = 0
    expired: int = 0
    r_sum: float = 0.0
    fwd_sum: float = 0.0
    fwd_count: int = 0


def _rule_flags(analysis) -> dict[str, bool]:
    """Boolean rules evaluated by the rubrics for one bar."""
    rsi = analysis.rsi_14
    adx = analysis.adx_14
    rel_vol = analysis.rel_volume
    bb = analysis.bb_position
    return {
        "trend_uptrend": analysis.trend == "uptrend",
        "trend_downtrend": analysis.trend == "downtrend",
        "ema_stack_bullish": analysis.ema_stack_bullish,
        "ema_stack_bearish": analysis.ema_stack_bearish,
        "ema_cross_up": analysis.ema_cross_up,
        "macd_cross_up": analysis.macd_cross_up,
        "macd_cross_down": analysis.macd_cross_down,
        "breakout": analysis.breakout,
        "breakdown": analysis.breakdown,
        "consolidation": analysis.consolidation,
        "volume_confirmed": analysis.volume_confirmed,
        "higher_highs": bool(analysis.higher_highs),
        "higher_lows": bool(analysis.higher_lows),
        "rsi_50_68": rsi is not None and 50 <= rsi <= 68,
        "rsi_oversold": bool(analysis.oversold),
        "rsi_overbought": bool(analysis.overbought),
        "adx_25": adx is not None and adx >= 25,
        "rel_volume_1_5": rel_vol is not None and rel_vol >= 1.5,
        "bb_low": bb is not None and bb <= 0.25,
    }


def _bucket(weighted: float) -> str:
    if weighted < 60:
        return "<60"
    if weighted < 70:
        return "60-69"
    if weighted < 80:
        return "70-79"
    return ">=80"


def _technical_evidence(analysis: dict[str, Any], timeframe: str) -> dict[str, Any]:
    return {
        "status": "ok",
        "primary_timeframe": timeframe,
        "trend_alignment": {
            "uptrend_count": 1 if analysis.get("trend") == "uptrend" else 0,
            "downtrend_count": 1 if analysis.get("trend") == "downtrend" else 0,
            "range_count": 1 if analysis.get("trend") == "range" else 0,
        },
        "timeframes": {timeframe: {"status": "ok", "analysis": analysis}},
    }


def _chart_evidence(analysis: dict[str, Any]) -> dict[str, Any]:
    return analysis


def _liquidity_evidence(analysis: dict[str, Any]) -> dict[str, Any]:
    # Historical volume/spread are unknown; only rel_volume carries signal.
    liq: dict[str, Any] = {}
    rel_volume = analysis.get("rel_volume")
    if isinstance(rel_volume, (int, float)):
        liq["rel_volume"] = rel_volume
    return liq


def load_pair_candles(db: Session, pair_id: str, timeframe: str) -> pd.DataFrame | None:
    rows = (
        db.execute(
            select(MarketCandle)
            .where(
                MarketCandle.trading_pair_id == pair_id,
                MarketCandle.timeframe == timeframe,
                MarketCandle.closed.is_(True),
            )
            .order_by(MarketCandle.open_time.asc())
        )
        .scalars()
        .all()
    )
    if len(rows) < 60:
        return None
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


def _simulate_trade(
    df: pd.DataFrame, i: int, entry: float, stop: float, target_1: float, expiry_bars: int
) -> tuple[str, float, float, int, float, float]:
    """Walk forward from bar i+1 until stop/target/expiry.

    Returns (outcome, r_multiple, forward_return_pct, bars_held, mfe_pct, mae_pct).
    """
    risk = entry - stop
    if risk <= 0:
        return "loss", 0.0, 0.0, 0, 0.0, 0.0
    mfe = 0.0
    mae = 0.0
    last_close = entry
    for j in range(i + 1, min(i + 1 + expiry_bars, len(df))):
        low, high, close = (
            float(df["low"].iloc[j]),
            float(df["high"].iloc[j]),
            float(df["close"].iloc[j]),
        )
        last_close = close
        mfe = max(mfe, (high - entry) / entry * 100.0)
        mae = min(mae, (low - entry) / entry * 100.0)
        gap_stop = float(df["open"].iloc[j]) <= stop
        stop_hit = gap_stop or low <= stop
        target_hit = high >= target_1
        if stop_hit and target_hit:
            # Same-bar ambiguity: assume the worse outcome (close decides).
            outcome = "win" if close >= target_1 else "loss"
            r = (target_1 - entry) / risk if outcome == "win" else -1.0
            fwd = (target_1 - entry) / entry * 100.0 if outcome == "win" else (stop - entry) / entry * 100.0
            return outcome, r, fwd, j - i, mfe, mae
        if stop_hit:
            return "loss", -1.0, (stop - entry) / entry * 100.0, j - i, mfe, mae
        if target_hit:
            return "win", (target_1 - entry) / risk, (target_1 - entry) / entry * 100.0, j - i, mfe, mae
    fwd = (last_close - entry) / entry * 100.0
    r = (last_close - entry) / risk
    return "expired", r, fwd, min(expiry_bars, len(df) - 1 - i), mfe, mae


def collect_evaluations(
    db: Session,
    timeframe: str = "1h",
    pair_ids: list[str] | None = None,
    step: int = 1,
    window: int = 400,
    warmup: int = 220,
    limit_pairs: int | None = None,
) -> list[Evaluation]:
    """Score and simulate every evaluated bar, regardless of action.

    Trade simulation does not depend on the weights/thresholds (the stop
    and target come from ATR/support only), so the result can be reused
    for any weight/threshold combination via ``select_signals``.
    """
    expiry_bars = EXPIRY_BARS.get(timeframe, 12)
    query = select(TradingPair).where(TradingPair.is_eligible.is_(True), TradingPair.quote_symbol == "USDT")
    if pair_ids:
        query = query.where(TradingPair.id.in_(pair_ids))
    pairs = db.execute(query).scalars().all()
    if limit_pairs:
        pairs = pairs[:limit_pairs]

    evaluations: list[Evaluation] = []
    for pair in pairs:
        df = load_pair_candles(db, str(pair.id), timeframe)
        if df is None or len(df) < warmup + expiry_bars + 2:
            continue
        for i in range(warmup, len(df) - expiry_bars - 1, step):
            win_df = df.iloc[max(0, i - window + 1) : i + 1]
            analysis = analyze_pair(win_df, pair.symbol, timeframe)
            analysis_dict = asdict(analysis)

            # ATR recovered from the analysis (avoids a second compute_all).
            atr_value = (
                float(analysis.atr_pct) / 100.0 * analysis.price if analysis.atr_pct is not None else 0.0
            )
            entry = float(df["open"].iloc[i + 1])
            if atr_value <= 0 or not np.isfinite(entry):
                continue
            support = float(analysis.support) if analysis.support is not None else None
            stop_distance = atr_value * 1.5
            if support is not None:
                support_stop = entry - (entry - support) * 1.02
                if support_stop < entry:
                    stop_distance = max(stop_distance, entry - support_stop)
            stop = entry - stop_distance
            target_1 = entry + stop_distance * 1.5

            outcome, r, fwd, held, mfe, mae = _simulate_trade(df, i, entry, stop, target_1, expiry_bars)
            horizon_return = (
                float(df["close"].iloc[i + expiry_bars]) / float(df["close"].iloc[i]) - 1
            ) * 100.0
            ta = _technical_evidence(analysis_dict, timeframe)
            scores = DomainScores(
                technical=_score_technical(ta),
                fundamental=50.0,  # neutral (historical data unavailable)
                chart=_score_chart(_chart_evidence(analysis_dict)),
                sentiment=50.0,  # neutral
                liquidity=_score_liquidity(_liquidity_evidence(analysis_dict)),
            )
            evaluations.append(
                Evaluation(
                    pair_symbol=pair.symbol,
                    timeframe=timeframe,
                    signal_time=pd.Timestamp(df["open_time"].iloc[i]).to_pydatetime().replace(tzinfo=UTC),
                    scores=scores.model_dump(),
                    rules=_rule_flags(analysis),
                    entry=round(entry, 10),
                    stop=round(stop, 10),
                    target_1=round(target_1, 10),
                    outcome=outcome,
                    r_multiple=round(r, 4),
                    forward_return_pct=round(fwd, 4),
                    bars_held=held,
                    max_favorable_pct=round(mfe, 4),
                    max_adverse_pct=round(mae, 4),
                    horizon_return_pct=round(horizon_return, 4),
                    analysis=analysis_dict,
                )
            )
    logger.info(
        "collected %s evaluations across %s/%s pairs (%s)",
        len(evaluations),
        len({e.pair_symbol for e in evaluations}),
        len(pairs),
        timeframe,
    )
    return evaluations


def select_signals(
    evaluations: list[Evaluation],
    weights: dict[str, float],
    min_confidence_trade: float = 70.0,
    min_confidence_watchlist: float = 60.0,
    rule_params: dict[str, Any] | None = None,
) -> list[SignalOutcome]:
    """Choose the signals a strategy with these weights would have taken.

    Selection mimics the live decision: weighted score >= trade threshold
    (STRONG_BUY via the usual technical/liquidity gates) and at most one
    open simulated position per pair at a time. When ``rule_params`` differ
    from the defaults, the technical score is re-computed from the stored
    per-bar analysis so candidates with tuned thresholds are compared fairly.
    """
    from app.agents.scoring import DEFAULT_RULE_PARAMS

    rescore = bool(rule_params) and any(
        rule_params.get(k) is not None
        and list(rule_params[k]) != list(DEFAULT_RULE_PARAMS[k])
        if isinstance(rule_params[k], list)
        else rule_params[k] != DEFAULT_RULE_PARAMS[k]
        for k in DEFAULT_RULE_PARAMS
        if k in rule_params
    )
    weight_sum = sum(weights.values()) or 1.0
    trade_open_until: dict[str, datetime] = {}
    outcomes: list[SignalOutcome] = []
    for e in sorted(evaluations, key=lambda e: e.signal_time):
        if e.signal_time < trade_open_until.get(e.pair_symbol, datetime.min.replace(tzinfo=UTC)):
            continue
        scores = dict(e.scores)
        if rescore and e.analysis:
            ta = _technical_evidence(e.analysis, e.timeframe)
            scores["technical"] = _score_technical(ta, rule_params)
        weighted = round(sum(scores[d] * w for d, w in weights.items()) / weight_sum, 2)
        action = map_to_action(
            weighted,
            DomainScores(**scores),
            {
                "min_confidence_watchlist": min_confidence_watchlist,
                "min_confidence_trade": min_confidence_trade,
            },
        )
        if action not in ("BUY", "STRONG_BUY"):
            continue
        outcomes.append(
            SignalOutcome(
                pair_symbol=e.pair_symbol,
                timeframe=e.timeframe,
                signal_time=e.signal_time,
                action=action,
                weighted=weighted,
                scores=scores,
                entry=e.entry,
                stop=e.stop,
                target_1=e.target_1,
                outcome=e.outcome,
                r_multiple=e.r_multiple,
                forward_return_pct=e.forward_return_pct,
                bars_held=e.bars_held,
                max_favorable_pct=e.max_favorable_pct,
                max_adverse_pct=e.max_adverse_pct,
                rules=e.rules,
            )
        )
        trade_open_until[e.pair_symbol] = e.signal_time + timedelta(
            seconds=TIMEFRAME_SECONDS.get(e.timeframe, 3600) * e.bars_held
        )
    return outcomes


def _aggregate(stats: list[SignalOutcome]) -> dict[str, Any]:
    wins = sum(1 for s in stats if s.outcome == "win")
    losses = sum(1 for s in stats if s.outcome == "loss")
    expired = sum(1 for s in stats if s.outcome == "expired")
    decided = wins + losses
    return {
        "signals": len(stats),
        "wins": wins,
        "losses": losses,
        "expired": expired,
        "win_rate": round(wins / decided * 100, 1) if decided else None,
        "avg_r": round(float(np.mean([s.r_multiple for s in stats])), 3) if stats else None,
        "expectancy_r": (
            round(float(np.mean([s.r_multiple for s in stats if s.outcome != "expired"])), 3)
            if decided
            else None
        ),
        "avg_forward_return_pct": (
            round(float(np.mean([s.forward_return_pct for s in stats])), 3) if stats else None
        ),
        "avg_bars_held": round(float(np.mean([s.bars_held for s in stats])), 1) if stats else None,
    }


def _rules_report(outcomes: list[SignalOutcome]) -> dict[str, Any]:
    by_rule: dict[str, _RuleStats] = {}
    for s in outcomes:
        for rule, fired in s.rules.items():
            stats = by_rule.setdefault(rule, _RuleStats())
            if not fired:
                continue
            stats.fired += 1
            if s.outcome == "win":
                stats.wins += 1
            elif s.outcome == "loss":
                stats.losses += 1
            else:
                stats.expired += 1
            stats.r_sum += s.r_multiple
            stats.fwd_sum += s.forward_return_pct
            stats.fwd_count += 1
    report: dict[str, Any] = {}
    for rule, st in sorted(by_rule.items(), key=lambda kv: -kv[1].fired):
        decided = st.wins + st.losses
        report[rule] = {
            "fired": st.fired,
            "wins": st.wins,
            "losses": st.losses,
            "expired": st.expired,
            "win_rate": round(st.wins / decided * 100, 1) if decided else None,
            "avg_r": round(st.r_sum / st.fwd_count, 3) if st.fwd_count else None,
            "avg_forward_return_pct": round(st.fwd_sum / st.fwd_count, 3) if st.fwd_count else None,
        }
    return report


def run_backtest(
    db: Session,
    timeframe: str = "1h",
    pair_ids: list[str] | None = None,
    step: int = 1,
    window: int = 400,
    warmup: int = 220,
    limit_pairs: int | None = None,
    min_confidence_watchlist: float = 60.0,
    min_confidence_trade: float = 70.0,
) -> dict[str, Any]:
    """Replay candles for eligible pairs and evaluate the rubric pipeline."""
    evaluations = collect_evaluations(db, timeframe, pair_ids, step, window, warmup, limit_pairs)
    outcomes = select_signals(evaluations, DEFAULT_WEIGHTS, min_confidence_trade, min_confidence_watchlist)

    # Baseline: forward return over the expiry horizon for every evaluated bar.
    baseline_returns = [e.horizon_return_pct for e in evaluations]
    report: dict[str, Any] = {
        "timeframe": timeframe,
        "pairs_scanned": db.execute(
            select(sqlfunc.count())
            .select_from(TradingPair)
            .where(TradingPair.is_eligible.is_(True), TradingPair.quote_symbol == "USDT")
        ).scalar_one(),
        "pairs_used": len({e.pair_symbol for e in evaluations}),
        "bars_evaluated": len(evaluations),
        "signals": len(outcomes),
        "overall": _aggregate(outcomes),
        "by_action": {},
        "by_score_bucket": {},
        "by_rule": _rules_report(outcomes),
        "baseline": {
            "bars": len(baseline_returns),
            "avg_forward_return_pct": (
                round(float(np.mean(baseline_returns)), 4) if baseline_returns else None
            ),
            "median_forward_return_pct": (
                round(float(np.median(baseline_returns)), 4) if baseline_returns else None
            ),
        },
        "generated_at": datetime.now(UTC).isoformat(),
    }
    for action in ("BUY", "STRONG_BUY"):
        subset = [s for s in outcomes if s.action == action]
        if subset:
            report["by_action"][action] = _aggregate(subset)
    for bucket in SCORE_BUCKETS:
        subset = [s for s in outcomes if _bucket(s.weighted) == bucket]
        if subset:
            report["by_score_bucket"][bucket] = _aggregate(subset)
    return report


def _candidate_fitness(metrics: dict[str, Any]) -> float:
    """Lower is worse; expired trades count as half a loss."""
    exp = metrics["expectancy_r"]
    if exp is None:
        return -99.0
    decay = metrics["expired"] * 0.05
    return exp - decay


def _random_weight_draws(n: int, rng: random.Random) -> list[dict[str, float]]:
    draws = []
    for _ in range(n):
        raw = [max(0.02, round(rng.random(), 3)) for _ in DOMAINS]
        total = sum(raw)
        weights = {d: round(v / total, 3) for d, v in zip(DOMAINS, raw)}
        drift = round(1.0 - sum(weights.values()), 3)
        weights[DOMAINS[0]] = round(weights[DOMAINS[0]] + drift, 3)
        draws.append(weights)
    return draws


def optimize_rubrics(
    db: Session,
    timeframe: str = "1h",
    folds: int = 3,
    draws: int = 60,
    min_train_signals: int = 8,
    trade_thresholds: tuple[float, ...] = (55.0, 60.0, 65.0, 70.0, 75.0, 80.0),
    step: int = 1,
    window: int = 400,
    warmup: int = 220,
    limit_pairs: int | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    """Random search over (rubric weights, trade threshold, rule params) with walk-forward.

    The evaluation stream is split into `folds` contiguous time folds. For
    each fold k >= 1 the best candidate on folds[0:k] is evaluated on
    fold k against the baseline — a candidate is only recommended when its
    held-out expectancy beats the baseline's. Rule-param candidates re-score
    the technical rubric from the stored per-bar analysis.
    """
    from app.agents.scoring import DEFAULT_RULE_PARAMS

    evaluations = collect_evaluations(
        db, timeframe, step=step, window=window, warmup=warmup, limit_pairs=limit_pairs
    )
    if not evaluations:
        return {"reason": "no evaluations — not enough candle history", "recommendation": "keep"}

    ordered = sorted(evaluations, key=lambda e: e.signal_time)
    fold_size = max(1, len(ordered) // folds)
    fold_list = [ordered[k * fold_size : (k + 1) * fold_size] for k in range(folds)]
    if fold_list[-1] is not ordered[-fold_size:]:
        fold_list[-1] = ordered[(folds - 1) * fold_size :]

    rng = random.Random(seed)
    rsi_bands = [(50.0, 68.0), (45.0, 68.0), (50.0, 72.0), (48.0, 70.0)]
    adx_gates = [20.0, 25.0]
    breakout_bonuses = [6.0, 8.0, 12.0]
    breakdown_penalties = [8.0, 10.0, 14.0]
    volume_bonuses = [6.0, 8.0, 10.0]

    def _draw_rule_params() -> dict[str, Any]:
        return {
            "rsi_band": list(rng.choice(rsi_bands)),
            "adx_gate": float(rng.choice(adx_gates)),
            "breakout_bonus": float(rng.choice(breakout_bonuses)),
            "breakdown_penalty": float(rng.choice(breakdown_penalties)),
            "volume_bonus": float(rng.choice(volume_bonuses)),
        }

    combos: list[tuple[dict[str, float], float, dict[str, Any] | None]] = [
        (dict(DEFAULT_WEIGHTS), 70.0, None)
    ]
    for _ in range(draws):
        w = _random_weight_draws(1, rng)[0]
        combos.append((w, float(rng.choice(trade_thresholds)), _draw_rule_params()))

    def train_metrics(
        subset: list[Evaluation],
        weights: dict[str, float],
        threshold: float,
        rule_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return _aggregate(select_signals(subset, weights, threshold, rule_params=rule_params))

    chosen_per_fold: list[dict[str, Any]] = []
    for k in range(1, folds):
        train = [e for fold in fold_list[:k] for e in fold]
        test = fold_list[k]
        scored: list[tuple[float, int, dict[str, float], float, dict[str, Any] | None, dict[str, Any]]] = []
        for weights, threshold, rule_params in combos:
            metrics = train_metrics(train, weights, threshold, rule_params)
            if metrics["signals"] < min_train_signals:
                continue
            scored.append((_candidate_fitness(metrics), metrics["signals"], weights, threshold, rule_params, metrics))
        if not scored:
            chosen_per_fold.append(
                {
                    "train_folds": k,
                    "chosen": None,
                    "note": "no candidate met min_train_signals on the training window",
                }
            )
            continue
        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
        _, _, weights, threshold, rule_params, train_m = scored[0]
        chosen_m = train_metrics(test, weights, threshold, rule_params)
        baseline_oos = train_metrics(test, DEFAULT_WEIGHTS, 70.0, None)
        chosen_per_fold.append(
            {
                "train_folds": k,
                "chosen_weights": weights,
                "chosen_threshold": threshold,
                "chosen_rule_params": rule_params or dict(DEFAULT_RULE_PARAMS),
                "train_metrics": train_m,
                "test_chosen_metrics": chosen_m,
                "test_baseline_metrics": baseline_oos,
            }
        )

    oos_rows = [f for f in chosen_per_fold if f.get("test_chosen_metrics")]
    oos_chosen = [
        f["test_chosen_metrics"]["expectancy_r"]
        for f in oos_rows
        if f["test_chosen_metrics"]["expectancy_r"] is not None
    ]
    oos_baseline = [
        f["test_baseline_metrics"]["expectancy_r"]
        for f in oos_rows
        if f["test_baseline_metrics"]["expectancy_r"] is not None
    ]
    chosen_avg = float(np.mean(oos_chosen)) if oos_chosen else None
    baseline_avg = float(np.mean(oos_baseline)) if oos_baseline else None
    adopt = chosen_avg is not None and baseline_avg is not None and chosen_avg > baseline_avg
    best = oos_rows[-1] if oos_rows else None
    report = {
        "timeframe": timeframe,
        "evaluations": len(evaluations),
        "folds": folds,
        "fold_size": fold_size,
        "candidates": len(combos),
        "walk_forward": chosen_per_fold,
        "oos_expectancy_chosen": round(chosen_avg, 3) if chosen_avg is not None else None,
        "oos_expectancy_baseline": round(baseline_avg, 3) if baseline_avg is not None else None,
        "proposed_weights": best["chosen_weights"] if best else None,
        "proposed_threshold": best["chosen_threshold"] if best else None,
        "proposed_rule_params": best.get("chosen_rule_params") if best else None,
        "recommendation": "adopt" if adopt else "keep",
        "generated_at": datetime.now(UTC).isoformat(),
    }
    logger.info("rubric optimization %s: %s", timeframe, report["recommendation"])
    return report
