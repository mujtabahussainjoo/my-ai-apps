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
