from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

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
from app.services import demo_engine


def _setup(db):
    user = User(email=f"m-{__import__('uuid').uuid4().hex[:8]}@example.com", password_hash=hash_password("SuperSecret123"))
    db.add(user)
    db.flush()
    account = Account(
        user_id=user.id, account_type="demo", base_currency="USDT",
        initial_balance=Decimal("10000"), current_balance=Decimal("10000"),
    )
    db.add(account)
    pairs = []
    for i in range(2):
        pair = TradingPair(
            exchange_id="binance", symbol=f"M{i}/USDT", base_symbol=f"M{i}", quote_symbol="USDT",
            is_eligible=True,
        )
        db.add(pair)
        pairs.append(pair)
    db.flush()
    for pair in pairs:
        db.add(MarketSnapshot(trading_pair_id=pair.id, price=Decimal("100"), volume_24h=Decimal("10000000"), snapshot_at=datetime.now(timezone.utc)))
    db.commit()
    return user, account, pairs


def _rec(db, user, pair, action="BUY"):
    from app.db.models import Cryptocurrency, RecommendationAction, RecommendationStatus, TradeRecommendation

    coin = Cryptocurrency(
        coingecko_id=f"m-{pair.symbol}", symbol="MC", name="Mode Coin", market_cap_rank=9, is_eligible=True
    )
    db.add(coin)
    db.flush()
    rec = TradeRecommendation(
        cryptocurrency_id=coin.id,
        trading_pair_id=pair.id,
        crypto_name="Mode Coin",
        pair_symbol="M/USDT",
        action=RecommendationAction(action.upper()),
        status=RecommendationStatus.active,
        current_price=Decimal("100"),
        entry_price=Decimal("100"),
        stop_loss=Decimal("95"),
        target_1=Decimal("110"),
        risk_reward_ratio=Decimal("2"),
        position_size_quote=Decimal("100"),
        confidence=Decimal("75"),
        timeframe="4h",
        technical_explanation="test",
        created_at=datetime.now(timezone.utc),
    )
    db.add(rec)
    db.commit()
    return rec


def test_manual_and_agent_tags(db, clean_market_tables):
    user, account, (pair_a, pair_b) = _setup(db)
    manual_order = demo_engine.place_order(db, account, user.id, pair_a.id, side="buy", order_type="market", quote_amount=Decimal("100"))
    agent_order = demo_engine.place_order(db, account, user.id, pair_b.id, side="buy", order_type="market", quote_amount=Decimal("100"), taken_by="agent")
    db.commit()
    assert manual_order.taken_by == "manual"
    assert agent_order.taken_by == "agent"
    positions = db.query(DemoPosition).filter(DemoPosition.account_id == account.id).all()
    assert {p.taken_by for p in positions} == {"manual", "agent"}
    position = next(p for p in positions if p.taken_by == "agent")
    trade = demo_engine._position_exit(db, account, position, Decimal("110"), ExitReason.manual)
    db.commit()
    assert trade.taken_by == "agent"


def test_agent_mode_toggle_gates_auto_execution(db, clean_market_tables):
    user, account, (pair_a, pair_b) = _setup(db)
    rec = _rec(db, user, pair_a)

    result = demo_engine.execute_actionable_recommendations(db)
    assert result and result[0]["status"] == "skipped"
    assert "agent trading is OFF" in result[0]["error"]

    account.auto_trade = True
    db.commit()
    with patch("app.services.demo_engine.fx.get_usd_inr_rate_safe", return_value=None):
        result = demo_engine.execute_actionable_recommendations(db)
    assert result and result[0]["order_id"] is not None
    order_id = result[0]["order_id"]
    from app.db.models import DemoOrder

    order = db.get(DemoOrder, __import__("uuid").UUID(order_id))
    assert order.taken_by == "agent"


def test_invalid_taken_by_rejected(db, clean_market_tables):
    user, account, (pair_a, pair_b) = _setup(db)
    import pytest

    with pytest.raises(ValueError, match="taken_by"):
        demo_engine.place_order(db, account, user.id, pair_a.id, side="buy", order_type="market", quote_amount=Decimal("100"), taken_by="robot")
