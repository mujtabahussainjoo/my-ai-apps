from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core.security import hash_password
from app.db.models import (
    Account,
    Cryptocurrency,
    DemoPosition,
    DemoTrade,
    ExitReason,
    OrderSide,
    RecommendationAction,
    RecommendationStatus,
    RubricProfile,
    StrategyOptimization,
    TradeRecommendation,
    TradingPair,
    User,
)
from app.services import agent_runtime
from app.services.backtest import Evaluation, select_signals


@pytest.fixture
def account(db, clean_market_tables):
    user = User(email=f"evo-{__import__('uuid').uuid4().hex[:8]}@example.com", password_hash=hash_password("SuperSecret123"))
    db.add(user)
    db.flush()
    account = Account(user_id=user.id, account_type="demo", base_currency="USDT", initial_balance=Decimal("10000"), current_balance=Decimal("10000"), auto_trade=True)
    db.add(account)
    db.flush()
    return account


def _evaluation(technical=76.0, chart=90.0, liquidity=90.0, breakout=True, volume=True, trend="uptrend"):
    return Evaluation(
        pair_symbol="AR/USDT",
        timeframe="4h",
        signal_time=datetime(2026, 12, 1, tzinfo=timezone.utc),
        scores={"technical": technical, "fundamental": 50.0, "chart": chart, "sentiment": 50.0, "liquidity": liquidity},
        rules={},
        entry=100.0,
        stop=95.0,
        target_1=110.0,
        outcome="win",
        r_multiple=2.0,
        forward_return_pct=10.0,
        bars_held=2,
        max_favorable_pct=10.0,
        max_adverse_pct=-1.0,
        analysis={"breakout": breakout, "volume_confirmed": volume, "trend": trend},
    )


class TestRuleParamsRescore:
    def test_rule_params_change_technical_score(self):
        from app.agents.scoring import _score_technical

        ta = {
            "status": "ok",
            "trend_alignment": {"uptrend_count": 1, "downtrend_count": 0, "range_count": 0},
            "timeframes": {"4h": {"status": "ok", "analysis": {"breakout": True, "volume_confirmed": True}}},
        }
        default = _score_technical(ta)
        tuned = _score_technical(ta, {"breakout_bonus": 0.0, "volume_bonus": 0.0})
        assert default == 76.0  # defaults match the historical constants
        assert tuned < default
        assert tuned == pytest.approx(default - 16.0)

    def test_candidate_rule_params_block_signal(self):
        """Breakout bonus removed → technical drops → BUY no longer fires."""
        base = [_evaluation()]
        default_signals = select_signals(base, {"technical": 0.35, "fundamental": 0.25, "chart": 0.15, "sentiment": 0.10, "liquidity": 0.15}, 70.0)
        assert len(default_signals) == 1
        tuned = select_signals(
            base,
            {"technical": 0.35, "fundamental": 0.25, "chart": 0.15, "sentiment": 0.10, "liquidity": 0.15},
            70.0,
            rule_params={"breakout_bonus": 0.0, "volume_bonus": 0.0},
        )
        assert tuned == []


