from __future__ import annotations

from typing import Any

from app.agents.schemas import DecisionAction, DomainScores

DEFAULT_WEIGHTS = {
    "technical": 0.35,
    "fundamental": 0.25,
    "chart": 0.15,
    "sentiment": 0.10,
    "liquidity": 0.15,
}

DEFAULT_RULE_PARAMS = {
    "rsi_band": [50.0, 68.0],
    "adx_gate": 25.0,
    "breakout_bonus": 8.0,
    "breakdown_penalty": 10.0,
    "volume_bonus": 8.0,
}


def merge_rule_params(params: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_RULE_PARAMS)
    if params:
        for key in DEFAULT_RULE_PARAMS:
            if key in params:
                merged[key] = params[key]
    return merged


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _score_technical(ta: dict[str, Any], rule_params: dict[str, Any] | None = None) -> float:
    if ta.get("status") == "insufficient_data":
        return 50.0
    rp = merge_rule_params(rule_params)
    score = 40.0
    alignment = ta.get("trend_alignment", {})
    tf = ta.get("timeframes", {})
    uptrend_count = alignment.get("uptrend_count", 0)
    downtrend_count = alignment.get("downtrend_count", 0)
    range_count = alignment.get("range_count", 0)
    total = uptrend_count + downtrend_count + range_count or 1
    if uptrend_count / total >= 0.5:
        score += 20
    elif downtrend_count / total >= 0.5:
        score -= 20
    primary = (
        tf.get(str(ta.get("primary_timeframe") or "4h"))
        or tf.get("4h")
        or tf.get("1h")
        or {}
    ).get("analysis", {})
    rsi = primary.get("rsi_14")
    if isinstance(rsi, (int, float)):
        band_low, band_high = rp["rsi_band"]
        if band_low <= rsi <= band_high:
            score += 10
        elif 40 <= rsi < band_low:
            score += 4
        elif rsi > 78:
            score -= 8
        elif rsi < 25:
            score += 6
        else:
            score -= 2
    macd_hist = primary.get("macd_hist")
    if isinstance(macd_hist, (int, float)):
        score += 5 if macd_hist > 0 else -5
    if primary.get("macd_cross_up"):
        score += 5
    if primary.get("macd_cross_down"):
        score -= 5
    if primary.get("volume_confirmed"):
        score += float(rp["volume_bonus"])
    if primary.get("breakout"):
        score += float(rp["breakout_bonus"])
    if primary.get("breakdown"):
        score -= float(rp["breakdown_penalty"])
    adx = primary.get("adx_14")
    if isinstance(adx, (int, float)):
        if adx >= float(rp["adx_gate"]):
            score += 6
        elif adx < 15:
            score -= 4
    if primary.get("ema_stack_bullish"):
        score += 6
    if primary.get("ema_stack_bearish"):
        score -= 6
    if primary.get("oversold"):
        score += 3
    if primary.get("overbought"):
        score -= 5
    return _clamp(score)


def _score_fundamental(fa: dict[str, Any]) -> float:
    if fa.get("status") != "ok":
        return 50.0
    score = 50.0
    rank = fa.get("market_cap_rank")
    if isinstance(rank, int):
        if rank <= 10:
            score += 12
        elif rank <= 30:
            score += 8
        elif rank <= 75:
            score += 3
        else:
            score -= 5
    unlock = fa.get("unlock_pressure")
    if unlock == "low":
        score += 12
    elif unlock == "medium":
        score -= 4
    elif unlock == "high":
        score -= 14
    fdv_ratio = fa.get("fdv_to_mcap")
    if isinstance(fdv_ratio, (int, float)):
        if fdv_ratio <= 1.2:
            score += 8
        elif fdv_ratio >= 3.0:
            score -= 10
    tvl_ratio = fa.get("tvl_to_mcap")
    if isinstance(tvl_ratio, (int, float)):
        if tvl_ratio >= 0.3:
            score += 10
        elif tvl_ratio >= 0.1:
            score += 5
    elif tvl_ratio is None:
        score += 0
    commits = fa.get("github_commits_30d")
    if isinstance(commits, (int, float)):
        if commits >= 50:
            score += 8
        elif commits >= 10:
            score += 4
        elif commits == 0:
            score -= 4
    return _clamp(score)


def _score_chart(analysis: dict[str, Any]) -> float:
    score = 45.0
    if analysis.get("higher_highs") and analysis.get("higher_lows"):
        score += 22
    elif analysis.get("higher_lows"):
        score += 10
    if analysis.get("higher_highs") is False and analysis.get("higher_lows") is False:
        score -= 12
    breakout = analysis.get("breakout")
    breakdown = analysis.get("breakdown")
    if breakout:
        score += 18
    if breakdown:
        score -= 15
    if analysis.get("consolidation"):
        score += 10
    bb = analysis.get("bb_position")
    if isinstance(bb, (int, float)):
        if bb <= 0.25:
            score += 6
        elif bb >= 0.95:
            score -= 4
    trend = analysis.get("trend")
    if trend == "uptrend":
        score += 10
    elif trend == "downtrend":
        score -= 10
    return _clamp(score)


