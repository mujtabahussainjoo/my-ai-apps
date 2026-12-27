from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import CurrentUser, DbSession
from app.db.models import (
    Account,
    AuditLog,
    ExchangeConnection,
    LiveOrder,
    LiveTrade,
    TradingPair,
)
from app.schemas.live import (
    ActivationRequest,
    ConfirmationOut,
    ConfirmationRequest,
    ConnectionCreate,
    ConnectionOut,
    LiveOrderCreate,
    LiveOrderOut,
    LiveStatusOut,
    LiveTradeOut,
)
from app.services import live_engine, qualification
from app.services.live_engine import LiveTradingError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/live", tags=["live-trading"])

REQUIRED_CONFIRMATION_PHRASE = "ENABLE LIVE SPOT TRADING"


def _connection(db: DbSession, current_user, connection_id) -> ExchangeConnection:
    connection = db.get(ExchangeConnection, connection_id)
    if connection is None or connection.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Connection not found")
    return connection


@router.get("/status", response_model=LiveStatusOut)
def live_status(db: DbSession, current_user: CurrentUser) -> LiveStatusOut:
    account = live_engine.get_live_account(db, current_user.id)
    connections = (
        db.execute(
            select(ExchangeConnection).where(ExchangeConnection.user_id == current_user.id)
        )
        .scalars()
        .all()
    )
    return LiveStatusOut(
        globally_enabled=settings.live_trading_enabled,
        account_trading_enabled=account.trading_enabled,
        confirmation_required=settings.live_trade_confirmation_required,
        max_order_usdt=live_engine._dec(settings.live_max_order_usdt),
        connections=[ConnectionOut.model_validate(c) for c in connections],
    )


@router.get("/qualification")
def qualification_status(db: DbSession, current_user: CurrentUser) -> dict:
    return qualification.evaluate_qualification(db, current_user.id)


@router.post("/activate")
def activate(payload: ActivationRequest, db: DbSession, current_user: CurrentUser) -> dict:
    if payload.confirmation_phrase.strip().upper() != REQUIRED_CONFIRMATION_PHRASE:
        raise HTTPException(
            status_code=400,
            detail=f'You must type exactly: "{REQUIRED_CONFIRMATION_PHRASE}"',
        )
    if not settings.live_trading_enabled:
        raise HTTPException(
            status_code=400,
            detail="Live trading is disabled in server configuration (LIVE_TRADING_ENABLED). Enable it in .env first.",
        )
    qual = qualification.evaluate_qualification(db, current_user.id)
    if not qual["qualified"]:
        raise HTTPException(status_code=400, detail=qualification.failed_checks_summary(qual))
    account = live_engine.get_live_account(db, current_user.id)
    account.trading_enabled = True
    db.add(
        AuditLog(
            user_id=current_user.id, action="live_trading_activated", entity_type="account", entity_id=str(account.id)
        )
    )
    db.commit()
    return {"trading_enabled": True, "warning": "Live orders will now require two-step confirmation"}


@router.post("/deactivate")
def deactivate(db: DbSession, current_user: CurrentUser) -> dict:
    account = live_engine.get_live_account(db, current_user.id)
    account.trading_enabled = False
    db.add(
        AuditLog(
            user_id=current_user.id, action="live_trading_deactivated", entity_type="account", entity_id=str(account.id)
        )
    )
    db.commit()
    return {"trading_enabled": False}


@router.post("/connections", response_model=ConnectionOut, status_code=status.HTTP_201_CREATED)
def create_connection(payload: ConnectionCreate, db: DbSession, current_user: CurrentUser) -> ConnectionOut:
    if payload.exchange_id not in _known_spot_exchanges():
        raise HTTPException(status_code=400, detail=f"unsupported exchange id: {payload.exchange_id}")
    connection = live_engine.add_connection(
        db,
        current_user.id,
        payload.exchange_id,
        payload.label,
        payload.api_key,
        payload.api_secret,
        payload.passphrase,
    )
    db.commit()
    db.refresh(connection)
    return ConnectionOut.model_validate(connection)


