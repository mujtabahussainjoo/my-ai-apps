from decimal import Decimal

import pytest

from app.agents import risk as risk_agent
from app.agents import validation as validation_agent
from app.core.security import hash_password
from app.db.models import Account, User


@pytest.fixture
def demo_account(db, clean_market_tables):
    user = User(email=f"risk-{__import__('uuid').uuid4().hex[:8]}@example.com", password_hash=hash_password("SuperSecret123"))
    db.add(user)
    db.flush()
    account = Account(
        user_id=user.id,
        account_type="demo",
        base_currency="USDT",
        initial_balance=Decimal("10000"),
        current_balance=Decimal("10000"),
    )
    db.add(account)
    db.flush()
    return account


class TestRiskPlan:
    def test_basic_long_plan(self, db, demo_account):
        plan = risk_agent.plan_position(
            db,
            demo_account,
            "BTC/USDT",
            entry_price=Decimal("100"),
            atr_value=Decimal("2"),
            support_level=None,
            quote_volume_24h=Decimal("1000000000"),
            action="BUY",
        )
        assert plan.stop_loss == pytest.approx(Decimal("97"), abs=Decimal("0.01"))
        assert plan.target_1 == pytest.approx(Decimal("104.5"), abs=Decimal("0.01"))
        assert plan.target_2 == pytest.approx(Decimal("107.5"), abs=Decimal("0.01"))
        assert plan.risk_reward_ratio == pytest.approx(Decimal("1.5"), abs=Decimal("0.01"))
        assert plan.risk_amount_quote == pytest.approx(Decimal("50"), abs=Decimal("1"))
        assert not plan.rejected_reasons

    def test_support_tightens_stop(self, db, demo_account):
        base = risk_agent.plan_position(
            db, demo_account, "BTC/USDT", Decimal("100"), Decimal("5"), None, Decimal("1e9"), "BUY"
        )
        with_support = risk_agent.plan_position(
            db, demo_account, "BTC/USDT", Decimal("100"), Decimal("5"), Decimal("98"), Decimal("1e9"), "BUY"
        )
        assert with_support.stop_loss <= base.stop_loss

    def test_risk_reward_below_minimum_rejected(self, db, demo_account):
        from app.agents.risk import get_risk_settings

        settings_row = get_risk_settings(db, demo_account.user_id)
        settings_row.min_risk_reward_ratio = Decimal("2.5")
        db.flush()
        plan = risk_agent.plan_position(
            db, demo_account, "BTC/USDT", Decimal("100"), Decimal("0.1"), None, Decimal("1e9"), "BUY"
        )
        assert any("risk/reward" in r for r in plan.rejected_reasons)

    def test_low_volume_rejected(self, db, demo_account):
        plan = risk_agent.plan_position(
            db, demo_account, "BTC/USDT", Decimal("100"), Decimal("2"), None, Decimal("1000"), "BUY"
        )
        assert any("liquidity insufficient" in r for r in plan.rejected_reasons)

    def test_non_buy_action_skipped(self, db, demo_account):
        plan = risk_agent.plan_position(
            db, demo_account, "BTC/USDT", Decimal("100"), Decimal("2"), None, None, "WAIT"
        )
        assert plan.position_size_quote == 0
        assert plan.rejected_reasons == []

    def test_no_account_uses_settings_defaults(self, db, clean_market_tables):
        plan = risk_agent.plan_position(
            db, None, "BTC/USDT", Decimal("100"), Decimal("2"), None, Decimal("1e9"), "BUY"
        )
        assert plan.risk_amount_quote == pytest.approx(Decimal("50"), abs=Decimal("1"))
        assert not plan.rejected_reasons

    def test_position_size_limits_risk_to_half_pct(self, db, demo_account):
        plan = risk_agent.plan_position(
            db, demo_account, "BTC/USDT", Decimal("100"), Decimal("2"), None, Decimal("1e9"), "BUY"
        )
        stop_distance = plan.entry_price - plan.stop_loss
        actual_risk = stop_distance * plan.position_size_base
        assert actual_risk <= plan.risk_amount_quote * Decimal("1.01")

    def test_open_risk_cap_enforced(self, db, demo_account):
        from uuid import uuid4

        from app.db.models import DemoPosition, TradingPair

        pair = TradingPair(
            exchange_id="binance", symbol=f"T{uuid4().hex[:6]}/USDT", base_symbol="T", quote_symbol="USDT"
        )
        db.add(pair)
        db.flush()
        for _ in range(4):
            db.add(
                DemoPosition(
                    account_id=demo_account.id,
                    trading_pair_id=pair.id,
                    symbol=pair.symbol,
                    status="open",
                    quantity_base=Decimal("33.33"),
                    avg_entry_price=Decimal("100"),
                    stop_loss=Decimal("97"),
                )
            )
        db.flush()
        plan = risk_agent.plan_position(
            db, demo_account, "Y/USDT", Decimal("100"), Decimal("2"), None, Decimal("1e9"), "BUY"
        )
        assert any("exceed max" in r for r in plan.rejected_reasons)


