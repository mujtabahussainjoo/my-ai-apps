from __future__ import annotations

import logging
from decimal import ROUND_DOWN, Decimal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession
from app.db.models import (
    Account,
    DemoOrder,
    DemoPosition,
    DemoTrade,
    ExitReason,
    OrderStatus,
    OrderType,
    PositionStatus,
)
from app.schemas.trading import (
    AccountOut,
    ExecuteRecommendationRequest,
    OrderOut,
    PlaceOrderRequest,
    PositionOut,
    TradeOut,
    ValuationOut,
)
from app.services import demo_engine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/demo", tags=["demo-trading"])


def _account(db: DbSession, current_user) -> Account:
    return demo_engine.get_account(db, current_user.id, "demo")


@router.get("/account", response_model=AccountOut)
def get_account(db: DbSession, current_user: CurrentUser) -> AccountOut:
    return AccountOut.model_validate(_account(db, current_user))


class AgentModeRequest(BaseModel):
    enabled: bool


@router.get("/agent-mode")
def get_agent_mode(db: DbSession, current_user: CurrentUser) -> dict:
    return {"auto_trade": _account(db, current_user).auto_trade}


@router.post("/agent-mode")
def set_agent_mode(payload: AgentModeRequest, db: DbSession, current_user: CurrentUser) -> dict:
    from app.db.models import AuditLog

    account = _account(db, current_user)
    account.auto_trade = payload.enabled
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="agent_mode_" + ("enabled" if payload.enabled else "disabled"),
            entity_type="account",
            entity_id=str(account.id),
        )
    )
    db.commit()
    return {
        "auto_trade": payload.enabled,
        "message": (
            "Agent trading ON — the AI will automatically take demo trades from its TA analysis."
            if payload.enabled
            else "Agent trading OFF — you take trades manually."
        ),
    }


@router.get("/agent-status")
def agent_status(db: DbSession, current_user: CurrentUser) -> dict:
    from datetime import timedelta

    from sqlalchemy import func, select

    from app.db.models import AgentRun, DemoPosition, DemoTrade, TradeReview
    from app.services.agent_runtime import get_params, get_state
    from app.services.demo_engine import portfolio_valuation

    account = _account(db, current_user)
    state = get_state(db, current_user.id)
    params = get_params(db, current_user.id)
    valuation = portfolio_valuation(db, account)

    agent_trades = (
        db.execute(
            select(DemoTrade)
            .where(DemoTrade.account_id == account.id, DemoTrade.taken_by == "agent")
            .order_by(DemoTrade.closed_at.desc())
        )
        .scalars()
        .all()
    )
    wins = sum(1 for t in agent_trades if Decimal(str(t.net_pnl)) > 0)
    fees = sum((Decimal(str(t.fees)) for t in agent_trades), Decimal(0))

    reviews = (
        db.execute(
            select(TradeReview)
            .where(TradeReview.user_id == current_user.id)
            .order_by(TradeReview.created_at.desc())
            .limit(3)
        )
        .scalars()
        .all()
    )
    last_run = (
        db.execute(select(AgentRun).order_by(AgentRun.started_at.desc()).limit(1))
        .scalars()
        .first()
    )
    open_positions = (
        db.execute(
            select(func.count())
            .select_from(DemoPosition)
            .where(DemoPosition.account_id == account.id, DemoPosition.status == "open")
        ).scalar()
        or 0
    )
    decisions = (last_run.summary.get("decisions") if last_run and last_run.summary else []) or []

    return {
        "state": state.state,
        "paused_reason": state.paused_reason if state.state == "paused" else None,
        "state_updated_at": state.updated_at.isoformat() if state.updated_at else None,
        "auto_trade": account.auto_trade,
        "current_balance": valuation["cash_balance"],
        "total_value": valuation["total_value"],
        "open_positions": open_positions,
        "agent_trades": len(agent_trades),
        "agent_wins": wins,
        "agent_win_rate": round(Decimal(wins) / Decimal(len(agent_trades)) * 100, 1) if agent_trades else None,
        "fees_paid": round(fees, 4),
        "strategy_params": {
            "min_confidence_trade": float(params.min_confidence_trade),
            "min_risk_reward_ratio": float(params.min_risk_reward_ratio),
            "trailing_stop_pct": float(params.trailing_stop_pct),
            "risk_per_trade_pct": float(params.risk_per_trade_pct),
            "version": params.version,
        },
        "last_decisions": decisions[:5],
        "last_reviews": [
            {
                "symbol": r.symbol,
                "win": r.win,
                "net_pnl": str(r.net_pnl),
                "lesson": r.lesson,
                "created_at": r.created_at.isoformat(),
            }
            for r in reviews
        ],
    }


