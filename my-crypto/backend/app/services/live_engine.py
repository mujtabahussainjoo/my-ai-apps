from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import decrypt_secret, encrypt_secret
from app.db.models import (
    Account,
    AuditLog,
    ExchangeConnection,
    ExitReason,
    LiveOrder,
    LiveTrade,
    MarketSnapshot,
    OrderSide,
    OrderStatus,
    OrderType,
    TradingPair,
)

logger = logging.getLogger(__name__)

ZERO = Decimal(0)
CONFIRMATION_WINDOW_SECONDS = 120


class LiveTradingError(Exception):
    pass


def _dec(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _q(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)


def add_connection(
    db: Session, user_id, exchange_id: str, label: str, api_key: str, api_secret: str, passphrase: str | None = None
) -> ExchangeConnection:
    connection = ExchangeConnection(
        user_id=user_id,
        exchange_id=exchange_id,
        label=label,
        api_key_encrypted=encrypt_secret(api_key),
        api_secret_encrypted=encrypt_secret(api_secret),
        passphrase_encrypted=encrypt_secret(passphrase) if passphrase else None,
        permissions_note="spot trade + read only; withdrawal permissions must not be granted",
        status="unverified",
    )
    db.add(connection)
    db.add(
        AuditLog(
            user_id=user_id,
            action="exchange_connection_added",
            entity_type="exchange_connection",
            details={"exchange_id": exchange_id, "label": label},
        )
    )
    db.flush()
    return connection


def get_client(connection: ExchangeConnection):
    import ccxt

    from app.services.ccxt_client import ExchangeClient

    config = {
        "apiKey": decrypt_secret(connection.api_key_encrypted),
        "secret": decrypt_secret(connection.api_secret_encrypted),
        "enableRateLimit": True,
        "options": {"defaultType": "spot"},
    }
    if connection.passphrase_encrypted:
        config["password"] = decrypt_secret(connection.passphrase_encrypted)
    return ExchangeClient(connection.exchange_id, config=config)


def verify_connection(db: Session, connection: ExchangeConnection) -> dict:
    try:
        client = get_client(connection)
        balance = client.fetch_balance()
        connection.status = "verified"
        connection.last_checked_at = datetime.now(timezone.utc)
        usdt = (balance.get("total") or {}).get("USDT")
        db.add(
            AuditLog(
                user_id=connection.user_id,
                action="exchange_connection_verified",
                entity_type="exchange_connection",
                entity_id=str(connection.id),
                details={"usdt_balance": float(usdt) if usdt is not None else None},
            )
        )
        db.flush()
        return {"verified": True, "usdt_balance": float(usdt) if usdt is not None else None}
    except Exception as exc:
        connection.status = "failed"
        connection.last_checked_at = datetime.now(timezone.utc)
        db.add(
            AuditLog(
                user_id=connection.user_id,
                action="exchange_connection_verify_failed",
                entity_type="exchange_connection",
                entity_id=str(connection.id),
                details={"error": str(exc)[:500]},
            )
        )
        db.flush()
        return {"verified": False, "error": str(exc)[:300]}


def get_live_account(db: Session, user_id) -> Account:
    account = db.scalar(
        select(Account).where(Account.user_id == user_id, Account.account_type == "live")
    )
    if account is None:
        account = Account(
            user_id=user_id,
            account_type="live",
            base_currency="USDT",
            initial_balance=ZERO,
            current_balance=ZERO,
            trading_enabled=False,
        )
        db.add(account)
        db.flush()
    return account


def assert_live_trading_allowed(account: Account) -> None:
    if not settings.live_trading_enabled:
        raise LiveTradingError("Live trading is disabled globally (LIVE_TRADING_ENABLED=false)")
    if not account.trading_enabled:
        raise LiveTradingError("Live trading is not activated for this account")
    if not settings.live_trade_confirmation_required:
        logger.warning("live_trade_confirmation_required is disabled; orders still require two-step confirmation")


def preflight_checks(
    db: Session,
    account: Account,
    connection: ExchangeConnection,
    pair: TradingPair,
    side: str,
    quantity_base: Decimal,
    price: Decimal,
) -> list[str]:
    failures: list[str] = []
    try:
        assert_live_trading_allowed(account)
    except LiveTradingError as exc:
        failures.append(str(exc))

    if connection.status != "verified":
        failures.append("exchange connection not verified")

    max_order = _dec(settings.live_max_order_usdt)
    notional = quantity_base * price
    if notional > max_order:
        failures.append(f"order notional {notional:.2f} USDT exceeds live max {max_order} USDT")

    if not pair.is_spot:
        failures.append("pair is not a spot market")

    min_notional = pair.min_notional or Decimal("5")
    if notional < min_notional:
        failures.append(f"order notional {notional:.2f} below exchange minimum {min_notional}")

    snapshot = (
        db.execute(
            select(MarketSnapshot)
            .where(MarketSnapshot.trading_pair_id == pair.id)
            .order_by(MarketSnapshot.snapshot_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if snapshot is None:
        failures.append("no market data for pair; refusing to trade blind")
    else:
        volume = snapshot.volume_24h or ZERO
        if volume > 0 and notional > volume * Decimal("0.005"):
            failures.append("order exceeds 0.5% of 24h volume; liquidity insufficient")
        market_price = _dec(snapshot.price)
        drift = abs(market_price - price) / market_price if market_price else Decimal(1)
        if drift > Decimal("0.02"):
            failures.append(f"request price drifted {float(drift) * 100:.1f}% from market price")
    return failures


def _latest_pair_price(db: Session, pair_id) -> Decimal | None:
    price = (
        db.execute(
            select(MarketSnapshot.price)
            .where(MarketSnapshot.trading_pair_id == pair_id)
            .order_by(MarketSnapshot.snapshot_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    return _dec(price) if price is not None else None


def create_pending_order(
    db: Session,
    account: Account,
    connection: ExchangeConnection,
    user_id,
    pair: TradingPair,
    side: str,
    order_type: str,
    quantity_base: Decimal | None = None,
    quote_amount: Decimal | None = None,
    limit_price: Decimal | None = None,
    stop_loss: Decimal | None = None,
    take_profit: Decimal | None = None,
    recommendation_id=None,
) -> LiveOrder:
    assert_live_trading_allowed(account)
    if order_type not in ("market", "limit"):
        raise LiveTradingError("only market and limit spot orders are supported")
    pair_price = (
        db.execute(
            select(MarketSnapshot.price)
            .where(MarketSnapshot.trading_pair_id == pair.id)
            .order_by(MarketSnapshot.snapshot_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if pair_price is None:
        raise LiveTradingError("no market price available for pair")
    reference_price = _dec(limit_price) if limit_price else _dec(pair_price)
    if quantity_base is None:
        if quote_amount is None:
            raise LiveTradingError("quantity_base or quote_amount required")
        quantity_base = _q(_dec(quote_amount) / reference_price)
    quantity_base = _q(_dec(quantity_base))
    if quantity_base <= 0:
        raise LiveTradingError("quantity must be positive")

    token = uuid.uuid4().hex[:12].upper()
    order = LiveOrder(
        account_id=account.id,
        user_id=user_id,
        connection_id=connection.id,
        recommendation_id=recommendation_id,
        trading_pair_id=pair.id,
        symbol=pair.symbol,
        side=OrderSide(side),
        order_type=OrderType(order_type),
        status=OrderStatus.pending,
        requested_price=limit_price,
        quantity_base=quantity_base,
        stop_loss=stop_loss,
        take_profit=take_profit,
        confirmation_token=token,
    )
    db.add(order)
    db.add(
        AuditLog(
            user_id=user_id,
            action="live_order_created",
            entity_type="live_order",
            entity_id=str(order.id),
            details={"symbol": pair.symbol, "side": side, "quantity_base": float(quantity_base)},
        )
    )
    db.flush()
    return order


def confirm_and_execute(
    db: Session, account: Account, user_id, order_id, confirmation_token: str
) -> LiveOrder:
    order = db.get(LiveOrder, order_id)
    if order is None or order.user_id != user_id:
        raise LiveTradingError("order not found")
    if order.status != OrderStatus.pending:
        raise LiveTradingError(f"order cannot be confirmed in status {order.status}")
    if not order.confirmation_token or confirmation_token.strip().upper() != order.confirmation_token:
        raise LiveTradingError("invalid confirmation token")
    created_at = order.created_at if order.created_at.tzinfo else order.created_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created_at > timedelta(seconds=CONFIRMATION_WINDOW_SECONDS):
        order.status = OrderStatus.cancelled
        db.flush()
        raise LiveTradingError("confirmation window expired; order cancelled")

    pair = db.get(TradingPair, order.trading_pair_id)
    connection = db.get(ExchangeConnection, order.connection_id)
    reference_price = (
        _dec(order.requested_price)
        if order.requested_price
        else _latest_pair_price(db, order.trading_pair_id) or Decimal(1)
    )
    failures = preflight_checks(
        db,
        account,
        connection,
        pair,
        order.side.value if hasattr(order.side, "value") else str(order.side),
        _dec(order.quantity_base),
        reference_price,
    )
    if failures:
        order.status = OrderStatus.rejected
        order.exchange_response = {"preflight_failures": failures}
        db.add(
            AuditLog(
                user_id=user_id,
                action="live_order_rejected_preflight",
                entity_type="live_order",
                entity_id=str(order.id),
                details={"failures": failures},
            )
        )
        db.flush()
        raise LiveTradingError("preflight checks failed: " + "; ".join(failures))

    client = get_client(connection)
    try:
        response = client.create_spot_order(
            order.symbol,
            order.side.value if hasattr(order.side, "value") else str(order.side),
            order.order_type.value if hasattr(order.order_type, "value") else str(order.order_type),
            float(order.quantity_base),
            float(order.requested_price) if order.requested_price else None,
        )
    except Exception as exc:
        order.status = OrderStatus.rejected
        order.exchange_response = {"error": str(exc)[:500]}
        db.add(
            AuditLog(
                user_id=user_id,
                action="live_order_exchange_error",
                entity_type="live_order",
                entity_id=str(order.id),
                details={"error": str(exc)[:500]},
            )
        )
        db.flush()
        raise LiveTradingError(f"exchange rejected order: {exc}") from exc

    order.exchange_order_id = str(response.get("id")) if response.get("id") else None
    order.exchange_response = {"id": response.get("id"), "status": response.get("status"), "symbol": response.get("symbol")}
    order.status = OrderStatus.open
    order.confirmed_at = datetime.now(timezone.utc)
    if response.get("status") in ("closed", "filled") or response.get("filled"):
        _record_fill(db, order, response)
    db.add(
        AuditLog(
            user_id=user_id,
            action="live_order_executed",
            entity_type="live_order",
            entity_id=str(order.id),
            details={
                "exchange_order_id": order.exchange_order_id,
                "symbol": order.symbol,
                "side": str(order.side),
            },
        )
    )
    db.flush()
    return order


def _record_fill(db: Session, order: LiveOrder, response: dict) -> None:
    filled = response.get("filled") or order.quantity_base
    price = response.get("average") or response.get("price") or order.requested_price
    fee = response.get("fee")
    fee_value = ZERO
    if isinstance(fee, dict) and fee.get("cost") is not None:
        fee_value = _dec(fee["cost"])
    order.status = OrderStatus.filled
    order.filled_price = _dec(price)
    order.filled_quantity_base = _dec(filled)
    order.quote_amount = _q(_dec(filled) * _dec(price)) if price else None
    order.fee = fee_value
    order.filled_at = datetime.now(timezone.utc)
    # Only sells close a round-trip; a buy fill is an entry, not a trade.
    if order.side != OrderSide.sell:
        return
    basis = _avg_buy_basis(db, order)
    entry = basis if basis is not None else _dec(price)
    gross_pnl = _dec(filled) * (_dec(price) - entry)
    net_pnl = gross_pnl - fee_value
    db.add(
        LiveTrade(
            account_id=order.account_id,
            order_id=order.id,
            position_key=order.symbol,
            symbol=order.symbol,
            side=order.side,
            entry_price=entry,
            exit_price=_dec(price),
            quantity_base=_dec(filled),
            gross_pnl=gross_pnl,
            fees=fee_value,
            net_pnl=net_pnl,
            pnl_pct=(net_pnl / (entry * _dec(filled)) * 100) if entry > 0 and filled else ZERO,
            exit_reason=ExitReason.manual,
            opened_at=order.created_at,
            closed_at=datetime.now(timezone.utc),
        )
    )


def _avg_buy_basis(db: Session, order: LiveOrder) -> Decimal | None:
    """Average filled price of prior filled BUY orders for the same account/symbol."""
    rows = (
        db.execute(
            select(LiveOrder.filled_price, LiveOrder.filled_quantity_base)
            .where(
                LiveOrder.account_id == order.account_id,
                LiveOrder.symbol == order.symbol,
                LiveOrder.side == OrderSide.buy,
                LiveOrder.status == OrderStatus.filled,
                LiveOrder.filled_price.isnot(None),
            )
            .order_by(LiveOrder.filled_at.asc())
        )
        .all()
    )
    if not rows:
        return None
    total_qty = sum((_dec(q) for _, q in rows), ZERO)
    if total_qty <= 0:
        return None
    cost = sum((_dec(p) * _dec(q) for p, q in rows), ZERO)
    return _q(cost / total_qty)


def sync_open_live_orders(db: Session) -> dict:
    orders = (
        db.execute(
            select(LiveOrder).where(
                LiveOrder.status == OrderStatus.open,
                LiveOrder.exchange_order_id.isnot(None),
            )
        )
        .scalars()
        .all()
    )
    synced = 0
    for order in orders:
        before = order.status
        try:
            sync_order_status(db, order)
        except Exception as exc:
            logger.warning("live order sync failed for %s: %s", order.id, exc)
            continue
        if order.status != before:
            synced += 1
    db.commit()
    return {"orders_checked": len(orders), "orders_updated": synced}


def sync_order_status(db: Session, order: LiveOrder) -> LiveOrder:
    if order.status not in (OrderStatus.open,) or not order.exchange_order_id:
        return order
    connection = db.get(ExchangeConnection, order.connection_id)
    client = get_client(connection)
    try:
        remote = client.fetch_order(order.exchange_order_id, order.symbol)
    except Exception as exc:
        logger.warning("live order status fetch failed: %s", exc)
        return order
    remote_status = remote.get("status")
    if remote_status in ("closed", "filled", "canceled", "cancelled"):
        if remote_status in ("closed", "filled"):
            _record_fill(db, order, remote)
        else:
            order.status = OrderStatus.cancelled
    db.flush()
    return order
