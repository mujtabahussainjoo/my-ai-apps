import pytest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.core.config import settings
from app.core.security import decrypt_secret, encrypt_secret
from app.core.deps import get_redis
from app.db.models import (
    Account,
    Cryptocurrency,
    AuditLog,
    ExchangeConnection,
    LiveOrder,
    MarketSnapshot,
    TradingPair,
    User,
)
from app.core.security import hash_password
from app.services import live_engine
from app.services.live_engine import LiveTradingError


@pytest.fixture
def live_env(db, clean_market_tables, monkeypatch):
    monkeypatch.setattr(settings, "live_trading_enabled", True)
    monkeypatch.setattr(settings, "live_max_order_usdt", Decimal("500"))
    user = User(email=f"live-{__import__('uuid').uuid4().hex[:8]}@example.com", password_hash=hash_password("SuperSecret123"))
    db.add(user)
    db.flush()
    account = Account(
        user_id=user.id, account_type="live", base_currency="USDT",
        initial_balance=Decimal("0"), current_balance=Decimal("0"), trading_enabled=True,
    )
    db.add(account)
    coin = Cryptocurrency(
        coingecko_id="lv-coin", symbol="LVC", name="Live Coin", market_cap_rank=9, is_eligible=True
    )
    db.add(coin)
    db.flush()
    pair = TradingPair(
        exchange_id="binance", symbol="LVC/USDT", base_symbol="LVC", quote_symbol="USDT",
        cryptocurrency_id=coin.id, is_eligible=True, min_notional=Decimal("5"),
    )
    db.add(pair)
    db.flush()
    db.add(
        MarketSnapshot(
            trading_pair_id=pair.id, price=Decimal("100"), volume_24h=Decimal("10000000"),
            snapshot_at=datetime.now(timezone.utc),
        )
    )
    connection = live_engine.add_connection(
        db, user.id, "binance", "main", "key123456", "secret123456"
    )
    connection.status = "verified"
    db.commit()
    return user, account, pair, connection


class TestCredentialSecurity:
    def test_secrets_encrypted_at_rest(self, db, clean_market_tables):
        user = User(email=f"sec-{__import__('uuid').uuid4().hex[:6]}@example.com", password_hash=hash_password("SuperSecret123"))
        db.add(user)
        db.flush()
        connection = live_engine.add_connection(db, user.id, "binance", "x", "my-api-key", "my-api-secret")
        db.commit()
        db.refresh(connection)
        assert "my-api-key" not in connection.api_key_encrypted
        assert "my-api-secret" not in connection.api_secret_encrypted
        assert decrypt_secret(connection.api_key_encrypted) == "my-api-key"
        assert decrypt_secret(connection.api_secret_encrypted) == "my-api-secret"

    def test_wrong_key_cannot_decrypt(self, db, clean_market_tables, monkeypatch):
        from app.core.config import settings as app_settings

        user = User(email=f"sec2-{__import__('uuid').uuid4().hex[:6]}@example.com", password_hash=hash_password("SuperSecret123"))
        db.add(user)
        db.flush()
        connection = live_engine.add_connection(db, user.id, "binance", "x", "key-a", "secret-a")
        db.commit()
        monkeypatch.setattr(app_settings, "encryption_key", "different-key")
        with pytest.raises(ValueError, match="encryption key mismatch"):
            decrypt_secret(connection.api_key_encrypted)


class TestSafetyGates:
    def test_global_kill_switch_blocks_orders(self, db, live_env, monkeypatch):
        user, account, pair, connection = live_env
        monkeypatch.setattr(settings, "live_trading_enabled", False)
        with pytest.raises(LiveTradingError, match="disabled globally"):
            live_engine.create_pending_order(
                db, account, connection, user.id, pair, side="buy", order_type="market", quote_amount=Decimal("100")
            )

    def test_account_activation_required(self, db, live_env):
        user, account, pair, connection = live_env
        account.trading_enabled = False
        db.commit()
        with pytest.raises(LiveTradingError, match="not activated"):
            live_engine.create_pending_order(
                db, account, connection, user.id, pair, side="buy", order_type="market", quote_amount=Decimal("100")
            )

    def test_max_order_usdt_enforced(self, db, live_env):
        user, account, pair, connection = live_env
        failures = live_engine.preflight_checks(
            db, account, connection, pair, "buy", Decimal("10"), Decimal("100")
        )
        assert any("exceeds live max" in f for f in failures)

    def test_liquidity_check(self, db, live_env, monkeypatch):
        user, account, pair, connection = live_env
        monkeypatch.setattr(settings, "live_max_order_usdt", Decimal("1000000"))
        failures = live_engine.preflight_checks(
            db, account, connection, pair, "buy", Decimal("4"), Decimal("100")
        )
        assert not any("liquidity insufficient" in f for f in failures)
        failures = live_engine.preflight_checks(
            db, account, connection, pair, "buy", Decimal("60000"), Decimal("100")
        )
        assert any("liquidity insufficient" in f for f in failures)

    def test_unverified_connection_rejected(self, db, live_env):
        user, account, pair, connection = live_env
        connection.status = "unverified"
        db.commit()
        failures = live_engine.preflight_checks(
            db, account, connection, pair, "buy", Decimal("1"), Decimal("100")
        )
        assert any("not verified" in f for f in failures)

    def test_no_market_data_rejected(self, db, live_env):
        user, account, pair, connection = live_env
        db.query(MarketSnapshot).delete()
        db.commit()
        failures = live_engine.preflight_checks(
            db, account, connection, pair, "buy", Decimal("1"), Decimal("100")
        )
        assert any("refusing to trade blind" in f for f in failures)