@router.post("/agent-control")
def agent_control(payload: AgentModeRequest, db: DbSession, current_user: CurrentUser) -> dict:
    from app.db.models import AuditLog
    from app.services.agent_runtime import set_state

    action = "enabled" if payload.enabled else "disabled"
    state = "running" if payload.enabled else "paused"
    row = set_state(db, current_user.id, state)
    db.add(
        AuditLog(
            user_id=current_user.id,
            action=f"agent_{action}",
            entity_type="agent_state",
            entity_id=str(row.id),
        )
    )
    db.commit()
    return {
        "state": row.state,
        "message": {
            "running": "Agent RUNNING — it scans, decides, executes and manages positions autonomously. Kill-switch counters reset from now: only trades closed after this resume are judged against the loss-streak and daily-loss protections.",
            "paused": "Agent PAUSED — no new trades will open. Existing positions keep their stop-loss protection.",
        }[row.state],
    }


@router.get("/portfolio", response_model=ValuationOut)
def get_portfolio(db: DbSession, current_user: CurrentUser) -> ValuationOut:
    account = _account(db, current_user)
    valuation = demo_engine.portfolio_valuation(db, account)
    return ValuationOut(**valuation)


@router.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place_order(payload: PlaceOrderRequest, db: DbSession, current_user: CurrentUser) -> OrderOut:
    account = _account(db, current_user)
    try:
        order = demo_engine.place_order(
            db,
            account,
            user_id=current_user.id,
            pair_id=payload.pair_id,
            side=payload.side,
            order_type=payload.order_type,
            quantity_base=payload.quantity_base,
            quote_amount=payload.quote_amount,
            limit_price=payload.limit_price,
            stop_loss=payload.stop_loss,
            take_profit=payload.take_profit,
            recommendation_id=payload.recommendation_id,
            taken_by=payload.taken_by,
        )
        db.commit()
        db.refresh(order)
        return OrderOut.model_validate(order)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/execute-recommendation", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def execute_recommendation(
    payload: ExecuteRecommendationRequest, db: DbSession, current_user: CurrentUser
) -> OrderOut:
    account = _account(db, current_user)
    try:
        order = demo_engine.execute_recommendation(db, account, current_user.id, payload.recommendation_id)
        db.commit()
        db.refresh(order)
        return OrderOut.model_validate(order)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/orders", response_model=list[OrderOut])
def list_orders(
    db: DbSession,
    current_user: CurrentUser,
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=500),
) -> list[OrderOut]:
    account = _account(db, current_user)
    query = select(DemoOrder).where(DemoOrder.account_id == account.id)
    if status_filter:
        try:
            query = query.where(DemoOrder.status == OrderStatus(status_filter))
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid status filter") from None
    rows = db.execute(query.order_by(DemoOrder.created_at.desc()).limit(limit)).scalars().all()
    return [OrderOut.model_validate(r) for r in rows]


@router.delete("/orders/{order_id}", response_model=OrderOut)
def cancel_order(order_id: str, db: DbSession, current_user: CurrentUser) -> OrderOut:
    account = _account(db, current_user)
    try:
        order = demo_engine.cancel_order(db, account, order_id)
        db.commit()
        db.refresh(order)
        return OrderOut.model_validate(order)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/positions", response_model=list[PositionOut])
def list_positions(
    db: DbSession,
    current_user: CurrentUser,
    open_only: bool = Query(True),
) -> list[PositionOut]:
    account = _account(db, current_user)
    query = select(DemoPosition).where(DemoPosition.account_id == account.id)
    if open_only:
        query = query.where(DemoPosition.status == PositionStatus.open)
    rows = db.execute(query.order_by(DemoPosition.opened_at.desc()).limit(200)).scalars().all()
    out = []
    for position in rows:
        data = PositionOut.model_validate(position)
        if position.status == PositionStatus.open:
            price = demo_engine.get_latest_price(db, position.trading_pair_id)
            if price is not None:
                mark = demo_engine._dec(price)
                qty = demo_engine._dec(position.quantity_base)
                data.mark_price = mark
                data.value = demo_engine._q(qty * mark)
                data.unrealized_pnl = demo_engine._q((mark - demo_engine._dec(position.avg_entry_price)) * qty)
        out.append(data)
    return out


@router.post("/positions/{position_id}/close", response_model=TradeOut)
def close_position(position_id: str, db: DbSession, current_user: CurrentUser) -> TradeOut:
    account = _account(db, current_user)
    position = db.get(DemoPosition, position_id)
    if position is None or position.account_id != account.id:
        raise HTTPException(status_code=404, detail="Position not found")
    if position.status != PositionStatus.open:
        raise HTTPException(status_code=400, detail="Position already closed")
    price = demo_engine.get_latest_price(db, position.trading_pair_id)
    if price is None:
        raise HTTPException(status_code=400, detail="No market price available to close position")
    fee_rate, slippage_rate = demo_engine.get_fee_and_slippage(db, account)
    fill_price = (price * (1 - slippage_rate)).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    trade = demo_engine._position_exit(db, account, position, fill_price, ExitReason.manual)
    db.commit()
    db.refresh(trade)
    return TradeOut.model_validate(trade)


@router.get("/trades", response_model=list[TradeOut])
def list_trades(db: DbSession, current_user: CurrentUser, limit: int = Query(100, ge=1, le=500)) -> list[TradeOut]:
    account = _account(db, current_user)
    rows = (
        db.execute(
            select(DemoTrade)
            .where(DemoTrade.account_id == account.id)
            .order_by(DemoTrade.closed_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [TradeOut.model_validate(r) for r in rows]
