import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from app.core.security import hash_password
from app.db.models import (
    Account,
    Cryptocurrency,
    DemoOrder,
    DemoPosition,
    DemoTrade,
    ExitReason,
    MarketSnapshot,
    OrderSide,
    TradingPair,
    User,
)
from app.services import qualification


def _make_trader(db, suffix: str):
    user = User(email=f"q-{suffix}-{uuid.uuid4().hex[:8]}@example.com", password_hash=hash_password("SuperSecret123"))
    db.add(user)
    db.flush()
    account = Account(
        user_id=user.id,
        account_type="demo",
        base_currency="USDT",
        initial_balance=Decimal(10000),
        current_balance=Decimal(10000),
    )
    db.add(account)
    coin = Cryptocurrency(
        coingecko_id=f"q-{suffix}", symbol="QTA", name="Qual Test Coin",
        market_cap_rank=8, is_eligible=True,
    )
    db.add(coin)
    db.flush()
    pair = TradingPair(
        exchange_id="binance", symbol="QTA/USDT", base_symbol="QTA", quote_symbol="USDT",
        cryptocurrency_id=coin.id, is_eligible=True,
    )
    db.add(pair)
    db.flush()
    db.commit()
    return user, account, pair


def _seed_trades(db, user_id, account, pair, n=100, win_pnl=Decimal(10), lose_pnl=Decimal(-5), mixed_win_ratio=0.6):
    now = datetime.now(UTC)
    split = int(n * 0.8)
    mixed_wins = int(split * mixed_win_ratio)
    for i in range(n):
        pnl = win_pnl if (i >= split or i < mixed_wins) else lose_pnl
        opened_at = now - timedelta(days=n - i)
        closed_at = now - timedelta(days=n - i - 1)
        position = DemoPosition(
            account_id=account.id,
            trading_pair_id=pair.id,
            symbol="QTA/USDT",
            quantity_base=Decimal(1),
            avg_entry_price=Decimal(100),
            opened_at=opened_at,
            closed_at=closed_at,
            status="closed",
        )
        db.add(position)
        db.flush()
        order = DemoOrder(
            account_id=account.id,
            user_id=user_id,
            trading_pair_id=pair.id,
            symbol="QTA/USDT",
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
        db.add(
            DemoTrade(
                account_id=account.id,
                position_id=position.id,
                order_id=order.id,
                symbol="QTA/USDT",
                side=OrderSide.sell,
                entry_price=Decimal(100),
                exit_price=Decimal(100) + pnl,
                quantity_base=Decimal(1),
                gross_pnl=pnl,
                fees=Decimal(0),
                net_pnl=pnl,
                pnl_pct=Decimal(1),
                exit_reason=ExitReason.manual,
                opened_at=opened_at,
                closed_at=closed_at,
            )
        )
    db.commit()


def test_unqualified_when_no_trades(db, clean_market_tables):
    user, account, _ = _make_trader(db, "empty")
    result = qualification.evaluate_qualification(db, user.id)
    assert result["qualified"] is False
    failed = {c["key"] for c in result["checks"] if not c["passed"]}
    assert "min_trades" in failed
    assert "min_days" in failed


def test_qualified_with_strong_record(db, clean_market_tables):
    user, account, pair = _make_trader(db, "good")
    _seed_trades(db, user.id, account, pair)
    result = qualification.evaluate_qualification(db, user.id)
    metrics = result["metrics"]
    assert metrics["total_trades"] == 100
    assert metrics["win_rate"] == 68.0
    assert metrics["profit_factor"] == 4.25
    assert metrics["net_pnl"] == 520.0
    assert metrics["out_of_sample_pnl"] == 200.0
    assert metrics["paper_trading_days"] >= 99
    assert result["qualified"] is True, [c for c in result["checks"] if not c["passed"]]


def test_fails_when_net_pnl_negative(db, clean_market_tables):
    user, account, pair = _make_trader(db, "losses")
    _seed_trades(db, user.id, account, pair, win_pnl=Decimal(1), lose_pnl=Decimal(-20))
    result = qualification.evaluate_qualification(db, user.id)
    metrics = result["metrics"]
    assert metrics["net_pnl"] < 0
    failed = {c["key"] for c in result["checks"] if not c["passed"]}
    assert "net_pnl" in failed
    assert "profit_factor" in failed
    assert result["qualified"] is False


def test_activate_blocked_without_qualification(client, auth_headers, clean_market_tables, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "live_trading_enabled", True)
    resp = client.post(
        "/api/v1/live/activate",
        headers=auth_headers,
        json={"confirmation_phrase": "ENABLE LIVE SPOT TRADING"},
    )
    assert resp.status_code == 400
    assert "not qualified" in resp.json()["detail"]


def test_activate_blocked_on_wrong_phrase(client, auth_headers, clean_market_tables):
    resp = client.post(
        "/api/v1/live/activate", headers=auth_headers, json={"confirmation_phrase": "yes"}
    )
    assert resp.status_code == 400
    assert "ENABLE LIVE SPOT TRADING" in resp.json()["detail"]


def test_qualification_endpoint(client, auth_headers, db, clean_market_tables):
    resp = client.get("/api/v1/live/qualification", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["qualified"] is False
    assert len(body["checks"]) == 8
    assert all(set(c) >= {"key", "label", "passed", "value", "threshold"} for c in body["checks"])


def test_fx_rate_recorded_on_trade_exit(db, clean_market_tables):
    from app.services import demo_engine

    user, account, pair = _make_trader(db, "fx")
    db.add(
        MarketSnapshot(
            trading_pair_id=pair.id, price=Decimal(100), volume_24h=Decimal(10000000),
            snapshot_at=datetime.now(UTC),
        )
    )
    db.commit()
    with patch("app.services.demo_engine.fx.get_usd_inr_rate_safe") as mock_rate:
        mock_rate.return_value = {"rate": 85.5, "source": "test", "fetched_at": "now", "base": "USD", "quote": "INR"}
        order = demo_engine.place_order(
            db,
            account,
            user_id=user.id,
            pair_id=pair.id,
            side="buy",
            order_type="market",
            quote_amount=Decimal(1000),
        )
        db.commit()
        assert order.status == "filled"
        position = db.query(DemoPosition).filter(DemoPosition.account_id == account.id).one()
        trade = demo_engine._position_exit(db, account, position, Decimal(110), ExitReason.manual)
        db.commit()
        assert trade.fx_rate_usd_inr == Decimal("85.5000")
        expected_inr = (trade.net_pnl * Decimal("85.5")).quantize(Decimal("0.00000001"))
        assert trade.net_pnl_inr == expected_inr