class TestValidation:
    def _evidence(self):
        return {
            "technical": {"timeframes": {"4h": {"status": "ok"}}},
            "liquidity": {"volume_24h_usd": 1e8},
            "market": {"price": 100.0},
            "scores": {"technical": 65},
        }

    def test_valid_buy_passes(self):
        result = validation_agent.validate_trade(
            evidence=self._evidence(),
            action="BUY",
            entry_price=Decimal("100"),
            stop_loss=Decimal("97"),
            target_1=Decimal("104.5"),
            target_2=Decimal("107.5"),
            risk_reward_ratio=Decimal("1.5"),
            position_size_quote=Decimal("2000"),
            timeframe="4h",
            min_risk_reward=Decimal("1.5"),
            min_notional=Decimal("5"),
        )
        assert result.passed

    def test_stop_above_entry_fails(self):
        result = validation_agent.validate_trade(
            evidence=self._evidence(),
            action="BUY",
            entry_price=Decimal("100"),
            stop_loss=Decimal("103"),
            target_1=Decimal("110"),
            target_2=None,
            risk_reward_ratio=Decimal("2"),
            position_size_quote=Decimal("1000"),
            timeframe="4h",
            min_risk_reward=Decimal("1.5"),
            min_notional=Decimal("5"),
        )
        assert not result.passed
        assert any("below entry" in f for f in result.failures)

    def test_missing_data_fails(self):
        result = validation_agent.validate_trade(
            evidence={},
            action="BUY",
            entry_price=None,
            stop_loss=None,
            target_1=None,
            target_2=None,
            risk_reward_ratio=None,
            position_size_quote=None,
            timeframe="4h",
            min_risk_reward=Decimal("1.5"),
            min_notional=Decimal("5"),
        )
        assert not result.passed

    def test_entry_drift_fails(self):
        evidence = self._evidence()
        evidence["market"]["price"] = 100.0
        result = validation_agent.validate_trade(
            evidence=evidence,
            action="BUY",
            entry_price=Decimal("110"),
            stop_loss=Decimal("105"),
            target_1=Decimal("120"),
            target_2=None,
            risk_reward_ratio=Decimal("2"),
            position_size_quote=Decimal("1000"),
            timeframe="4h",
            min_risk_reward=Decimal("1.5"),
            min_notional=Decimal("5"),
        )
        assert not result.passed
        assert any("drifted" in f for f in result.failures)

    def test_low_rr_fails(self):
        result = validation_agent.validate_trade(
            evidence=self._evidence(),
            action="BUY",
            entry_price=Decimal("100"),
            stop_loss=Decimal("97"),
            target_1=Decimal("101"),
            target_2=None,
            risk_reward_ratio=Decimal("0.33"),
            position_size_quote=Decimal("1000"),
            timeframe="4h",
            min_risk_reward=Decimal("1.5"),
            min_notional=Decimal("5"),
        )
        assert not result.passed

    def test_wait_action_with_missing_sl_only_warns(self):
        result = validation_agent.validate_trade(
            evidence=self._evidence(),
            action="WAIT",
            entry_price=None,
            stop_loss=None,
            target_1=None,
            target_2=None,
            risk_reward_ratio=None,
            position_size_quote=None,
            timeframe="4h",
            min_risk_reward=Decimal("1.5"),
            min_notional=Decimal("5"),
        )
        assert result.passed