def _known_spot_exchanges() -> set[str]:
    import ccxt

    spot_exchanges = set()
    for name in ccxt.exchanges:
        module = getattr(ccxt, name, None)
        if module is not None and getattr(module, "has", {}).get("spot"):
            spot_exchanges.add(name)
    return spot_exchanges or set(ccxt.exchanges)


@router.post("/connections/{connection_id}/verify", response_model=dict)
def verify_connection(connection_id: str, db: DbSession, current_user: CurrentUser) -> dict:
    connection = _connection(db, current_user, connection_id)
    result = live_engine.verify_connection(db, connection)
    db.commit()
    return result


@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(connection_id: str, db: DbSession, current_user: CurrentUser) -> None:
    connection = _connection(db, current_user, connection_id)
    connection.is_active = False
    db.delete(connection)
    db.commit()


@router.post("/orders", response_model=ConfirmationOut, status_code=status.HTTP_201_CREATED)
def create_live_order(payload: LiveOrderCreate, db: DbSession, current_user: CurrentUser) -> ConfirmationOut:
    account = live_engine.get_live_account(db, current_user.id)
    connection = (
        db.execute(
            select(ExchangeConnection)
            .where(ExchangeConnection.user_id == current_user.id, ExchangeConnection.is_active.is_(True))
            .order_by(ExchangeConnection.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if connection is None:
        raise HTTPException(status_code=400, detail="No exchange connection configured")
    pair = db.get(TradingPair, payload.pair_id)
    if pair is None:
        raise HTTPException(status_code=404, detail="Trading pair not found")
    try:
        order = live_engine.create_pending_order(
            db,
            account,
            connection,
            current_user.id,
            pair,
            side=payload.side,
            order_type=payload.order_type,
            quantity_base=payload.quantity_base,
            quote_amount=payload.quote_amount,
            limit_price=payload.limit_price,
            stop_loss=payload.stop_loss,
            take_profit=payload.take_profit,
            recommendation_id=payload.recommendation_id,
        )
        db.commit()
    except LiveTradingError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ConfirmationOut(
        order_id=order.id,
        confirmation_token=order.confirmation_token,
        message=(
            f"Order staged: {order.side} {order.quantity_base} {order.symbol}. "
            f"Confirm within {live_engine.CONFIRMATION_WINDOW_SECONDS}s by posting the token to /live/orders/{order.id}/confirm."
        ),
    )


@router.post("/orders/{order_id}/confirm", response_model=LiveOrderOut)
def confirm_live_order(order_id: str, payload: ConfirmationRequest, db: DbSession, current_user: CurrentUser) -> LiveOrderOut:
    account = live_engine.get_live_account(db, current_user.id)
    try:
        order = live_engine.confirm_and_execute(db, account, current_user.id, order_id, payload.confirmation_token)
        db.commit()
        db.refresh(order)
        return LiveOrderOut.model_validate(order)
    except LiveTradingError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/orders", response_model=list[LiveOrderOut])
def list_live_orders(
    db: DbSession, current_user: CurrentUser, limit: int = Query(100, ge=1, le=500)
) -> list[LiveOrderOut]:
    rows = (
        db.execute(
            select(LiveOrder)
            .where(LiveOrder.user_id == current_user.id)
            .order_by(LiveOrder.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [LiveOrderOut.model_validate(r) for r in rows]


@router.get("/trades", response_model=list[LiveTradeOut])
def list_live_trades(db: DbSession, current_user: CurrentUser, limit: int = Query(100, ge=1, le=500)) -> list[LiveTradeOut]:
    rows = (
        db.execute(
            select(LiveTrade)
            .where(LiveTrade.account_id.in_(
                select(Account.id).where(Account.user_id == current_user.id)
            ))
            .order_by(LiveTrade.closed_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [LiveTradeOut.model_validate(r) for r in rows]