class TestShadowCompare:
    def _rec(self, db, account, action, outcome):
        coin = Cryptocurrency(coingecko_id=f"evo-{__import__('uuid').uuid4().hex[:8]}", symbol="AR", name="Arweave", market_cap_rank=50, is_eligible=True)
        db.add(coin)
        db.flush()
        pair = TradingPair(exchange_id="binance", symbol="AR/USDT", base_symbol="AR", quote_symbol="USDT", is_eligible=True, cryptocurrency_id=coin.id)
        db.add(pair)
        db.flush()
        rec = TradeRecommendation(
            run_id=None,
            cryptocurrency_id=coin.id,
            trading_pair_id=pair.id,
            crypto_name="Arweave",
            pair_symbol="AR/USDT",
            action=action,
            status=RecommendationStatus.expired,
            current_price=Decimal("100"),
            entry_price=Decimal("100"),
            stop_loss=Decimal("95"),
            target_1=Decimal("110"),
            confidence=Decimal("72"),
            timeframe="4h",
            technical_explanation="t",
            fundamental_explanation="t",
            chart_explanation="t",
            sentiment_explanation="t",
            risk_assessment="t",
            scores={"domain": {"technical": 85.0, "fundamental": 85.0, "chart": 85.0, "sentiment": 85.0, "liquidity": 85.0}},
            outcome=outcome,
        )
        db.add(rec)
        db.flush()
        return rec

    def test_blocks_upgrading_a_stopped_out_rec(self, db, account):
        self._rec(db, account, RecommendationAction.wait, "stop_hit")
        db.commit()
        result = agent_runtime.shadow_compare(db, account.user_id, {"technical": 0.35, "fundamental": 0.25, "chart": 0.15, "sentiment": 0.10, "liquidity": 0.15}, 50.0)
        assert result["allowed"] is False
        assert "stopped out" in result["reason"]

    def test_allows_when_no_losers_upgraded(self, db, account):
        self._rec(db, account, RecommendationAction.buy, "target_hit")
        db.commit()
        result = agent_runtime.shadow_compare(db, account.user_id, {"technical": 0.35, "fundamental": 0.25, "chart": 0.15, "sentiment": 0.10, "liquidity": 0.15}, 70.0)
        assert result["allowed"] is True


class TestRubricProfileAdoption:
    def test_adopt_writes_active_profile(self, db, account, monkeypatch):
        from app.services import backtest as backtest_mod

        rule_params = {"rsi_band": [48.0, 70.0], "adx_gate": 20.0, "breakout_bonus": 6.0, "breakdown_penalty": 14.0, "volume_bonus": 6.0}
        report = {
            "recommendation": "adopt",
            "proposed_weights": {"technical": 0.4, "fundamental": 0.2, "chart": 0.15, "sentiment": 0.10, "liquidity": 0.15},
            "proposed_threshold": 70.0,
            "proposed_rule_params": rule_params,
            "oos_expectancy_chosen": 0.5,
            "oos_expectancy_baseline": 0.2,
        }
        monkeypatch.setattr(backtest_mod, "optimize_rubrics", lambda db, **kw: dict(report))

        first = agent_runtime.maybe_adopt_rubric_weights(db, account.user_id)
        assert first["adopted"] is False  # streak 1/2
        second = agent_runtime.maybe_adopt_rubric_weights(db, account.user_id)
        assert second["adopted"] is True

        profile = db.query(RubricProfile).filter(RubricProfile.user_id == account.user_id, RubricProfile.active.is_(True)).one()
        assert profile.rule_params == rule_params

        params = agent_runtime.get_rubric_params(db, account.user_id)
        assert params == rule_params

    def test_adopt_blocked_by_shadow(self, db, account, monkeypatch):
        from app.services import backtest as backtest_mod
        from tests.test_agent_memory import TestRecordTradeLesson  # noqa: F401 (fixture reuse not needed)

        # Seed a labeled WAIT rec that stopped out so the shadow gate rejects upgrades.
        coin = Cryptocurrency(coingecko_id=f"evo2-{__import__('uuid').uuid4().hex[:8]}", symbol="AR", name="Arweave", market_cap_rank=50, is_eligible=True)
        db.add(coin)
        db.flush()
        pair = TradingPair(exchange_id="binance", symbol="AR/USDT", base_symbol="AR", quote_symbol="USDT", is_eligible=True, cryptocurrency_id=coin.id)
        db.add(pair)
        db.flush()
        db.add(TradeRecommendation(
            run_id=None,
            cryptocurrency_id=coin.id,
            trading_pair_id=pair.id,
            crypto_name="Arweave",
            pair_symbol="AR/USDT",
            action=RecommendationAction.wait,
            status=RecommendationStatus.expired,
            current_price=Decimal("100"),
            confidence=Decimal("72"),
            timeframe="4h",
            technical_explanation="t",
            fundamental_explanation="t",
            chart_explanation="t",
            sentiment_explanation="t",
            risk_assessment="t",
            scores={"domain": {"technical": 85.0, "fundamental": 85.0, "chart": 85.0, "sentiment": 85.0, "liquidity": 85.0}},
            outcome="stop_hit",
        ))
        db.commit()

        report = {
            "recommendation": "adopt",
            "proposed_weights": {"technical": 0.4, "fundamental": 0.2, "chart": 0.15, "sentiment": 0.10, "liquidity": 0.15},
            "proposed_threshold": 50.0,  # low threshold upgrades the WAIT rec to STRONG_BUY
            "proposed_rule_params": None,
            "oos_expectancy_chosen": 0.5,
            "oos_expectancy_baseline": 0.2,
        }
        monkeypatch.setattr(backtest_mod, "optimize_rubrics", lambda db, **kw: dict(report))
        # Pre-seed one adopt verdict so the streak gate passes and the shadow gate runs.
        db.add(StrategyOptimization(
            user_id=account.user_id, applied=False, reason="rubric optimizer verdict: adopt",
            proposed_params={"kind": "rubric", "verdict": "adopt", "weights": report["proposed_weights"], "threshold": 50.0, "rule_params": None},
            baseline_metrics={}, candidate_metrics={},
        ))
        db.commit()
        result = agent_runtime.maybe_adopt_rubric_weights(db, account.user_id)
        assert result["adopted"] is False
        assert "stopped out" in result["reason"]
        assert db.query(StrategyOptimization).filter(StrategyOptimization.user_id == account.user_id).count() >= 2


