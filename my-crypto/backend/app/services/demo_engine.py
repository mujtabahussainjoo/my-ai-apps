from __future__ import annotations

import logging
from datetime import UTC, datetime, timezone
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_redis
from app.db.session import SessionLocal
from app.db.models import (
    Account,
    DemoOrder,
    DemoPosition,
    DemoTrade,
    ExitReason,
    MarketCandle,
    MarketSnapshot,
    OrderSide,
    OrderStatus,
    OrderType,
    PositionStatus,
    RecommendationAction,
    TradeRecommendation,
    TradingPair,
)
from app.services import fx

logger = logging.getLogger(__name__)

ZERO = Decimal(0)
DUST = Decimal("0.00000001")
_MIN_ORDER_QUOTE = Decimal(5)
HUNDRED = Decimal(100)


def _dec(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _q(value: Decimal, places: str = "0.00000001") -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_DOWN)


def get_latest_price(db: Session, pair_id) -> Decimal | None:
    cached = get_redis().get(f"price:{pair_id}")
    if cached:
        try:
            return Decimal(cached)
        except Exception:
            pass
    snapshot = (
        db.execute(
            select(MarketSnapshot)
            .where(MarketSnapshot.trading_pair_id == pair_id)
            .order_by(MarketSnapshot.snapshot_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if snapshot:
        return _dec(snapshot.price)
    candle = (
        db.execute(
            select(MarketCandle)
            .where(MarketCandle.trading_pair_id == pair_id)
            .order_by(MarketCandle.open_time.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if candle:
        return _dec(candle.close)
    return None


def get_fee_and_slippage(db: Session, account: Account) -> tuple[Decimal, Decimal]:
    from app.agents.risk import get_risk_settings

    settings_row = get_risk_settings(db, account.user_id)
    return settings_row.taker_fee_bps / Decimal(10000), settings_row.slippage_bps / Decimal(10000)


def get_account(db: Session, user_id, account_type: str = "demo") -> Account:
    account = db.scalar(
        select(Account).where(Account.user_id == user_id, Account.account_type == account_type)
    )
    if account is None:
        from app.core.config import settings

        initial = _dec(settings.demo_initial_balance)
        account = Account(
            user_id=user_id,
            account_type=account_type,
            base_currency="USDT",
            initial_balance=initial,
            current_balance=initial,
        )
        db.add(account)
        db.flush()
    return account


def place_order(
    db: Session,
    account: Account,
    user_id,
    pair_id,
    side: str,
    order_type: str,
    quantity_base: Decimal | None = None,
    quote_amount: Decimal | None = None,
    limit_price: Decimal | None = None,
    stop_loss: Decimal | None = None,
    take_profit: Decimal | None = None,
    recommendation_id=None,
    taken_by: str = "manual",
) -> DemoOrder:
    if taken_by not in ("manual", "agent"):
        raise ValueError("taken_by must be manual or agent")
    pair = db.get(TradingPair, pair_id)
    if pair is None:
        raise ValueError("Trading pair not found")
    side = OrderSide(side)
    order_type = OrderType(order_type)

    price = get_latest_price(db, pair.id)
    if price is None:
        raise ValueError("No market price available for pair; cannot price order")

    if quantity_base is None and quote_amount is None:
        raise ValueError("Either quantity_base or quote_amount is required")
    if quantity_base is None:
        quantity_base = _q(_dec(quote_amount) / price)
    quantity_base = _q(_dec(quantity_base))
    if quantity_base <= DUST:
        raise ValueError("Order quantity too small")
    if order_type == OrderType.limit:
        if limit_price is None:
            raise ValueError("limit_price required for limit orders")
        limit_price = _dec(limit_price)
        if limit_price <= 0:
            raise ValueError("limit_price must be positive")

    fee_rate, slippage_rate = get_fee_and_slippage(db, account)
    if side == OrderSide.buy:
        reference_price = limit_price if order_type == OrderType.limit else price
        estimated_quote = quantity_base * reference_price
        fee = _q(estimated_quote * fee_rate)
        total_needed = estimated_quote + fee
        if total_needed > account.current_balance:
            raise ValueError(
                f"Insufficient balance: need {total_needed}, have {account.current_balance}"
            )
        if order_type == OrderType.limit:
            account.current_balance = _dec(account.current_balance) - total_needed
            account.locked_balance = _dec(account.locked_balance) + total_needed
    else:
        position = _open_position(db, account.id, pair.id)
        if position is None:
            raise ValueError("No open position to sell")
        if _dec(position.quantity_base) < quantity_base - DUST:
            raise ValueError("Insufficient position quantity to sell")

    order = DemoOrder(
        account_id=account.id,
        user_id=user_id,
        recommendation_id=recommendation_id,
        trading_pair_id=pair.id,
        symbol=pair.symbol,
        side=side,
        order_type=order_type,
        status=OrderStatus.pending if order_type == OrderType.limit else OrderStatus.open,
        requested_price=limit_price if order_type == OrderType.limit else price,
        quantity_base=quantity_base,
        stop_loss=stop_loss,
        take_profit=take_profit,
        time_in_force="GTC" if order_type == OrderType.limit else None,
        taken_by=taken_by,
    )
    db.add(order)
    db.flush()

    if order_type == OrderType.market:
        _fill_market_order(db, account, order, price, fee_rate, slippage_rate)
    return order


def _fill_market_order(db: Session, account: Account, order: DemoOrder, price: Decimal, fee_rate: Decimal, slippage_rate: Decimal) -> None:
    now = datetime.now(UTC)
    if order.side == OrderSide.buy:
        fill_price = _q(price * (1 + slippage_rate))
        quote_cost = _q(_dec(order.quantity_base) * fill_price)
        fee = _q(quote_cost * fee_rate)
        if quote_cost + fee > account.current_balance:
            order.status = OrderStatus.rejected
            db.flush()
            raise ValueError("Insufficient balance at fill time")
        account.current_balance = _dec(account.current_balance) - quote_cost - fee
        order.filled_price = fill_price
        order.filled_quantity_base = _dec(order.quantity_base)
        order.quote_amount = quote_cost
        order.fee = fee
        order.slippage_bps = (slippage_rate * 10000).quantize(Decimal("0.01"))
        order.status = OrderStatus.filled
        order.filled_at = now
        _apply_buy_to_position(db, account, order, fill_price, fee)
    else:
        position = _open_position(db, account.id, order.trading_pair_id)
        if position is None:
            order.status = OrderStatus.rejected
            db.flush()
            raise ValueError("No open position to sell")
        fill_price = _q(price * (1 - slippage_rate))
        sell_qty = min(_dec(order.quantity_base), _dec(position.quantity_base))
        proceeds = _q(sell_qty * fill_price)
        fee = _q(proceeds * fee_rate)
        cost_basis = _q(sell_qty * _dec(position.avg_entry_price))
        gross_pnl = proceeds - cost_basis
        net_pnl = gross_pnl - fee
        account.current_balance = _dec(account.current_balance) + proceeds - fee
        order.filled_price = fill_price
        order.filled_quantity_base = sell_qty
        order.quote_amount = proceeds
        order.fee = fee
        order.slippage_bps = (slippage_rate * 10000).quantize(Decimal("0.01"))
        order.status = OrderStatus.filled
        order.filled_at = now
        trade = DemoTrade(
            account_id=account.id,
            position_id=position.id,
            order_id=order.id,
            symbol=order.symbol,
            side=OrderSide.sell,
            entry_price=_dec(position.avg_entry_price),
            exit_price=fill_price,
            quantity_base=sell_qty,
            gross_pnl=gross_pnl,
            fees=fee,
            net_pnl=net_pnl,
            pnl_pct=(net_pnl / cost_basis * 100).quantize(Decimal("0.000001")) if cost_basis > 0 else ZERO,
            exit_reason=ExitReason.manual,
            opened_at=position.opened_at,
            closed_at=now,
        )
        db.add(trade)
        position.realized_pnl = _dec(position.realized_pnl) + net_pnl
        remaining = _dec(position.quantity_base) - sell_qty
        if remaining <= DUST:
            position.quantity_base = ZERO
            position.status = PositionStatus.closed
            position.closed_at = now
        else:
            position.quantity_base = _q(remaining)
    db.flush()


def _apply_buy_to_position(db: Session, account: Account, order: DemoOrder, fill_price: Decimal, fee: Decimal) -> None:
    position = _open_position(db, account.id, order.trading_pair_id)
    qty = _dec(order.quantity_base)
    cost = qty * fill_price + fee
    if position is None:
        position = DemoPosition(
            account_id=account.id,
            trading_pair_id=order.trading_pair_id,
            symbol=order.symbol,
            status=PositionStatus.open,
            quantity_base=qty,
            avg_entry_price=_q(cost / qty),
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
            recommendation_id=order.recommendation_id,
            taken_by=order.taken_by,
        )
        db.add(position)
    else:
        existing_qty = _dec(position.quantity_base)
        existing_cost = existing_qty * _dec(position.avg_entry_price)
        new_qty = existing_qty + qty
        position.avg_entry_price = _q((existing_cost + cost) / new_qty)
        position.quantity_base = _q(new_qty)
        if order.stop_loss:
            position.stop_loss = order.stop_loss
        if order.take_profit:
            position.take_profit = order.take_profit
        if order.recommendation_id and position.recommendation_id is None:
            position.recommendation_id = order.recommendation_id
    db.flush()


def _open_position(db: Session, account_id, pair_id) -> DemoPosition | None:
    return db.scalar(
        select(DemoPosition).where(
            DemoPosition.account_id == account_id,
            DemoPosition.trading_pair_id == pair_id,
            DemoPosition.status == PositionStatus.open,
        )
    )


def _reserve_amount(order: DemoOrder, fee_rate: Decimal) -> Decimal:
    return _q(_dec(order.quantity_base) * _dec(order.requested_price) * (1 + fee_rate))


def cancel_order(db: Session, account: Account, order_id) -> DemoOrder:
    order = db.get(DemoOrder, order_id)
    if order is None or order.account_id != account.id:
        raise ValueError("Order not found")
    if order.status not in (OrderStatus.pending, OrderStatus.open):
        raise ValueError(f"Order cannot be cancelled in status {order.status}")
    if order.side == OrderSide.buy and order.order_type == OrderType.limit:
        fee_rate, _ = get_fee_and_slippage(db, account)
        reserved = _reserve_amount(order, fee_rate)
        release = min(reserved, _dec(account.locked_balance))
        account.locked_balance = _dec(account.locked_balance) - release
        account.current_balance = _dec(account.current_balance) + release
    order.status = OrderStatus.cancelled
    db.flush()
    return order


def _position_exit(
    db: Session,
    account: Account,
    position: DemoPosition,
    fill_price: Decimal,
    exit_reason: ExitReason,
    quantity: Decimal | None = None,
) -> DemoTrade:
    sell_qty = min(_dec(quantity) if quantity else _dec(position.quantity_base), _dec(position.quantity_base))
    fee_rate, slippage_rate = get_fee_and_slippage(db, account)
    proceeds = _q(sell_qty * fill_price)
    fee = _q(proceeds * fee_rate)
    cost_basis = _q(sell_qty * _dec(position.avg_entry_price))
    gross_pnl = proceeds - cost_basis
    net_pnl = gross_pnl - fee
    order = DemoOrder(
        account_id=account.id,
        user_id=account.user_id,
        trading_pair_id=position.trading_pair_id,
        symbol=position.symbol,
        side=OrderSide.sell,
        order_type=OrderType.market,
        status=OrderStatus.filled,
        requested_price=fill_price,
        filled_price=fill_price,
        quantity_base=sell_qty,
        filled_quantity_base=sell_qty,
        quote_amount=proceeds,
        fee=fee,
        stop_loss=position.stop_loss,
        take_profit=position.take_profit,
        filled_at=datetime.now(timezone.utc),
        taken_by=position.taken_by,
    )
    db.add(order)
    db.flush()
    trade = DemoTrade(
        account_id=account.id,
        position_id=position.id,
        order_id=order.id,
        symbol=position.symbol,
        side=OrderSide.sell,
        entry_price=_dec(position.avg_entry_price),
        exit_price=fill_price,
        quantity_base=sell_qty,
        gross_pnl=gross_pnl,
        fees=fee,
        net_pnl=net_pnl,
        pnl_pct=(net_pnl / cost_basis * 100).quantize(Decimal("0.000001")) if cost_basis > 0 else ZERO,
        exit_reason=exit_reason,
        opened_at=position.opened_at,
        closed_at=datetime.now(timezone.utc),
        taken_by=position.taken_by,
    )
    rate = fx.get_usd_inr_rate_safe()
    if rate is not None:
        trade.fx_rate_usd_inr = Decimal(str(rate["rate"])).quantize(Decimal("0.0001"))
        trade.net_pnl_inr = (net_pnl * trade.fx_rate_usd_inr).quantize(Decimal("0.00000001"))
    db.add(trade)
    db.flush()
    if trade.taken_by == "agent":
        try:
            from app.services.agent_runtime import review_trade

            review_trade(db, trade)
        except Exception:
            logger.exception("trade review generation failed for %s", trade.id)
    account.current_balance = _dec(account.current_balance) + proceeds - fee
    position.realized_pnl = _dec(position.realized_pnl) + net_pnl
    remaining = _dec(position.quantity_base) - sell_qty
    if remaining <= DUST:
        position.quantity_base = ZERO
        position.status = PositionStatus.closed
        position.closed_at = datetime.now(UTC)
    else:
        position.quantity_base = _q(remaining)
    db.flush()
    return trade


def monitor_positions(db: Session) -> dict:
    accounts = db.execute(select(Account).where(Account.account_type == "demo")).scalars().all()
    filled_limits = 0
    stops = 0
    take_profits = 0
    for account in accounts:
        fee_rate, slippage_rate = get_fee_and_slippage(db, account)
        pending_limits = db.execute(
            select(DemoOrder).where(
                DemoOrder.account_id == account.id,
                DemoOrder.order_type == OrderType.limit,
                DemoOrder.status.in_([OrderStatus.pending, OrderStatus.open]),
            )
        ).scalars().all()
        for order in pending_limits:
            price = get_latest_price(db, order.trading_pair_id)
            if price is None:
                continue
            limit = _dec(order.requested_price)
            triggered = (
                order.side == OrderSide.buy and price <= limit
            ) or (
                order.side == OrderSide.sell and price >= limit
            )
            if not triggered:
                continue
            if order.side == OrderSide.buy:
                fill_price = _q(min(limit, price) * (1 + slippage_rate))
                quote_cost = _q(_dec(order.quantity_base) * fill_price)
                fee = _q(quote_cost * fee_rate)
                total_cost = quote_cost + fee
                reserved = _reserve_amount(order, fee_rate)
                available_locked = min(reserved, _dec(account.locked_balance))
                shortfall = total_cost - available_locked
                if shortfall > _dec(account.current_balance):
                    order.status = OrderStatus.rejected
                    account.locked_balance = _dec(account.locked_balance) - available_locked
                    account.current_balance = _dec(account.current_balance) + available_locked
                    continue
                account.locked_balance = _dec(account.locked_balance) - available_locked
                if shortfall > 0:
                    account.current_balance = _dec(account.current_balance) - shortfall
                elif shortfall < 0:
                    account.current_balance = _dec(account.current_balance) + (-shortfall)
                order.filled_price = fill_price
                order.filled_quantity_base = _dec(order.quantity_base)
                order.quote_amount = quote_cost
                order.fee = fee
                order.slippage_bps = (slippage_rate * 10000).quantize(Decimal("0.01"))
                order.status = OrderStatus.filled
                order.filled_at = datetime.now(UTC)
                _apply_buy_to_position(db, account, order, fill_price, fee)
            else:
                position = _open_position(db, account.id, order.trading_pair_id)
                if position is None:
                    order.status = OrderStatus.cancelled
                    continue
                fill_price = _q(max(limit, price) * (1 - slippage_rate))
                sell_qty = min(_dec(order.quantity_base), _dec(position.quantity_base))
                proceeds = _q(sell_qty * fill_price)
                fee = _q(proceeds * fee_rate)
                cost_basis = _q(sell_qty * _dec(position.avg_entry_price))
                net_pnl = proceeds - fee - cost_basis
                account.current_balance = _dec(account.current_balance) + proceeds - fee
                order.filled_price = fill_price
                order.filled_quantity_base = sell_qty
                order.quote_amount = proceeds
                order.fee = fee
                order.slippage_bps = (slippage_rate * 10000).quantize(Decimal("0.01"))
                order.status = OrderStatus.filled
                order.filled_at = datetime.now(UTC)
                trade = DemoTrade(
                    account_id=account.id,
                    position_id=position.id,
                    order_id=order.id,
                    symbol=order.symbol,
                    side=OrderSide.sell,
                    entry_price=_dec(position.avg_entry_price),
                    exit_price=fill_price,
                    quantity_base=sell_qty,
                    gross_pnl=proceeds - cost_basis,
                    fees=fee,
                    net_pnl=net_pnl,
                    pnl_pct=(net_pnl / cost_basis * 100).quantize(Decimal("0.000001")) if cost_basis > 0 else ZERO,
                    exit_reason=ExitReason.signal_exit,
                    opened_at=position.opened_at,
                    closed_at=datetime.now(UTC),
                    taken_by=order.taken_by,
                )
                rate = fx.get_usd_inr_rate_safe()
                if rate is not None:
                    trade.fx_rate_usd_inr = Decimal(str(rate["rate"])).quantize(Decimal("0.0001"))
                    trade.net_pnl_inr = (net_pnl * trade.fx_rate_usd_inr).quantize(Decimal("0.00000001"))
                db.add(trade)
                db.flush()
                if trade.taken_by == "agent":
                    try:
                        from app.services.agent_runtime import review_trade

                        review_trade(db, trade)
                    except Exception:
                        logger.exception("trade review generation failed for %s", trade.id)
                position.realized_pnl = _dec(position.realized_pnl) + net_pnl
                remaining = _dec(position.quantity_base) - sell_qty
                if remaining <= DUST:
                    position.quantity_base = ZERO
                    position.status = PositionStatus.closed
                    position.closed_at = datetime.now(UTC)
                else:
                    position.quantity_base = _q(remaining)
            filled_limits += 1

        open_positions = db.execute(
            select(DemoPosition).where(
                DemoPosition.account_id == account.id, DemoPosition.status == PositionStatus.open
            )
        ).scalars().all()
        for position in open_positions:
            price = get_latest_price(db, position.trading_pair_id)
            if price is None:
                continue
            if position.stop_loss is not None and price <= _dec(position.stop_loss):
                fill = _q(_dec(position.stop_loss) * (1 - slippage_rate))
                _position_exit(db, account, position, min(fill, price), ExitReason.stop_loss)
                stops += 1
            elif position.take_profit is not None and price >= _dec(position.take_profit):
                fill = _q(max(_dec(position.take_profit), price))
                _position_exit(db, account, position, fill, ExitReason.take_profit)
                take_profits += 1
    db.commit()
    return {
        "limit_orders_filled": filled_limits,
        "stop_losses_triggered": stops,
        "take_profits_triggered": take_profits,
    }


def portfolio_valuation(db: Session, account: Account) -> dict:
    open_positions = db.execute(
        select(DemoPosition).where(
            DemoPosition.account_id == account.id, DemoPosition.status == PositionStatus.open
        )
    ).scalars().all()
    positions_value = ZERO
    unrealized_pnl = ZERO
    details = []
    for position in open_positions:
        price = get_latest_price(db, position.trading_pair_id)
        mark = price if price is not None else _dec(position.avg_entry_price)
        value = _dec(position.quantity_base) * mark
        cost = _dec(position.quantity_base) * _dec(position.avg_entry_price)
        positions_value += value
        unrealized_pnl += value - cost
        details.append(
            {
                "position_id": str(position.id),
                "symbol": position.symbol,
                "quantity_base": _dec(position.quantity_base),
                "avg_entry_price": _dec(position.avg_entry_price),
                "mark_price": mark,
                "value": value,
                "unrealized_pnl": value - cost,
                "stop_loss": position.stop_loss,
                "take_profit": position.take_profit,
            }
        )
    total_value = _dec(account.current_balance) + positions_value
    realized_rows = db.execute(
        select(DemoTrade.net_pnl).where(DemoTrade.account_id == account.id)
    ).scalars().all()
    realized_cumulative = sum((_dec(v) for v in realized_rows), ZERO)
    return {
        "account_id": str(account.id),
        "account_type": str(account.account_type),
        "cash_balance": _dec(account.current_balance),
        "positions_value": positions_value,
        "total_value": total_value,
        "unrealized_pnl": unrealized_pnl,
        "realized_pnl_cumulative": realized_cumulative,
        "open_positions": details,
    }


def execute_recommendation(db: Session, account: Account, user_id, recommendation_id, taken_by: str = "manual") -> DemoOrder:
    rec = db.get(TradeRecommendation, recommendation_id)
    if rec is None:
        raise ValueError("Recommendation not found")
    if rec.action not in (RecommendationAction.strong_buy, RecommendationAction.buy):
        raise ValueError(f"Action {rec.action.value} is not executable")
    expires_at = rec.expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at is not None and expires_at < datetime.now(UTC):
        raise ValueError("Recommendation has expired")
    if rec.position_size_quote is None or rec.position_size_quote <= 0:
        raise ValueError("Recommendation has no position size")

    # Downscale the planned size to what the executing account can actually
    # afford (planned size was computed against equity at signal time, which
    # may belong to a different account or a richer balance) and to the room
    # left under the exposure cap.
    quote_amount = _dec(rec.position_size_quote)
    fee_rate, slippage_rate = get_fee_and_slippage(db, account)
    available = _dec(account.current_balance)
    affordable_quote = _q(
        available / ((_dec("1") + slippage_rate) * (_dec("1") + fee_rate)) * _dec("0.999")
    )
    min_quote = _dec(pair_min_notional(db, rec.trading_pair_id))
    exposure_room_quote = _q(_exposure_room(db, account) / (_dec("1") + slippage_rate))
    risk_room_quote = _risk_room_quote(db, account, rec)
    if affordable_quote < min_quote:
        raise ValueError(
            f"Balance too small for a minimum order: need >= {min_quote}, have {available}"
        )
    caps = {"affordable": affordable_quote, "exposure": exposure_room_quote}
    if risk_room_quote is not None:
        caps["open risk"] = risk_room_quote
    binding = min(caps, key=caps.get)
    if caps[binding] < min_quote:
        raise ValueError(
            f"{binding} cap leaves only {caps[binding]} free — below the {min_quote} "
            "minimum; waiting for open positions to close"
        )
    quote_amount = _q(min(quote_amount, *caps.values()))

    rejection = _execution_risk_rejection(db, account, rec, quote_amount)
    if rejection:
        raise ValueError(rejection)

    order = place_order(
        db,
        account,
        user_id,
        pair_id=rec.trading_pair_id,
        side="buy",
        order_type="market",
        quote_amount=quote_amount,
        stop_loss=rec.stop_loss,
        take_profit=rec.target_1,
        recommendation_id=rec.id,
        taken_by=taken_by,
    )
    # Mark executed only after the order filled successfully, so failed
    # executions stay visible to retry and outcome labeling.
    rec.status = RecommendationStatus_executed()
    return order


def pair_min_notional(db: Session, pair_id) -> Decimal:
    pair = db.get(TradingPair, pair_id)
    if pair is not None and pair.min_notional is not None:
        return _dec(pair.min_notional)
    return _MIN_ORDER_QUOTE


def _exposure_room(db: Session, account: Account) -> Decimal | None:
    """Quote room left under the max-exposure cap, or None when no cap applies."""
    from app.agents.risk import get_risk_settings

    settings_row = get_risk_settings(db, account.user_id)
    open_positions = (
        db.execute(
            select(DemoPosition).where(
                DemoPosition.account_id == account.id,
                DemoPosition.status == PositionStatus.open,
            )
        )
        .scalars()
        .all()
    )
    position_value = sum(
        (_dec(p.quantity_base) * _dec(p.avg_entry_price) for p in open_positions), ZERO
    )
    equity = _dec(account.current_balance) + position_value
    if equity <= 0:
        return ZERO
    max_deployed = equity * settings_row.max_portfolio_exposure_pct / HUNDRED
    return max(ZERO, max_deployed - position_value)


def _risk_room_quote(db: Session, account: Account, rec) -> Decimal | None:
    """Max quote sized so the new trade's open risk stays under max_open_risk_pct."""
    from app.agents.risk import get_risk_settings

    if not rec.stop_loss:
        return None
    settings_row = get_risk_settings(db, account.user_id)
    open_positions = (
        db.execute(
            select(DemoPosition).where(
                DemoPosition.account_id == account.id,
                DemoPosition.status == PositionStatus.open,
            )
        )
        .scalars()
        .all()
    )
    position_value = sum(
        (_dec(p.quantity_base) * _dec(p.avg_entry_price) for p in open_positions), ZERO
    )
    equity = _dec(account.current_balance) + position_value
    if equity <= 0:
        return ZERO
    current_risk = sum(
        (
            (_dec(p.avg_entry_price) - _dec(p.stop_loss)) * _dec(p.quantity_base)
            for p in open_positions
            if p.stop_loss and _dec(p.avg_entry_price) > _dec(p.stop_loss)
        ),
        ZERO,
    )
    budget = equity * settings_row.max_open_risk_pct / HUNDRED - current_risk
    if budget <= 0:
        return ZERO
    price = get_latest_price(db, rec.trading_pair_id)
    entry = _dec(price) if price else _dec(rec.entry_price or 0)
    per_unit = entry - _dec(rec.stop_loss)
    if entry <= 0 or per_unit <= 0:
        return None
    return _q(budget / (per_unit / entry))


def _execution_risk_rejection(db: Session, account: Account, rec, quote_amount: Decimal) -> str | None:
    """Re-verify the risk limits against the actual executing account at order time.

    Signal-time planning may run against a different account; without this gate
    auto-execution would stack into the same symbol and deploy cash down to dust.
    """
    from app.agents.risk import get_risk_settings

    settings_row = get_risk_settings(db, account.user_id)
    open_positions = (
        db.execute(
            select(DemoPosition).where(
                DemoPosition.account_id == account.id,
                DemoPosition.status == PositionStatus.open,
            )
        )
        .scalars()
        .all()
    )
    for position in open_positions:
        if position.trading_pair_id == rec.trading_pair_id:
            return f"open position already exists for {position.symbol} — waiting for it to close before adding"

    position_value = sum(
        (_dec(p.quantity_base) * _dec(p.avg_entry_price) for p in open_positions), ZERO
    )
    equity = _dec(account.current_balance) + position_value
    if equity > 0:
        exposure_after = (position_value + quote_amount) / equity * HUNDRED
        if exposure_after > settings_row.max_portfolio_exposure_pct:
            return (
                f"exposure {exposure_after:.1f}% would exceed max "
                f"{settings_row.max_portfolio_exposure_pct}% — waiting for open positions to close"
            )
        open_risk = sum(
            (
                (_dec(p.avg_entry_price) - _dec(p.stop_loss)) * _dec(p.quantity_base)
                for p in open_positions
                if p.stop_loss and _dec(p.avg_entry_price) > _dec(p.stop_loss)
            ),
            ZERO,
        )
        if rec.stop_loss:
            price = get_latest_price(db, rec.trading_pair_id)
            entry = _dec(price) if price else _dec(rec.entry_price or 0)
            per_unit = entry - _dec(rec.stop_loss)
            if per_unit > 0 and entry > 0:
                open_risk += per_unit * (quote_amount / entry)
        open_risk_pct = open_risk / equity * HUNDRED
        if open_risk_pct > settings_row.max_open_risk_pct:
            return f"open risk {open_risk_pct:.2f}% would exceed max {settings_row.max_open_risk_pct}%"

    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    today_trades = int(
        db.scalar(
            select(func.count())
            .select_from(DemoOrder)
            .where(
                DemoOrder.account_id == account.id,
                DemoOrder.created_at >= day_start,
                DemoOrder.status == OrderStatus.filled,
            )
        )
        or 0
    )
    if today_trades >= settings_row.max_daily_trades:
        return f"daily trade limit reached ({today_trades}/{settings_row.max_daily_trades})"
    return None


def RecommendationStatus_executed():
    from app.db.models import RecommendationStatus

    return RecommendationStatus.executed


def record_auto_execution(run_id: str, executed: list[dict]) -> None:
    """Attach the auto-execution results to an agent run's summary."""
    from uuid import UUID

    from sqlalchemy.orm.attributes import flag_modified

    from app.db.models import AgentRun

    db = SessionLocal()
    try:
        run = db.get(AgentRun, UUID(run_id))
        if run is not None:
            summary = dict(run.summary or {})
            summary["auto_executed"] = executed
            run.summary = summary
            flag_modified(run, "summary")
            db.commit()
    except Exception:
        logger.exception("failed to record auto-execution on run %s", run_id)
    finally:
        db.close()


def execute_actionable_recommendations(db: Session) -> list[dict]:
    """Auto-execute active BUY/STRONG_BUY recommendations on the demo account.

    Used after an agent analysis cycle so the platform can autonomously take
    demo trades. Risk checks were applied when the recommendation was created;
    balance and data checks still apply here and failures are reported, never raised.
    """
    from app.db.models import RecommendationAction, RecommendationStatus, TradeRecommendation

    executed: list[dict] = []
    recs = (
        db.execute(
            select(TradeRecommendation).where(
                TradeRecommendation.status == RecommendationStatus.active,
                TradeRecommendation.action.in_([RecommendationAction.buy, RecommendationAction.strong_buy]),
            )
        )
        .scalars()
        .all()
    )
    if not recs:
        return []
    accounts = (
        db.execute(
            select(Account).where(Account.account_type == "demo", Account.auto_trade.is_(True))
        )
        .scalars()
        .all()
    )
    if not accounts:
        return [
            {
                "symbol": r.pair_symbol,
                "action": str(r.action.value),
                "order_id": None,
                "status": "skipped",
                "filled_price": None,
                "quantity_base": None,
                "error": "agent trading is OFF — switch the Demo Terminal to Agent mode to let the AI take trades",
            }
            for r in recs
        ]
    for account in accounts:
        from app.services.agent_runtime import get_state, kill_switch_check

        state_row = get_state(db, account.user_id)
        if state_row.state != "running":
            for rec in recs:
                executed.append(
                    {
                        "symbol": rec.pair_symbol,
                        "action": str(rec.action.value),
                        "order_id": None,
                        "status": "skipped",
                        "filled_price": None,
                        "quantity_base": None,
                        "user_id": str(account.user_id),
                        "error": (
                            f"agent is paused ({state_row.paused_reason or 'manually paused'}) — "
                            "resume the agent to allow new trades"
                        ),
                    }
                )
            continue
        blocked = kill_switch_check(db, account)
        if blocked:
            for rec in recs:
                executed.append(
                    {
                        "symbol": rec.pair_symbol,
                        "action": str(rec.action.value),
                        "order_id": None,
                        "status": "skipped",
                        "filled_price": None,
                        "quantity_base": None,
                        "user_id": str(account.user_id),
                        "error": f"kill-switch: {blocked}",
                    }
                )
            continue
        for rec in recs:
            try:
                order = execute_recommendation(db, account, account.user_id, rec.id, taken_by="agent")
                executed.append(
                    {
                        "symbol": rec.pair_symbol,
                        "action": str(rec.action.value),
                        "order_id": str(order.id),
                        "status": str(order.status.value),
                        "filled_price": str(order.filled_price) if order.filled_price else None,
                        "quantity_base": str(order.quantity_base),
                        "user_id": str(account.user_id),
                        "error": None,
                    }
                )
            except ValueError as exc:
                executed.append({"symbol": rec.pair_symbol, "action": str(rec.action.value), "order_id": None, "status": "skipped", "filled_price": None, "quantity_base": None, "user_id": str(account.user_id), "error": str(exc)})
    db.commit()
    return executed
    from app.db.models import RecommendationStatus

    return RecommendationStatus.executed


def monitor_positions_service(db: Session) -> dict:
    return monitor_positions(db)
