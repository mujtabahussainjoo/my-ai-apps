from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.core.security import hash_password
from app.db.models import (
    Account,
    DemoPosition,
    DemoTrade,
    ExitReason,
    MarketSnapshot,
    TradingPair,
    User,
)
from app.services import agent_runtime, demo_engine


def _setup(db):
    user = User(email=f"a-{__import__('uuid').uuid4().hex[:8]}@example.com", password_hash=hash_password("SuperSecret123"))
    db.add(user)
    db.flush()
    account = Account(user_id=user.id, account_type="demo", base_currency="USDT", initial_balance=Decimal("10000"), current_balance=Decimal("10000"), auto_trade=True)
    db.add(account)
    pair = TradingPair(exchange_id="binance", symbol="AR/USDT", base_symbol="AR", quote_symbol="USDT", is_eligible=True)
    db.add(pair)
    db.flush()
    db.add(MarketSnapshot(trading_pair_id=pair.id, price=Decimal("100"), volume_24h=Decimal("10000000"), snapshot_at=datetime.now(timezone.utc)))
    db.commit()
    return user, account, pair


def _agent_position(db, account, pair, entry=Decimal("100"), sl=Decimal("95")):
    position = DemoPosition(
        account_id=account.id,
        trading_pair_id=pair.id,
        symbol="AR/USDT",
        status="open",
        quantity_base=Decimal("10"),
        avg_entry_price=entry,
        stop_loss=sl,
        taken_by="agent",
    )
    db.add(position)
    db.commit()
    return position


def _set_price(db, pair, price: Decimal):
    db.add(MarketSnapshot(trading_pair_id=pair.id, price=price, volume_24h=Decimal("10000000"), snapshot_at=datetime.now(timezone.utc)))
    db.commit()


def test_state_machine_gates_execution(db, clean_market_tables):
    user, account, pair = _setup(db)
    agent_runtime.set_state(db, user.id, "paused")
    assert agent_runtime.get_state(db, user.id).state == "paused"
    agent_runtime.set_state(db, user.id, "running")
    assert agent_runtime.get_state(db, user.id).state == "running"
    with pytest.raises(ValueError):
        agent_runtime.set_state(db, user.id, "turbo")


def test_trailing_stop_moves_up_only(db, clean_market_tables):
    user, account, pair = _setup(db)
    position = _agent_position(db, account, pair)
    _set_price(db, pair, Decimal("120"))
    agent_runtime.apply_trailing_stops(db)
    db.refresh(position)
    assert Decimal(str(position.stop_loss)) == Decimal("117.60000000")
    _set_price(db, pair, Decimal("110"))
    agent_runtime.apply_trailing_stops(db)
    db.refresh(position)
    assert Decimal(str(position.stop_loss)) == Decimal("117.60000000")


def test_signal_exit_closes_agent_position(db, clean_market_tables):
    user, account, pair = _setup(db)
    position = _agent_position(db, account, pair)
    closed = agent_runtime.apply_signal_exits(db, [{"pair": "AR/USDT", "action": "AVOID"}])
    db.refresh(position)
    assert position.status == "closed"
    assert len(closed) == 1 and closed[0]["symbol"] == "AR/USDT"
    trade = db.query(DemoTrade).filter(DemoTrade.account_id == account.id).one()
    assert trade.taken_by == "agent"
    review = agent_runtime.review_trade(db, trade)
    db.refresh(review)
    assert review.trade_id == trade.id
    assert "LOSS" in review.lesson or "WIN" in review.lesson


def test_manual_positions_not_trailed_or_signal_exited(db, clean_market_tables):
    user, account, pair = _setup(db)
    position = DemoPosition(
        account_id=account.id, trading_pair_id=pair.id, symbol="AR/USDT",
        status="open", quantity_base=Decimal("10"), avg_entry_price=Decimal("100"),
        stop_loss=Decimal("95"), taken_by="manual",
    )
    db.add(position)
    db.commit()
    agent_runtime.apply_trailing_stops(db)
    db.refresh(position)
    assert Decimal(str(position.stop_loss)) == Decimal("95")
    closed = agent_runtime.apply_signal_exits(db, [{"pair": "AR/USDT", "action": "AVOID"}])
    assert closed == []
    db.refresh(position)
    assert position.status == "open"


def test_optimizer_requires_minimum_trades(db, clean_market_tables):
    user, account, pair = _setup(db)
    result = agent_runtime.run_optimization(db, user.id)
    assert result["applied"] is False
    assert "need at least 20" in result["reason"]


