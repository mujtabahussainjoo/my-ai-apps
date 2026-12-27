from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from typing import Any

from sqlalchemy import func as sqlfunc
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.schemas import RiskPlan
from app.db.models import Account, DemoOrder, RiskSettings

logger = logging.getLogger(__name__)

ZERO = Decimal(0)
HUNDRED = Decimal(100)


def get_risk_settings(db, user_id) -> RiskSettings:
    existing = db.scalar(select(RiskSettings).where(RiskSettings.user_id == user_id))
    if existing:
        return existing
    from app.core.config import settings

    row = RiskSettings(
        user_id=user_id,
        risk_per_trade_pct=Decimal(str(settings.risk_per_trade_pct)),
        max_open_risk_pct=Decimal(str(settings.max_open_risk_pct)),
        max_daily_trades=settings.max_daily_trades,
        max_portfolio_exposure_pct=Decimal(str(settings.max_portfolio_exposure_pct)),
        min_confidence_watchlist=Decimal(str(settings.min_confidence_watchlist)),
        min_confidence_trade=Decimal(str(settings.min_confidence_trade)),
        min_risk_reward_ratio=Decimal(str(settings.min_risk_reward_ratio)),
        slippage_bps=Decimal(str(settings.slippage_bps)),
        taker_fee_bps=Decimal(str(settings.taker_fee_bps)),
    )
    db.add(row)
    db.flush()
    return row


def _dec(value) -> Decimal:
    return Decimal(str(value))


def plan_position(
    db: Session,
    account: Account | None,
    pair_symbol: str,
    entry_price: Decimal,
    atr_value: Decimal,
    support_level: Decimal | None,
    quote_volume_24h: Decimal | None,
    action: str,
    hypothetical: bool = False,
) -> RiskPlan:
    from app.core.config import settings as app_settings

    if account is not None:
        settings_row = get_risk_settings(db, account.user_id)
        equity = account.current_balance + _position_value(db, account)
    else:
        settings_row = RiskSettings(
            user_id=None,
            risk_per_trade_pct=Decimal(str(app_settings.risk_per_trade_pct)),
            max_open_risk_pct=Decimal(str(app_settings.max_open_risk_pct)),
            max_daily_trades=app_settings.max_daily_trades,
            max_portfolio_exposure_pct=Decimal(str(app_settings.max_portfolio_exposure_pct)),
            min_confidence_watchlist=Decimal(str(app_settings.min_confidence_watchlist)),
            min_confidence_trade=Decimal(str(app_settings.min_confidence_trade)),
            min_risk_reward_ratio=Decimal(str(app_settings.min_risk_reward_ratio)),
            slippage_bps=Decimal(str(app_settings.slippage_bps)),
            taker_fee_bps=Decimal(str(app_settings.taker_fee_bps)),
        )
        equity = Decimal(str(app_settings.demo_initial_balance))
    checks: dict[str, Any] = {}
    rejected: list[str] = []

    if action not in ("STRONG_BUY", "BUY") and not hypothetical:
        return RiskPlan(
            position_size_quote=ZERO,
            position_size_base=ZERO,
            entry_price=entry_price,
            stop_loss=ZERO,
            target_1=ZERO,
            target_2=ZERO,
            risk_reward_ratio=ZERO,
            estimated_fee=ZERO,
            estimated_slippage_bps=ZERO,
            risk_amount_quote=ZERO,
            risk_pct_of_equity=ZERO,
            open_risk_pct_after=Decimal(0),
            checks={"skipped": f"no position for action {action}"},
            rejected_reasons=[],
        )

    if hypothetical:
        account = None

    if equity <= 0:
        rejected.append("account has no equity")

    risk_pct = settings_row.risk_per_trade_pct / HUNDRED
    risk_amount = _dec(equity) * risk_pct

    stop_distance = _dec(atr_value) * Decimal("1.5")
    if support_level is not None:
        support_stop = entry_price - (entry_price - support_level) * Decimal("1.02")
        if support_stop < entry_price:
            stop_distance = max(stop_distance, entry_price - support_stop)
    if stop_distance <= 0:
        rejected.append("non-positive stop distance")

    stop_loss = (entry_price - stop_distance).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    risk_fraction = stop_distance / entry_price
    position_quote = risk_amount / risk_fraction if risk_fraction > 0 else ZERO

    min_notional = Decimal(5)
    if position_quote < min_notional:
        checks["min_notional"] = f"required {position_quote} < {min_notional}"
        position_quote = ZERO
        rejected.append("position below minimum notional")

    taker_fee = settings_row.taker_fee_bps / Decimal(10000)
    slippage = settings_row.slippage_bps / Decimal(10000)
    fee_estimate = position_quote * taker_fee * 2
    slippage_cost = position_quote * slippage
    if position_quote * (taker_fee * 2 + slippage) > risk_amount / 2:
        rejected.append("fees and slippage consume more than half of the risk budget")

    if quote_volume_24h:
        volume = _dec(quote_volume_24h)
        if position_quote > volume * Decimal("0.005"):
            rejected.append("order size exceeds 0.5% of 24h quote volume; liquidity insufficient")

    target_1 = entry_price + stop_distance * Decimal("1.5")
    target_2 = entry_price + stop_distance * Decimal("2.5")
    rr = (target_1 - entry_price) / stop_distance if stop_distance > 0 else ZERO
    if rr < settings_row.min_risk_reward_ratio:
        rejected.append(
            f"risk/reward {rr:.2f} below minimum {settings_row.min_risk_reward_ratio}"
        )

    if account is not None:
        open_risk_pct = _open_risk_pct(
            db, account, stop_loss_override=stop_loss, new_position_quote=position_quote, entry_price=entry_price
        )
        exposure_pct = _exposure_pct(db, account, additional_quote=position_quote, equity_value=_dec(equity))
        today_trades = _trades_today(db, account)
        checks["daily_trades"] = today_trades
        if today_trades >= settings_row.max_daily_trades:
            rejected.append(f"daily trade limit reached ({today_trades}/{settings_row.max_daily_trades})")
        account_type_value = (
            account.account_type.value if hasattr(account.account_type, "value") else str(account.account_type)
        )
        if not account.trading_enabled and account_type_value == "live":
            rejected.append("live trading is not enabled for this account")
    else:
        new_base = position_quote / entry_price if entry_price else ZERO
        per_unit_risk = entry_price - stop_loss if entry_price and stop_loss else ZERO
        open_risk_pct = (
            (per_unit_risk * new_base) / _dec(equity) * HUNDRED
            if equity and per_unit_risk > 0
            else Decimal(0)
        )
        exposure_pct = position_quote / _dec(equity) * HUNDRED if equity else HUNDRED
        checks["daily_trades"] = 0
    checks["open_risk_pct_after"] = str(open_risk_pct)
    if open_risk_pct > settings_row.max_open_risk_pct:
        rejected.append(
            f"open risk {open_risk_pct:.2f}% would exceed max {settings_row.max_open_risk_pct}%"
        )
    checks["exposure_pct_after"] = str(exposure_pct)
    if exposure_pct > settings_row.max_portfolio_exposure_pct:
        rejected.append(
            f"exposure {exposure_pct:.1f}% would exceed max {settings_row.max_portfolio_exposure_pct}%"
        )

    return RiskPlan(
        position_size_quote=position_quote.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN),
        position_size_base=(position_quote / entry_price).quantize(Decimal("0.00000001"), rounding=ROUND_DOWN) if entry_price else ZERO,
        entry_price=entry_price,
        stop_loss=stop_loss,
        target_1=target_1.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN),
        target_2=target_2.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN),
        risk_reward_ratio=rr.quantize(Decimal("0.001"), rounding="ROUND_HALF_UP"),
        estimated_fee=fee_estimate.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN),
        estimated_slippage_bps=settings_row.slippage_bps,
        risk_amount_quote=risk_amount.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN),
        risk_pct_of_equity=(risk_amount / _dec(equity) * HUNDRED).quantize(Decimal("0.0001")) if equity else ZERO,
        open_risk_pct_after=open_risk_pct.quantize(Decimal("0.0001")),
        checks=checks,
        rejected_reasons=rejected,
    )


