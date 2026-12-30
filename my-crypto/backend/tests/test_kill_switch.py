from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.db.models import (
    Account,
    AccountType,
    Cryptocurrency,
    DemoOrder,
    DemoPosition,
    DemoTrade,
    OrderSide,
    RecommendationAction,
    RecommendationStatus,
    TradeRecommendation,
    TradingPair,
    User,
)
from app.services.agent_runtime import get_state, kill_switch_check, set_state
from app.services.performance import slippage_report


def _seed_account(db, suffix, initial=Decimal(10000)):
    user = User(email=f"ks-{suffix}-{datetime.now(UTC).timestamp()}@example.com", password_hash="x")
    db.add(user)
    db.flush()
    account = Account(
        user_id=user.id,
        account_type=AccountType.demo,
        initial_balance=initial,
        current_balance=initial,
    )
    db.add(account)
    coin = Cryptocurrency(
        coingecko_id=f"ks-{suffix}",
        symbol="KSC",
        name="Kill Switch Coin",
        market_cap_rank=10,
        is_eligible=True,
    )
    db.add(coin)
    db.flush()
    pair = TradingPair(
        exchange_id="binance",
        symbol="KSC/USDT",
        base_symbol="KSC",
        quote_symbol="USDT",
        cryptocurrency_id=coin.id,
        is_eligible=True,
    )
    db.add(pair)
    db.flush()
    db.commit()
    return user, account, pair


def _seed_trade(db, account, pair, pnl: Decimal, closed_at: datetime | None = None, taken_by="agent"):
    closed_at = closed_at or datetime.now(UTC) - timedelta(hours=1)
    position = DemoPosition(
        account_id=account.id,
        trading_pair_id=pair.id,
        symbol="KSC/USDT",
        quantity_base=Decimal(1),
        avg_entry_price=Decimal(100),
        opened_at=closed_at - timedelta(hours=2),
        closed_at=closed_at,
        status="closed",
    )
    db.add(position)
    db.flush()
    order = DemoOrder(
        account_id=account.id,
        user_id=account.user_id,
        trading_pair_id=pair.id,
        symbol="KSC/USDT",
        side=OrderSide.sell,
        order_type="market",
        status="filled",
        quantity_base=Decimal(1),
        filled_quantity_base=Decimal(1),
        filled_price=Decimal(100),
        fee=Decimal(0),
        created_at=closed_at,
        filled_at=closed_at,
    )
    db.add(order)
    db.flush()
    trade = DemoTrade(
        account_id=account.id,
        position_id=position.id,
        order_id=order.id,
        symbol="KSC/USDT",
        side=OrderSide.sell,
        entry_price=Decimal(100),
        exit_price=Decimal(100) + pnl,
        quantity_base=Decimal(1),
        gross_pnl=pnl,
        fees=Decimal(0),
        net_pnl=pnl,
        pnl_pct=Decimal(1),
        exit_reason="take_profit" if pnl > 0 else "stop_loss",
        opened_at=closed_at - timedelta(hours=2),
        closed_at=closed_at,
        taken_by=taken_by,
    )
    db.add(trade)
    db.flush()
    return trade