class TestRollback:
    def _adopt(self, db, account, monkeypatch, weights, threshold=70.0, rule_params=None):
        from app.services import backtest as backtest_mod

        report = {
            "recommendation": "adopt",
            "proposed_weights": weights,
            "proposed_threshold": threshold,
            "proposed_rule_params": rule_params,
            "oos_expectancy_chosen": 0.5,
            "oos_expectancy_baseline": 0.2,
        }
        monkeypatch.setattr(backtest_mod, "optimize_rubrics", lambda db, **kw: dict(report))
        agent_runtime.maybe_adopt_rubric_weights(db, account.user_id)
        return agent_runtime.maybe_adopt_rubric_weights(db, account.user_id)

    def test_rollback_restores_previous_weights_and_version(self, db, account, monkeypatch):
        from app.db.models import StrategyWeights

        original = {"technical": 0.30, "fundamental": 0.25, "chart": 0.20, "sentiment": 0.10, "liquidity": 0.15}
        db.add(StrategyWeights(user_id=account.user_id, weights=original, min_confidence_trade=Decimal("65"), version=3))
        db.commit()
        new_weights = {"technical": 0.45, "fundamental": 0.15, "chart": 0.15, "sentiment": 0.10, "liquidity": 0.15}
        self._adopt(db, account, monkeypatch, new_weights, threshold=75.0)

        row = db.query(StrategyWeights).filter(StrategyWeights.user_id == account.user_id).one()
        assert row.weights == new_weights
        assert row.version == 4

        result = agent_runtime.rollback_last_adoption(db, account.user_id)
        assert result["rolled_back"] is True
        db.expire_all()
        row = db.query(StrategyWeights).filter(StrategyWeights.user_id == account.user_id).one()
        assert row.weights == original
        assert row.version == 3
        assert float(row.min_confidence_trade) == 65.0

    def test_rollback_without_prior_state_deletes_row(self, db, account, monkeypatch):
        from app.db.models import StrategyWeights

        self._adopt(db, account, monkeypatch, {"technical": 0.5, "fundamental": 0.1, "chart": 0.1, "sentiment": 0.1, "liquidity": 0.2})
        assert db.query(StrategyWeights).count() == 1
        result = agent_runtime.rollback_last_adoption(db, account.user_id)
        assert result["rolled_back"] is True
        db.expire_all()
        assert db.query(StrategyWeights).count() == 0

    def test_rollback_with_no_adoption_is_noop(self, db, account):
        result = agent_runtime.rollback_last_adoption(db, account.user_id)
        assert result["rolled_back"] is False
        assert "no applied rubric adoption" in result["reason"]


