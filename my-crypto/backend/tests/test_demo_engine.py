import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.core.security import hash_password
from app.db.models import (
    Account,
    Cryptocurrency,
    DemoPosition,
    DemoTrade,
    MarketSnapshot,
    PortfolioSnapshot,
    RecommendationStatus,
    TradeRecommendation,
    TradingPair,
    User,
)
from app.services import demo_engine
from app.services import performance as perf_service


@pytest.fixture
def trader(db, clean_market_tables):
    user = User(email=f"tr-{__import__('uuid').uuid4().hex[:8]}@example.com", password_hash=hash_password("SuperSecret123"))
    db.add(user)
    db.flush()
    account = Account(
        user_id=user.id, account_type="demo", base_currency="USDT",
        initial_balance=Decimal("10000"), current_balance=Decimal("10000"),
    )
    db.add(account)
    coin = Cryptocurrency(coingecko_id="demo-coin", symbol="DEM", name="Demo Coin", market_cap_rank=7, is_eligible=True)
    db.add(coin)
    db.flush()
    pair = TradingPair(
        exchange_id="binance", symbol="DEM/USDT", base_symbol="DEM", quote_symbol="USDT",
        cryptocurrency_id=coin.id, is_eligible=True,
    )
    db.add(pair)
    db.flush()
    db.add(
        MarketSnapshot(
            trading_pair_id=pair.id, price=Decimal("100"), volume_24h=Decimal("10000000"),
            liquidity_score=Decimal("80"), snapshot_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return user, account, pair


def set_price(db, pair, price: Decimal):
    db.add(
        MarketSnapshot(
            trading_pair_id=pair.id, price=price, volume_24h=Decimal("10000000"),
            snapshot_at=datetime.now(timezone.utc),
        )
    )
    db.commit()


class TestMarketOrders:
    def test_market_buy_creates_position_and_deducts_balance(self, db, trader):
        user, account, pair = trader
        order = demo_engine.place_order(
            db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("1000")
        )
        db.commit()
        assert order.status == "filled"
        assert order.filled_price > Decimal("100")
        assert order.fee > 0
        position = db.execute(select(DemoPosition)).scalars().one()
        assert position.status == "open"
        assert position.quantity_base == pytest.approx(Decimal("9.998"), abs=Decimal("0.02"))
        assert account.current_balance == pytest.approx(Decimal("8997.999"), abs=Decimal("0.01"))
        assert position.avg_entry_price >= order.filled_price

    def test_market_sell_realizes_pnl(self, db, trader):
        user, account, pair = trader
        demo_engine.place_order(
            db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("1000")
        )
        db.commit()
        set_price(db, pair, Decimal("110"))
        balance_before = account.current_balance
        sell = demo_engine.place_order(
            db, account, user.id, pair.id, side="sell", order_type="market",
            quantity_base=Decimal("9.99"),
        )
        db.commit()
        assert sell.status == "filled"
        trade = db.execute(select(DemoTrade)).scalars().one()
        assert trade.net_pnl > 0
        assert trade.exit_reason == "manual"
        assert account.current_balance > balance_before
        assert trade.pnl_pct > 0

    def test_insufficient_balance_rejected(self, db, trader):
        user, account, pair = trader
        with pytest.raises(ValueError, match="Insufficient balance"):
            demo_engine.place_order(
                db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("20000")
            )

    def test_sell_without_position_rejected(self, db, trader):
        user, account, pair = trader
        with pytest.raises(ValueError, match="No open position"):
            demo_engine.place_order(
                db, account, user.id, pair.id, side="sell", order_type="market", quantity_base=Decimal("1")
            )

    def test_partial_position_close(self, db, trader):
        user, account, pair = trader
        demo_engine.place_order(db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("2000"))
        db.commit()
        position = db.execute(select(DemoPosition)).scalars().one()
        initial_qty = position.quantity_base
        demo_engine.place_order(
            db, account, user.id, pair.id, side="sell", order_type="market",
            quantity_base=position.quantity_base / 2,
        )
        db.commit()
        db.refresh(position)
        assert position.status == "open"
        assert position.quantity_base == pytest.approx(initial_qty / 2, rel=Decimal("0.01"))

    def test_averaging_updates_entry(self, db, trader):
        user, account, pair = trader
        demo_engine.place_order(db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("1000"))
        set_price(db, pair, Decimal("120"))
        demo_engine.place_order(db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("1200"))
        db.commit()
        position = db.execute(select(DemoPosition)).scalars().one()
        assert Decimal("100") < position.avg_entry_price < Decimal("120")


class TestLimitOrders:
    def test_limit_buy_fills_when_price_drops(self, db, trader):
        user, account, pair = trader
        order = demo_engine.place_order(
            db, account, user.id, pair.id, side="buy", order_type="limit",
            quantity_base=Decimal("10"), limit_price=Decimal("95"),
        )
        db.commit()
        assert order.status == "pending"
        result = demo_engine.monitor_positions(db)
        assert result["limit_orders_filled"] == 0
        set_price(db, pair, Decimal("90"))
        result = demo_engine.monitor_positions(db)
        assert result["limit_orders_filled"] == 1
        db.refresh(order)
        assert order.status == "filled"
        assert order.filled_price <= Decimal("95")

    def test_limit_buy_reserves_funds_until_filled(self, db, trader):
        user, account, pair = trader
        order = demo_engine.place_order(
            db, account, user.id, pair.id, side="buy", order_type="limit",
            quantity_base=Decimal("8"), limit_price=Decimal("40"),
        )
        db.commit()
        db.refresh(account)
        assert account.locked_balance == pytest.approx(Decimal("320.32"), abs=Decimal("0.01"))
        assert account.current_balance == pytest.approx(Decimal("9679.68"), abs=Decimal("0.01"))
        with pytest.raises(ValueError, match="Insufficient balance"):
            demo_engine.place_order(
                db, account, user.id, pair.id, side="buy", order_type="market",
                quote_amount=Decimal("9700"),
            )
        set_price(db, pair, Decimal("35"))
        demo_engine.monitor_positions(db)
        db.commit()
        db.refresh(order)
        db.refresh(account)
        assert order.status == "filled"
        assert account.locked_balance == 0
        assert account.current_balance == pytest.approx(Decimal("9719.44"), abs=Decimal("0.05"))

    def test_cancelled_limit_releases_reserved_funds(self, db, trader):
        user, account, pair = trader
        order = demo_engine.place_order(
            db, account, user.id, pair.id, side="buy", order_type="limit",
            quantity_base=Decimal("8"), limit_price=Decimal("40"),
        )
        db.commit()
        demo_engine.cancel_order(db, account, order.id)
        db.commit()
        db.refresh(account)
        assert account.locked_balance == 0
        assert account.current_balance == Decimal("10000")

    def test_limit_sell_cancelled_if_position_gone(self, db, trader):
        user, account, pair = trader
        demo_engine.place_order(db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("1000"))
        db.commit()
        position = db.execute(select(DemoPosition)).scalars().one()
        order = demo_engine.place_order(
            db, account, user.id, pair.id, side="sell", order_type="limit",
            quantity_base=position.quantity_base, limit_price=Decimal("120"),
        )
        db.commit()
        set_price(db, pair, Decimal("110"))
        demo_engine.place_order(
            db, account, user.id, pair.id, side="sell", order_type="market",
            quantity_base=position.quantity_base / 2,
        )
        db.commit()
        set_price(db, pair, Decimal("130"))
        result = demo_engine.monitor_positions(db)
        db.refresh(order)
        db.refresh(position)
        assert order.status == "filled"
        assert order.filled_quantity_base < order.quantity_base
        assert result["limit_orders_filled"] == 1
        assert position.status == "closed"

    def test_cancel_pending_limit(self, db, trader):
        user, account, pair = trader
        order = demo_engine.place_order(
            db, account, user.id, pair.id, side="buy", order_type="limit",
            quantity_base=Decimal("10"), limit_price=Decimal("50"),
        )
        db.commit()
        cancelled = demo_engine.cancel_order(db, account, order.id)
        assert cancelled.status == "cancelled"
        with pytest.raises(ValueError):
            demo_engine.cancel_order(db, account, order.id)


class TestStopLossTakeProfit:
    def _open_position_with_stops(self, db, trader, sl, tp):
        user, account, pair = trader
        demo_engine.place_order(
            db, account, user.id, pair.id, side="buy", order_type="market",
            quote_amount=Decimal("1000"), stop_loss=sl, take_profit=tp,
        )
        db.commit()
        return user, account, pair, db.execute(select(DemoPosition)).scalars().one()

    def test_stop_loss_triggers(self, db, trader):
        _, _, pair, position = self._open_position_with_stops(db, trader, Decimal("95"), Decimal("120"))
        set_price(db, pair, Decimal("92"))
        result = demo_engine.monitor_positions(db)
        assert result["stop_losses_triggered"] == 1
        db.refresh(position)
        assert position.status == "closed"
        trade = db.execute(select(DemoTrade)).scalars().one()
        assert trade.exit_reason == "stop_loss"
        assert trade.net_pnl < 0

    def test_take_profit_triggers(self, db, trader):
        _, _, pair, position = self._open_position_with_stops(db, trader, Decimal("95"), Decimal("115"))
        set_price(db, pair, Decimal("118"))
        result = demo_engine.monitor_positions(db)
        assert result["take_profits_triggered"] == 1
        trade = db.execute(select(DemoTrade)).scalars().one()
        assert trade.exit_reason == "take_profit"
        assert trade.net_pnl > 0
        assert trade.exit_price >= Decimal("115")


class TestPortfolioValuation:
    def test_valuation_math(self, db, trader):
        user, account, pair = trader
        demo_engine.place_order(db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("2000"))
        db.commit()
        set_price(db, pair, Decimal("110"))
        valuation = demo_engine.portfolio_valuation(db, account)
        assert valuation["total_value"] == pytest.approx(Decimal("10195.8"), rel=Decimal("0.005"))
        assert valuation["unrealized_pnl"] > 0
        assert len(valuation["open_positions"]) == 1


class TestExecuteRecommendation:
    def _rec(self, db, pair, action="BUY", size=Decimal("500"), sl=Decimal("95"), t1=Decimal("110")):
        from app.db.models import RecommendationAction

        rec = TradeRecommendation(
            run_id=None,
            cryptocurrency_id=pair.cryptocurrency_id,
            trading_pair_id=pair.id,
            crypto_name="Demo Coin",
            pair_symbol=pair.symbol,
            action=RecommendationAction(action),
            status=RecommendationStatus.active,
            current_price=Decimal("100"),
            entry_price=Decimal("100"),
            stop_loss=sl,
            target_1=t1,
            target_2=Decimal("115"),
            risk_reward_ratio=Decimal("2"),
            position_size_quote=size,
            position_size_base=size / Decimal("100"),
            confidence=Decimal("75"),
            timeframe="4h",
            technical_explanation="test",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
        db.add(rec)
        db.commit()
        return rec

    def test_execute_buy_recommendation(self, db, trader):
        user, account, pair = trader
        rec = self._rec(db, pair)
        order = demo_engine.execute_recommendation(db, account, user.id, rec.id)
        db.commit()
        assert order.status == "filled"
        assert order.recommendation_id == rec.id
        db.refresh(rec)
        assert rec.status == "executed"
        position = db.execute(select(DemoPosition)).scalars().one()
        assert position.stop_loss == Decimal("95")

    def test_cannot_execute_wait(self, db, trader):
        user, account, pair = trader
        rec = self._rec(db, pair, action="WAIT")
        with pytest.raises(ValueError, match="not executable"):
            demo_engine.execute_recommendation(db, account, user.id, rec.id)

    def test_cannot_execute_expired(self, db, trader):
        user, account, pair = trader
        rec = self._rec(db, pair)
        rec.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
        with pytest.raises(ValueError, match="expired"):
            demo_engine.execute_recommendation(db, account, user.id, rec.id)

    def test_undersized_account_downscales_order(self, db, trader):
        # Planned size 500 (risk-planned against full equity) but the account
        # only holds 167 -> order is clamped by the binding cap (open-risk
        # budget) instead of being skipped or deploying all cash.
        user, account, pair = trader
        account.current_balance = Decimal("167.5857180600")
        rec = self._rec(db, pair, size=Decimal("500"))
        order = demo_engine.execute_recommendation(db, account, user.id, rec.id)
        db.commit()
        assert order.status == "filled"
        assert order.quote_amount is not None
        assert Decimal(order.quote_amount) <= Decimal("67.2")
        assert Decimal(order.quote_amount) > Decimal("60")
        db.refresh(rec)
        assert rec.status == "executed"

    def test_tiny_balance_rejected_and_rec_stays_active(self, db, trader):
        user, account, pair = trader
        account.current_balance = Decimal("1")
        rec = self._rec(db, pair, size=Decimal("500"))
        with pytest.raises(ValueError, match="Balance too small"):
            demo_engine.execute_recommendation(db, account, user.id, rec.id)
        db.rollback()
        db.refresh(rec)
        assert rec.status == "active"

    def test_failed_order_leaves_rec_active(self, db, trader, monkeypatch):
        user, account, pair = trader
        rec = self._rec(db, pair, size=Decimal("500"))

        monkeypatch.setattr(demo_engine, "get_latest_price", lambda db_, pair_id: None)
        with pytest.raises(ValueError):
            demo_engine.execute_recommendation(db, account, user.id, rec.id)
        db.rollback()
        db.refresh(rec)
        assert rec.status == "active"

    def test_demo_isolated_from_live(self, db, trader):
        user, account, pair = trader
        live = Account(
            user_id=user.id, account_type="live", initial_balance=Decimal("0"),
            current_balance=Decimal("0"), trading_enabled=False,
        )
        db.add(live)
        db.commit()
        demo_engine.place_order(db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("1000"))
        db.commit()
        db.refresh(live)
        db.refresh(account)
        assert live.current_balance == Decimal("0")
        assert account.current_balance < Decimal("10000")


class TestPerformance:
    def test_metrics_after_trades(self, db, trader):
        user, account, pair = trader
        demo_engine.place_order(db, account, user.id, pair.id, side="buy", order_type="market", quote_amount=Decimal("1000"))
        db.commit()
        set_price(db, pair, Decimal("110"))
        demo_engine.place_order(db, account, user.id, pair.id, side="sell", order_type="market", quantity_base=Decimal("5"))
        db.commit()
        perf = perf_service.compute_performance(db, account)
        assert perf["trades_count"] == 1
        assert perf["win_rate"] == Decimal("100.00")
        assert perf["profit_factor"] > 0
        assert perf["total_pnl"] != 0
        perf_service.record_portfolio_snapshots(db)
        snaps = db.execute(select(PortfolioSnapshot)).scalars().all()
        assert len(snaps) >= 1
        perf2 = perf_service.compute_performance(db, account)
        assert perf2["max_drawdown_pct"] >= 0
