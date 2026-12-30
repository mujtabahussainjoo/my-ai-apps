import pytest
from decimal import Decimal

from app.agents import scoring
from app.agents.schemas import DomainScores


class TestDomainScoring:
    def test_technical_bullish_evidence_scores_high(self):
        ta = {
            "status": "ok",
            "trend_alignment": {"uptrend_count": 3, "downtrend_count": 0, "range_count": 1},
            "timeframes": {
                "4h": {
                    "analysis": {
                        "rsi_14": 58.0,
                        "macd_hist": 12.0,
                        "macd_cross_up": True,
                        "volume_confirmed": True,
                        "breakout": True,
                        "adx_14": 28.0,
                        "ema_stack_bullish": True,
                        "oversold": False,
                        "overbought": False,
                    }
                }
            },
        }
        score = scoring._score_technical(ta)
        assert score >= 70

    def test_technical_bearish_evidence_scores_low(self):
        ta = {
            "status": "ok",
            "trend_alignment": {"uptrend_count": 0, "downtrend_count": 3, "range_count": 1},
            "timeframes": {
                "4h": {
                    "analysis": {
                        "rsi_14": 25.0,
                        "macd_hist": -5.0,
                        "macd_cross_down": True,
                        "breakdown": True,
                        "ema_stack_bearish": True,
                    }
                }
            },
        }
        score = scoring._score_technical(ta)
        assert score <= 35

    def test_technical_insufficient_neutral(self):
        assert scoring._score_technical({"status": "insufficient_data"}) == 50.0

    def test_technical_primary_timeframe_respected(self):
        # Without primary_timeframe the 4h analysis is used (backwards compat).
        base = {
            "status": "ok",
            "trend_alignment": {"uptrend_count": 1, "downtrend_count": 0, "range_count": 0},
            "timeframes": {
                "1d": {"analysis": {"rsi_14": 25.0, "macd_hist": -5.0, "breakdown": True}},
                "4h": {"analysis": {"rsi_14": 58.0, "macd_hist": 5.0, "adx_14": 30.0}},
            },
        }
        assert scoring._score_technical(base) == scoring._score_technical(base)
        legacy = scoring._score_technical(base)
        # 4h analysis is bullish (rsi 58, macd +5, adx 30) -> positive tilt.
        assert legacy > 50
        # With primary_timeframe=1d the bearish 1d analysis drives the score.
        explicit = dict(base, primary_timeframe="1d")
        assert scoring._score_technical(explicit) < legacy

    def test_fundamental_strong(self):
        fa = {
            "status": "ok",
            "market_cap_rank": 5,
            "unlock_pressure": "low",
            "fdv_to_mcap": 1.1,
            "tvl_to_mcap": 0.4,
            "github_commits_30d": 80,
        }
        assert scoring._score_fundamental(fa) >= 80

    def test_fundamental_high_unlock_pressure(self):
        fa = {
            "status": "ok",
            "market_cap_rank": 120,
            "unlock_pressure": "high",
            "fdv_to_mcap": 4.0,
        }
        assert scoring._score_fundamental(fa) <= 45

    def test_fundamental_no_data_neutral(self):
        assert scoring._score_fundamental({"status": "no_data"}) == 50.0

    def test_chart_bullish_structure(self):
        analysis = {
            "higher_highs": True,
            "higher_lows": True,
            "breakout": True,
            "consolidation": False,
            "bb_position": 0.2,
            "trend": "uptrend",
        }
        assert scoring._score_chart(analysis) >= 80

    def test_chart_bearish_structure(self):
        analysis = {
            "higher_highs": False,
            "higher_lows": False,
            "breakdown": True,
            "trend": "downtrend",
        }
        assert scoring._score_chart(analysis) <= 30

    def test_sentiment_extreme_fear_contrarian(self):
        se = {
            "status": "ok",
            "coin": "BTC",
            "fear_and_greed": {"value": 15, "classification": "Extreme Fear"},
            "news": {"total": 0},
            "trending": [],
        }
        assert scoring._score_sentiment(se) >= 65

    def test_sentiment_extreme_greed(self):
        se = {
            "status": "ok",
            "coin": "BTC",
            "fear_and_greed": {"value": 90, "classification": "Extreme Greed"},
            "news": {"total": 0},
            "trending": [],
        }
        assert scoring._score_sentiment(se) <= 45

    def test_sentiment_negative_news(self):
        se = {
            "status": "ok",
            "coin": "XYZ",
            "fear_and_greed": {"value": 50, "classification": "Neutral"},
            "news": {"total": 5, "positive_count": 0, "negative_count": 6, "manipulation_suspected": True},
            "trending": [],
        }
        assert scoring._score_sentiment(se) <= 40

    def test_liquidity_scores(self):
        assert scoring._score_liquidity({"liquidity_score": 100, "spread_bps": 2, "volume_24h_usd": 1e9}) >= 90
        assert scoring._score_liquidity({"liquidity_score": 5, "spread_bps": 150, "volume_24h_usd": 5e5}) <= 35