def _agent_trades(db, account, count=20, win_rate=0.0, entry=Decimal("100")):
    from app.db.models import DemoOrder, OrderSide, OrderStatus, OrderType, PositionStatus

    pair = db.query(TradingPair).filter(TradingPair.symbol == "AR/USDT").one()
    position = DemoPosition(
        account_id=account.id, trading_pair_id=pair.id, symbol="AR/USDT",
        status=PositionStatus.closed, quantity_base=Decimal("0"),
        avg_entry_price=entry,
    )
    db.add(position)
    db.flush()
    order = DemoOrder(
        account_id=account.id, user_id=account.user_id, trading_pair_id=pair.id,
        symbol="AR/USDT", side=OrderSide.buy, order_type=OrderType.market,
        status=OrderStatus.filled, requested_price=entry, filled_price=entry,
        quantity_base=Decimal("1"), filled_quantity_base=Decimal("1"),
        filled_at=datetime.now(timezone.utc) - timedelta(days=2), taken_by="agent",
    )
    db.add(order)
    db.flush()
    wins = int(count * win_rate)
    for i in range(count):
        win = i < wins
        pnl = Decimal("8") if win else Decimal("-5")
        db.add(
            DemoTrade(
                account_id=account.id, position_id=position.id, order_id=order.id,
                symbol="AR/USDT", side=OrderSide.sell, entry_price=entry,
                exit_price=entry + pnl, quantity_base=Decimal("1"),
                gross_pnl=pnl, fees=Decimal("0.1"), net_pnl=pnl - Decimal("0.1"),
                pnl_pct=pnl, exit_reason=ExitReason.take_profit if win else ExitReason.stop_loss,
                opened_at=datetime.now(timezone.utc) - timedelta(days=2),
                closed_at=datetime.now(timezone.utc) - timedelta(days=1),
                taken_by="agent",
            )
        )
    db.commit()


def test_optimizer_blocked_when_agent_paused(db, clean_market_tables):
    user, account, pair = _setup(db)
    _agent_trades(db, account)
    agent_runtime.set_state(db, user.id, "paused")
    result = agent_runtime.run_optimization(db, user.id)
    assert result["applied"] is False
    assert "paused" in result["reason"]


def test_optimizer_change_budget_and_cooldown(db, clean_market_tables):
    from app.db.models import StrategyOptimization

    user, account, pair = _setup(db)
    _agent_trades(db, account)
    now = datetime.now(timezone.utc)
    for _ in range(3):
        db.add(StrategyOptimization(user_id=user.id, applied=True, reason="prior", proposed_params={}, baseline_metrics={}, candidate_metrics={}))
    db.commit()
    result = agent_runtime.run_optimization(db, user.id)
    assert "budget" in result["reason"]

    db.query(StrategyOptimization).filter(StrategyOptimization.user_id == user.id).delete()
    db.commit()
    db.add(StrategyOptimization(user_id=user.id, applied=True, reason="recent", proposed_params={}, baseline_metrics={}, candidate_metrics={}))
    db.commit()
    result = agent_runtime.run_optimization(db, user.id)
    assert "cooldown" in result["reason"]


def test_maybe_adopt_requires_consecutive_adopt_verdicts(db, clean_market_tables, monkeypatch):
    from app.services import backtest as backtest_mod

    user, account, pair = _setup(db)
    weights = {"technical": 0.4, "fundamental": 0.2, "chart": 0.15, "sentiment": 0.1, "liquidity": 0.15}
    report = {
        "recommendation": "adopt", "proposed_weights": weights, "proposed_threshold": 70.0,
        "oos_expectancy_chosen": 0.5, "oos_expectancy_baseline": 0.2,
    }
    monkeypatch.setattr(backtest_mod, "optimize_rubrics", lambda db, **kw: dict(report))

    first = agent_runtime.maybe_adopt_rubric_weights(db, user.id)
    assert first["adopted"] is False
    assert "1/2" in first["reason"]

    second = agent_runtime.maybe_adopt_rubric_weights(db, user.id)
    assert second["adopted"] is True
    from app.db.models import StrategyWeights
    row = db.query(StrategyWeights).filter(StrategyWeights.user_id == user.id).one()
    assert row.version == 1
    assert abs(sum(float(v) for v in row.weights.values()) - 1.0) < 0.01
    assert float(row.min_confidence_trade) == 70.0

    third = agent_runtime.maybe_adopt_rubric_weights(db, user.id)
    assert third["adopted"] is False
    assert "identical weights" in third["reason"]


def test_maybe_adopt_rejects_keep_verdict(db, clean_market_tables, monkeypatch):
    from app.services import backtest as backtest_mod

    user, account, pair = _setup(db)
    monkeypatch.setattr(backtest_mod, "optimize_rubrics", lambda db, **kw: {"recommendation": "keep", "proposed_weights": None, "proposed_threshold": None})
    result = agent_runtime.maybe_adopt_rubric_weights(db, user.id)
    assert result["adopted"] is False
    assert "keep" in result["reason"]


def test_get_strategy_weights_fallback(db, clean_market_tables):
    from app.db.models import StrategyWeights
    from app.agents.scoring import DEFAULT_WEIGHTS

    user, account, pair = _setup(db)
    weights, override = agent_runtime.get_strategy_weights(db, user.id)
    assert weights == DEFAULT_WEIGHTS
    assert override is None

    db.add(StrategyWeights(user_id=user.id, weights={"technical": 0.5, "fundamental": 0.1, "chart": 0.1, "sentiment": 0.1, "liquidity": 0.2}, min_confidence_trade=Decimal("75")))
    db.commit()
    weights, override = agent_runtime.get_strategy_weights(db, user.id)
    assert weights["technical"] == 0.5
    assert override == 75.0

    row = db.query(StrategyWeights).filter(StrategyWeights.user_id == user.id).one()
    row.weights = {"technical": 2.0}
    db.commit()
    weights, override = agent_runtime.get_strategy_weights(db, user.id)
    assert weights == DEFAULT_WEIGHTS