def _position_value(db, account: Account) -> Decimal:
    from app.db.models import DemoPosition, MarketSnapshot

    positions = db.execute(
        select(DemoPosition).where(DemoPosition.account_id == account.id, DemoPosition.status == "open")
    ).scalars().all()
    total = ZERO
    for pos in positions:
        snapshot = (
            db.execute(
                select(MarketSnapshot)
                .where(MarketSnapshot.trading_pair_id == pos.trading_pair_id)
                .order_by(MarketSnapshot.snapshot_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        price = _dec(snapshot.price) if snapshot else _dec(pos.avg_entry_price)
        total += price * _dec(pos.quantity_base)
    return total


def _open_risk_pct(db, account, stop_loss_override, new_position_quote, entry_price) -> Decimal:
    from app.db.models import DemoPosition

    settings_row = get_risk_settings(db, account.user_id)
    equity = account.current_balance + _position_value(db, account)
    if equity <= 0:
        return Decimal(0)
    open_positions = db.execute(
        select(DemoPosition).where(DemoPosition.account_id == account.id, DemoPosition.status == "open")
    ).scalars().all()
    open_risk = ZERO
    for pos in open_positions:
        if pos.stop_loss:
            per_unit_risk = _dec(pos.avg_entry_price) - _dec(pos.stop_loss)
            if per_unit_risk > 0:
                open_risk += per_unit_risk * _dec(pos.quantity_base)
    if stop_loss_override and entry_price and new_position_quote:
        new_base = new_position_quote / _dec(entry_price)
        per_unit_risk = _dec(entry_price) - _dec(stop_loss_override)
        if per_unit_risk > 0:
            open_risk += per_unit_risk * new_base
    return open_risk / _dec(equity) * HUNDRED


def _exposure_pct(db, account, additional_quote, equity_value) -> Decimal:
    from app.db.models import DemoPosition

    positions = db.execute(
        select(DemoPosition).where(DemoPosition.account_id == account.id, DemoPosition.status == "open")
    ).scalars().all()
    position_value = ZERO
    for pos in positions:
        position_value += _dec(pos.avg_entry_price) * _dec(pos.quantity_base)
    total_exposure = position_value + _dec(additional_quote or 0)
    if equity_value <= 0:
        return HUNDRED
    return total_exposure / equity_value * HUNDRED


def _trades_today(db, account) -> int:

    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    count = db.scalar(
        select(sqlfunc.count())
        .select_from(DemoOrder)
        .where(
            DemoOrder.account_id == account.id,
            DemoOrder.created_at >= day_start,
            DemoOrder.status == "filled",
        )
    )
    return int(count or 0)


def holding_period_for_timeframe(timeframe: str) -> str:
    return {
        "15m": "2-12 hours",
        "1h": "8-48 hours",
        "4h": "1-7 days",
        "1d": "1-4 weeks",
    }.get(timeframe, "1-7 days")


def signal_expiry(timeframe: str, hours: int | None = None) -> datetime:
    base = {"15m": 6, "1h": 12, "4h": 24, "1d": 48}
    ttl = hours or base.get(timeframe, 24)
    return datetime.now(UTC) + timedelta(hours=ttl)