@pytest.mark.usefixtures("clean_market_tables")
class TestKillSwitch:
    def test_no_trigger_when_healthy(self, db):
        _, account, pair = _seed_account(db, "ok")
        _seed_trade(db, account, pair, Decimal(50))
        assert kill_switch_check(db, account) is None

    def test_daily_loss_limit_pauses_agent(self, db):
        user, account, pair = _seed_account(db, "loss")
        _seed_trade(db, account, pair, Decimal(-200), closed_at=datetime.now(UTC) - timedelta(hours=2))
        _seed_trade(db, account, pair, Decimal(-200), closed_at=datetime.now(UTC) - timedelta(hours=1))
        reason = kill_switch_check(db, account)
        assert reason is not None and "daily loss limit" in reason
        assert get_state(db, user.id).state == "paused"

    def test_loss_streak_pauses_agent(self, db):
        from app.core.config import settings

        streak = settings.circuit_breaker_loss_streak
        user, account, pair = _seed_account(db, "streak")
        for i in range(streak):
            _seed_trade(
                db, account, pair, Decimal(-5), closed_at=datetime.now(UTC) - timedelta(hours=streak - i)
            )
        reason = kill_switch_check(db, account)
        assert reason is not None and "circuit breaker" in reason
        assert get_state(db, user.id).state == "paused"

    def test_manual_resume_resets_counters(self, db):
        user, account, pair = _seed_account(db, "resume")
        for i in range(5):
            _seed_trade(db, account, pair, Decimal(-5), closed_at=datetime.now(UTC) - timedelta(hours=6 - i))
        reason = kill_switch_check(db, account)
        assert reason is not None and "circuit breaker" in reason
        paused = get_state(db, user.id)
        assert paused.state == "paused"
        assert paused.paused_reason is not None and "circuit breaker" in paused.paused_reason
        # Manual resume resets the counters: the pre-resume streak is forgiven,
        # so the agent can trade again instead of being instantly re-paused.
        set_state(db, user.id, "running")
        assert kill_switch_check(db, account) is None
        assert get_state(db, user.id).paused_reason is None
        assert get_state(db, user.id).resumed_at is not None
        # Post-resume losing streaks still re-trigger the breaker.
        resumed = get_state(db, user.id).resumed_at
        for i in range(5):
            _seed_trade(db, account, pair, Decimal(-5), closed_at=resumed + timedelta(minutes=i + 1))
        reason = kill_switch_check(db, account)
        assert reason is not None and "circuit breaker" in reason

    def test_resume_does_not_forgive_daily_loss_on_new_trades(self, db):
        user, account, pair = _seed_account(db, "dlyres")
        _seed_trade(db, account, pair, Decimal(-400), closed_at=datetime.now(UTC) - timedelta(hours=1))
        kill_switch_check(db, account)
        assert get_state(db, user.id).state == "paused"
        set_state(db, user.id, "running")
        # Pre-resume loss is excluded, so trading resumes...
        assert kill_switch_check(db, account) is None
        # ...but fresh post-resume losses beyond the limit re-pause immediately.
        resumed = get_state(db, user.id).resumed_at
        _seed_trade(db, account, pair, Decimal(-400), closed_at=resumed + timedelta(minutes=1))
        reason = kill_switch_check(db, account)
        assert reason is not None and "daily loss limit" in reason


@pytest.mark.usefixtures("clean_market_tables")
class TestSlippageReport:
    def test_entry_slippage_vs_signal(self, db):
        _user, account, pair = _seed_account(db, "slip")
        rec = TradeRecommendation(
            cryptocurrency_id=pair.cryptocurrency_id,
            trading_pair_id=pair.id,
            crypto_name="KSC",
            pair_symbol="KSC/USDT",
            action=RecommendationAction.buy,
            status=RecommendationStatus.executed,
            current_price=Decimal(100),
            entry_price=Decimal(100),
            stop_loss=Decimal(98),
            target_1=Decimal(103),
            confidence=Decimal(75),
            timeframe="1h",
            technical_explanation="t",
        )
        db.add(rec)
        db.flush()
        trade = _seed_trade(db, account, pair, Decimal(50))
        # Fill 0.5% above the planned entry -> 50 bps entry slippage.
        trade.entry_price = Decimal("100.5")
        trade.exit_price = Decimal(103)  # exactly at target
        order = db.get(DemoOrder, trade.order_id)
        order.recommendation_id = rec.id
        db.commit()

        report = slippage_report(db, account)
        assert report["executed_with_signal"] == 1
        assert report["entry_slippage"]["count"] == 1
        assert report["entry_slippage"]["avg_bps"] == pytest.approx(50.0)
        assert report["exit_vs_target"]["count"] == 1
        assert report["exit_vs_target"]["avg_bps"] == pytest.approx(0.0)

    def test_empty_when_no_signal_trades(self, db):
        _, account, pair = _seed_account(db, "noslip")
        _seed_trade(db, account, pair, Decimal(10), taken_by="manual")
        report = slippage_report(db, account)
        assert report["executed_with_signal"] == 0
        assert report["entry_slippage"]["count"] == 0