def _score_sentiment(se: dict[str, Any]) -> float:
    if se.get("status") != "ok":
        return 50.0
    score = 50.0
    fng = se.get("fear_and_greed")
    if isinstance(fng, dict):
        value = fng.get("value")
        classification = str(fng.get("classification", "")).lower()
        if isinstance(value, (int, float)):
            if value <= 20:
                score += 15
            elif value <= 35:
                score += 8
            elif value >= 80:
                score -= 12
            elif value >= 65:
                score -= 6
        if "extreme fear" in classification:
            score += 5
        if "extreme greed" in classification:
            score -= 5
    news = se.get("news") or {}
    positive = news.get("positive_count", 0)
    negative = news.get("negative_count", 0)
    total = news.get("total", 0)
    if total:
        balance = (positive - negative) / max(total, 1)
        score += _clamp(balance * 25, -15, 15)
        if news.get("manipulation_suspected"):
            score -= 8
            score = _clamp(score)
    trending = se.get("trending")
    if isinstance(trending, list):
        coin_symbol = str(se.get("coin", "")).upper()
        if coin_symbol in [str(t).upper() for t in trending[:15]]:
            score += 3
    return _clamp(score)


def _score_liquidity(liq: dict[str, Any]) -> float:
    score = 50.0
    ls = liq.get("liquidity_score")
    if isinstance(ls, (int, float)):
        score = _clamp(0.5 * ls + 25)
    spread = liq.get("spread_bps")
    if isinstance(spread, (int, float)):
        if spread <= 5:
            score += 15
        elif spread <= 20:
            score += 8
        elif spread >= 100:
            score -= 15
    volume = liq.get("volume_24h_usd")
    if isinstance(volume, (int, float)):
        if volume >= 5e8:
            score += 15
        elif volume >= 1e8:
            score += 10
        elif volume >= 1e7:
            score += 3
        elif volume < 1e6:
            score -= 15
    rel_volume = liq.get("rel_volume")
    if isinstance(rel_volume, (int, float)) and rel_volume >= 1.5:
        score += 5
    return _clamp(score)


def compute_domain_scores(evidence: dict[str, Any], rule_params: dict[str, Any] | None = None) -> DomainScores:
    return DomainScores(
        technical=_score_technical(evidence.get("technical", {}), rule_params),
        fundamental=_score_fundamental(evidence.get("fundamental", {})),
        chart=_score_chart(evidence.get("chart", {})),
        sentiment=_score_sentiment(evidence.get("sentiment", {})),
        liquidity=_score_liquidity(evidence.get("liquidity", {})),
    )


def weighted_total(scores: DomainScores, weights: dict[str, float] | None = None) -> float:
    weights = weights or DEFAULT_WEIGHTS
    total = sum(getattr(scores, domain) * weight for domain, weight in weights.items())
    weight_sum = sum(weights.values())
    return round(total / weight_sum, 2)


def evidence_quality(evidence: dict[str, Any]) -> float:
    checks = {
        "technical": evidence.get("technical", {}).get("timeframes", {}).get("4h", {}).get("status") == "ok"
        or evidence.get("technical", {}).get("timeframes", {}).get("1h", {}).get("status") == "ok",
        "fundamental": evidence.get("fundamental", {}).get("status") == "ok",
        "chart": bool(evidence.get("chart")),
        "sentiment": evidence.get("sentiment", {}).get("status") == "ok",
        "liquidity": bool(evidence.get("liquidity")),
    }
    return round(100.0 * sum(1 for v in checks.values() if v) / len(checks), 1)


def calibration_bonus(past_performance: dict[str, Any] | None) -> float:
    if not past_performance:
        return 0.0
    win_rate = past_performance.get("win_rate")
    sample = past_performance.get("count", 0)
    if win_rate is None or sample < 10:
        return 0.0
    bonus = (win_rate - 0.5) * 20
    return round(_clamp(bonus, -10, 10), 1)


def confidence_score(
    weighted: float, evidence_quality_value: float, past_performance: dict[str, Any] | None = None
) -> float:
    base = weighted * 0.8 + evidence_quality_value * 0.2
    bonus = calibration_bonus(past_performance)
    return round(_clamp(base + bonus), 1)


def map_to_action(
    weighted: float,
    scores: DomainScores,
    thresholds: dict[str, float],
    gate: str = "none",
    holding_position: bool = False,
) -> DecisionAction:
    watch = thresholds.get("min_confidence_watchlist", 60)
    trade = thresholds.get("min_confidence_trade", 70)
    strong = trade + 10

    if gate == "bearish":
        weighted = min(weighted, watch - 5)
    if holding_position:
        if weighted < watch - 10:
            return "EXIT"
        if weighted < watch:
            return "HOLD"
    if weighted >= strong and scores.technical >= 65 and scores.liquidity >= 55:
        return "STRONG_BUY"
    if weighted >= trade:
        return "BUY"
    if weighted >= watch:
        return "WAIT"
    return "AVOID"


def llm_gate(verdicts: list[str]) -> str:
    reliable_bearish = [v for v in verdicts if v == "bearish"]
    if len(reliable_bearish) >= 2:
        return "bearish"
    return "none"