class TestAdoptionHealthReview:
    def _adopt(self, db, account, monkeypatch):
        from app.services import backtest as backtest_mod

        report = {
            "recommendation": "adopt",
            "proposed_weights": {"technical": 0.4, "fundamental": 0.2, "chart": 0.15, "sentiment": 0.1, "liquidity": 0.15},
            "proposed_threshold": 70.0,
            "proposed_rule_params": None,
            "oos_expectancy_chosen": 0.5,
            "oos_expectancy_baseline": 0.2,
        }
        monkeypatch.setattr(backtest_mod, "optimize_rubrics", lambda db, **kw: dict(report))
        agent_runtime.maybe_adopt_rubric_weights(db, account.user_id)
        agent_runtime.maybe_adopt_rubric_weights(db, account.user_id)

    def _seed_trade(self, db, account, pnl, days_ago):
        from app.db.models import TradingPair

        pair = db.query(TradingPair).filter(TradingPair.symbol == "AR/USDT").first()
        if pair is None:
            pair = TradingPair(exchange_id="binance", symbol="AR/USDT", base_symbol="AR", quote_symbol="USDT", is_eligible=True)
            db.add(pair)
            db.flush()
        position = DemoPosition(
            account_id=account.id, trading_pair_id=pair.id, symbol="AR/USDT",
            status="closed", quantity_base=Decimal("0"), avg_entry_price=Decimal("100"),
        )
        db.add(position)
        db.flush()
        from app.db.models import DemoOrder, OrderStatus, OrderType

        order = DemoOrder(
            account_id=account.id, user_id=account.user_id, trading_pair_id=pair.id,
            symbol="AR/USDT", side=OrderSide.buy, order_type=OrderType.market,
            status=OrderStatus.filled, requested_price=Decimal("100"), filled_price=Decimal("100"),
            quantity_base=Decimal("1"), filled_quantity_base=Decimal("1"),
            filled_at=datetime.now(timezone.utc) - timedelta(days=days_ago + 1), taken_by="agent",
        )
        db.add(order)
        db.flush()
        trade = DemoTrade(
            account_id=account.id, position_id=position.id, order_id=order.id,
            symbol="AR/USDT", side=OrderSide.sell, entry_price=Decimal("100"),
            exit_price=Decimal("100"), quantity_base=Decimal("1"),
            gross_pnl=pnl, fees=Decimal("0"), net_pnl=pnl, pnl_pct=pnl,
            exit_reason=ExitReason.stop_loss if pnl < 0 else ExitReason.take_profit,
            opened_at=datetime.now(timezone.utc) - timedelta(days=days_ago + 1),
            closed_at=datetime.now(timezone.utc) - timedelta(days=days_ago),
            taken_by="agent",
        )
        db.add(trade)
        db.commit()
        return trade

    def test_no_trades_since_adoption_is_not_degraded(self, db, account, monkeypatch):
        self._adopt(db, account, monkeypatch)
        result = agent_runtime.review_adoption_health(db, account.user_id)
        assert result["degraded"] is False
        assert "nothing to judge" in result["reason"]

    def test_two_consecutive_degradations_auto_rollback(self, db, account, monkeypatch):
        from app.db.models import StrategyOptimization, StrategyWeights

        # Healthy history before adoption: +8 average
        self._seed_trade(db, account, Decimal("8"), 5)
        self._seed_trade(db, account, Decimal("8"), 4)
        self._adopt(db, account, monkeypatch)
        # Deterioration after adoption: -6 average
        self._seed_trade(db, account, Decimal("-6"), 1)
        self._seed_trade(db, account, Decimal("-6"), 0)

        first = agent_runtime.review_adoption_health(db, account.user_id)
        assert first["degraded"] is True
        assert first.get("auto_rolled_back") is None  # 1st review only records

        second = agent_runtime.review_adoption_health(db, account.user_id)
        assert second["degraded"] is True
        assert second["auto_rolled_back"] is True
        db.expire_all()
        assert db.query(StrategyWeights).filter(StrategyWeights.user_id == account.user_id).count() == 0

    def test_healthy_review_does_not_rollback(self, db, account, monkeypatch):
        from app.db.models import StrategyWeights

        self._seed_trade(db, account, Decimal("8"), 5)
        self._adopt(db, account, monkeypatch)
        self._seed_trade(db, account, Decimal("9"), 0)
        result = agent_runtime.review_adoption_health(db, account.user_id)
        assert result["degraded"] is False
        assert "auto_rolled_back" not in result
        assert db.query(StrategyWeights).count() == 1