class TestTwoStepConfirmation:
    def test_order_staged_requires_confirmation(self, db, live_env):
        user, account, pair, connection = live_env
        order = live_engine.create_pending_order(
            db, account, connection, user.id, pair, side="buy", order_type="market", quote_amount=Decimal("100")
        )
        db.commit()
        assert order.status == "pending"
        assert order.confirmation_token
        assert order.exchange_order_id is None

    def test_wrong_token_rejected(self, db, live_env):
        user, account, pair, connection = live_env
        order = live_engine.create_pending_order(
            db, account, connection, user.id, pair, side="buy", order_type="market", quote_amount=Decimal("100")
        )
        db.commit()
        with pytest.raises(LiveTradingError, match="invalid confirmation token"):
            live_engine.confirm_and_execute(db, account, user.id, order.id, "WRONGTOKEN")

    def test_expired_window_cancels(self, db, live_env):
        user, account, pair, connection = live_env
        order = live_engine.create_pending_order(
            db, account, connection, user.id, pair, side="buy", order_type="market", quote_amount=Decimal("100")
        )
        db.commit()
        order.created_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
        token = order.confirmation_token
        with pytest.raises(LiveTradingError, match="expired"):
            live_engine.confirm_and_execute(db, account, user.id, order.id, token)
        db.refresh(order)
        assert order.status == "cancelled"

    def test_confirmed_order_sends_to_exchange(self, db, live_env, monkeypatch):
        user, account, pair, connection = live_env

        class FakeClient:
            def create_spot_order(self, symbol, side, order_type, amount, price=None, params=None):
                assert side == "buy"
                return {"id": "EXCH-123", "status": "closed", "symbol": symbol, "filled": amount, "average": 100.0}

        monkeypatch.setattr(live_engine, "get_client", lambda conn: FakeClient())
        order = live_engine.create_pending_order(
            db, account, connection, user.id, pair, side="buy", order_type="market", quote_amount=Decimal("100")
        )
        db.commit()
        token = order.confirmation_token
        executed = live_engine.confirm_and_execute(db, account, user.id, order.id, token)
        db.commit()
        db.refresh(executed)
        assert executed.status == "filled"
        assert executed.exchange_order_id == "EXCH-123"
        assert executed.filled_price == Decimal("100")

        audit = db.execute(select(AuditLog).where(AuditLog.action == "live_order_executed")).scalars().all()
        assert len(audit) == 1

    def test_exchange_error_rejected_and_audited(self, db, live_env, monkeypatch):
        user, account, pair, connection = live_env

        class FailingClient:
            def create_spot_order(self, *args, **kwargs):
                raise RuntimeError("insufficient balance on exchange")

        monkeypatch.setattr(live_engine, "get_client", lambda conn: FailingClient())
        order = live_engine.create_pending_order(
            db, account, connection, user.id, pair, side="buy", order_type="market", quote_amount=Decimal("100")
        )
        db.commit()
        token = order.confirmation_token
        with pytest.raises(LiveTradingError, match="exchange rejected"):
            live_engine.confirm_and_execute(db, account, user.id, order.id, token)
        db.refresh(order)
        assert order.status == "rejected"
        logs = db.execute(select(AuditLog).where(AuditLog.action == "live_order_exchange_error")).scalars().all()
        assert logs

    def test_preflight_failures_reject_before_exchange(self, db, live_env, monkeypatch):
        user, account, pair, connection = live_env
        monkeypatch.setattr(settings, "live_max_order_usdt", Decimal("50"))

        class ShouldNotBeCalled:
            def create_spot_order(self, *args, **kwargs):
                raise AssertionError("exchange must not be called")

        monkeypatch.setattr(live_engine, "get_client", lambda conn: ShouldNotBeCalled())
        order = live_engine.create_pending_order(
            db, account, connection, user.id, pair, side="buy", order_type="market", quote_amount=Decimal("100")
        )
        db.commit()
        token = order.confirmation_token
        with pytest.raises(LiveTradingError, match="preflight checks failed"):
            live_engine.confirm_and_execute(db, account, user.id, order.id, token)
        db.refresh(order)
        assert order.status == "rejected"