class TestDecisionEngine:
    def test_weighted_total_uses_weights(self):
        scores = DomainScores(technical=80, fundamental=60, chart=70, sentiment=50, liquidity=90)
        total = scoring.weighted_total(scores)
        expected = 80 * 0.35 + 60 * 0.25 + 70 * 0.15 + 50 * 0.10 + 90 * 0.15
        assert total == pytest.approx(expected, abs=0.01)

    def test_action_mapping_thresholds(self):
        thresholds = {"min_confidence_watchlist": 60, "min_confidence_trade": 70}
        strong = DomainScores(technical=75, fundamental=70, chart=70, sentiment=60, liquidity=70)
        assert scoring.map_to_action(85, strong, thresholds) == "STRONG_BUY"
        assert scoring.map_to_action(72, strong, thresholds) == "BUY"
        assert scoring.map_to_action(65, strong, thresholds) == "WAIT"
        assert scoring.map_to_action(45, strong, thresholds) == "AVOID"

    def test_strong_buy_requires_technical_and_liquidity(self):
        thresholds = {"min_confidence_watchlist": 60, "min_confidence_trade": 70}
        weak_technical = DomainScores(technical=50, fundamental=95, chart=90, sentiment=90, liquidity=95)
        assert scoring.map_to_action(85, weak_technical, thresholds) == "BUY"
        weak_liquidity = DomainScores(technical=75, fundamental=95, chart=90, sentiment=90, liquidity=40)
        assert scoring.map_to_action(85, weak_liquidity, thresholds) == "BUY"

    def test_bearish_gate_caps_action(self):
        thresholds = {"min_confidence_watchlist": 60, "min_confidence_trade": 70}
        strong = DomainScores(technical=75, fundamental=70, chart=70, sentiment=60, liquidity=70)
        assert scoring.map_to_action(85, strong, thresholds, gate="bearish") == "AVOID"

    def test_holding_position_exit_rule(self):
        thresholds = {"min_confidence_watchlist": 60, "min_confidence_trade": 70}
        strong = DomainScores(technical=75, fundamental=70, chart=70, sentiment=60, liquidity=70)
        assert scoring.map_to_action(40, strong, thresholds, holding_position=True) == "EXIT"
        assert scoring.map_to_action(55, strong, thresholds, holding_position=True) == "HOLD"

    def test_llm_gate_requires_two_reliable_bearish(self):
        assert scoring.llm_gate(["bearish", "bearish", "neutral"]) == "bearish"
        assert scoring.llm_gate(["bearish", "neutral", "neutral"]) == "none"

    def test_confidence_blends_evidence_quality(self):
        c = scoring.confidence_score(70.0, 100.0)
        assert c == pytest.approx(70 * 0.8 + 100 * 0.2)
        c_low_quality = scoring.confidence_score(70.0, 40.0)
        assert c_low_quality < c

    def test_calibration_needs_sample(self):
        assert scoring.calibration_bonus({"win_rate": 0.9, "count": 5}) == 0.0
        bonus = scoring.calibration_bonus({"win_rate": 0.6, "count": 30})
        assert bonus == pytest.approx(2.0)

    def test_confidence_never_exceeds_100(self):
        assert scoring.confidence_score(99.0, 100.0, {"win_rate": 0.9, "count": 100}) <= 100.0