class TestAPI:
    def test_activate_requires_exact_phrase(self, client, auth_headers):
        resp = client.post("/api/v1/live/activate", headers=auth_headers, json={"confirmation_phrase": "yes"})
        assert resp.status_code == 400
        assert "ENABLE LIVE SPOT TRADING" in resp.json()["detail"]

    def test_activate_blocked_when_globally_disabled(self, client, auth_headers, monkeypatch):
        monkeypatch.setattr(settings, "live_trading_enabled", False)
        resp = client.post(
            "/api/v1/live/activate", headers=auth_headers, json={"confirmation_phrase": "ENABLE LIVE SPOT TRADING"}
        )
        assert resp.status_code == 400
        assert "disabled" in resp.json()["detail"]

    def test_status_defaults_locked(self, client, auth_headers, monkeypatch):
        monkeypatch.setattr(settings, "live_trading_enabled", False)
        resp = client.get("/api/v1/live/status", headers=auth_headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["globally_enabled"] is False
        assert body["account_trading_enabled"] is False

    def test_create_connection_never_returns_secrets(self, client, auth_headers):
        resp = client.post(
            "/api/v1/live/connections",
            headers=auth_headers,
            json={"exchange_id": "binance", "label": "test", "api_key": "abc12345678", "api_secret": "xyz98765432"},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert "api_key" not in body and "api_secret" not in body
        assert body["status"] == "unverified"

    def test_order_flow_requires_confirmation(self, client, auth_headers, db, clean_market_tables, monkeypatch):
        monkeypatch.setattr(settings, "live_trading_enabled", True)
        user_email_resp = client.get("/api/v1/auth/me", headers=auth_headers)
        from app.db.models import Cryptocurrency

        email = user_email_resp.json()["email"]
        user = db.scalar(select(User).where(User.email == email))
        account = live_engine.get_live_account(db, user.id)
        account.trading_enabled = True
        coin = Cryptocurrency(coingecko_id="api-lv", symbol="APL", name="Api Live Coin", market_cap_rank=6, is_eligible=True)
        db.add(coin)
        db.flush()
        pair = TradingPair(exchange_id="binance", symbol="APL/USDT", base_symbol="APL", quote_symbol="USDT",
                           cryptocurrency_id=coin.id, is_eligible=True, min_notional=Decimal("5"))
        db.add(pair)
        db.flush()
        db.add(MarketSnapshot(trading_pair_id=pair.id, price=Decimal("50"), volume_24h=Decimal("20000000"),
                              snapshot_at=datetime.now(timezone.utc)))
        connection = live_engine.add_connection(db, user.id, "binance", "api-test", "key12345678", "secret87654321")
        connection.status = "verified"
        db.commit()

        resp = client.post(
            "/api/v1/live/orders",
            headers=auth_headers,
            json={"pair_id": str(pair.id), "side": "buy", "order_type": "market", "quote_amount": "100"},
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["confirmation_token"]
        assert "Confirm" in body["message"]

        class FakeClient:
            def create_spot_order(self, symbol, side, order_type, amount, price=None, params=None):
                return {"id": "EX-1", "status": "closed", "filled": amount, "average": 50.0}

        monkeypatch.setattr(live_engine, "get_client", lambda conn: FakeClient())
        confirm = client.post(
            f"/api/v1/live/orders/{body['order_id']}/confirm",
            headers=auth_headers,
            json={"confirmation_token": body["confirmation_token"]},
        )
        assert confirm.status_code == 200
        assert confirm.json()["status"] == "filled"
        assert confirm.json()["exchange_order_id"] == "EX-1"

    def test_orders_require_account_activation(self, client, auth_headers, db, clean_market_tables, monkeypatch):
        monkeypatch.setattr(settings, "live_trading_enabled", True)
        from app.db.models import Cryptocurrency

        user_email_resp = client.get("/api/v1/auth/me", headers=auth_headers)
        email = user_email_resp.json()["email"]
        user = db.scalar(select(User).where(User.email == email))
        account = live_engine.get_live_account(db, user.id)
        assert account.trading_enabled is False
        coin = Cryptocurrency(coingecko_id="api-lv2", symbol="AP2", name="Api Two", market_cap_rank=7, is_eligible=True)
        db.add(coin)
        db.flush()
        pair = TradingPair(exchange_id="binance", symbol="AP2/USDT", base_symbol="AP2", quote_symbol="USDT",
                           cryptocurrency_id=coin.id, is_eligible=True, min_notional=Decimal("5"))
        db.add(pair)
        db.flush()
        db.add(MarketSnapshot(trading_pair_id=pair.id, price=Decimal("50"), volume_24h=Decimal("20000000"),
                              snapshot_at=datetime.now(timezone.utc)))
        live_engine.add_connection(db, user.id, "binance", "t", "key12345678", "secret87654321")
        db.commit()
        resp = client.post(
            "/api/v1/live/orders",
            headers=auth_headers,
            json={"pair_id": str(pair.id), "side": "buy", "order_type": "market", "quote_amount": "100"},
        )
        assert resp.status_code == 400
        assert "not activated" in resp.json()["detail"]
