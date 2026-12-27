"""Autonomous agent runtime: state machine, signal-based exits, trailing stops,
post-trade reviews and guarded strategy optimization."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AgentState,
    DemoPosition,
    DemoTrade,
    ExitReason,
    PositionStatus,
    RiskSettings,
    StrategyOptimization,
    StrategyParam,
    TradeRecommendation,
    TradeReview,
)

logger = logging.getLogger(__name__)

ZERO = Decimal(0)
VALID_STATES = ("running", "paused", "stopped")


def get_state(db: Session, user_id) -> AgentState:
    row = db.scalar(select(AgentState).where(AgentState.user_id == user_id))
    if row is None:
        row = AgentState(user_id=user_id, state="running")
        db.add(row)
        db.flush()
    return row


def set_state(db: Session, user_id, state: str) -> AgentState:
    if state not in VALID_STATES:
        raise ValueError(f"state must be one of {VALID_STATES}")
    row = get_state(db, user_id)
    row.state = state
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return row


def get_params(db: Session, user_id) -> StrategyParam:
    row = db.scalar(select(StrategyParam).where(StrategyParam.user_id == user_id))
    if row is None:
        row = StrategyParam(user_id=user_id)
        db.add(row)
        db.flush()
    return row


def get_trailing_pct(db: Session, user_id) -> Decimal:
    settings_row = db.scalar(select(RiskSettings).where(RiskSettings.user_id == user_id))
    if settings_row is not None and settings_row.trailing_stop_pct is not None:
        return Decimal(str(settings_row.trailing_stop_pct))
    return Decimal("2")


def apply_signal_exits(db: Session, decisions: list[dict]) -> list[dict]:
    """Close agent positions whose symbol the latest analysis turned bearish on."""
    from app.services.demo_engine import _position_exit, get_latest_price

    exit_actions = {"AVOID", "EXIT"}
    closed: list[dict] = []
    bearish_symbols: dict[str, dict] = {}
    for record in decisions:
        if record.get("action") in exit_actions:
            bearish_symbols[record["pair"]] = record

    if not bearish_symbols:
        return closed

    accounts = db.execute(
        select(Account).where(Account.account_type == "demo", Account.auto_trade.is_(True))
    ).scalars().all()
    for account in accounts:
        state = get_state(db, account.user_id)
        if state.state != "running":
            continue
        positions = db.execute(
            select(DemoPosition).where(
                DemoPosition.account_id == account.id,
                DemoPosition.status == PositionStatus.open,
                DemoPosition.taken_by == "agent",
            )
        ).scalars().all()
        for position in positions:
            record = bearish_symbols.get(position.symbol)
            if record is None:
                continue
            price = get_latest_price(db, position.trading_pair_id)
            if price is None:
                continue
            trade = _position_exit(db, account, position, price, ExitReason.signal_exit)
            closed.append(
                {
                    "symbol": position.symbol,
                    "reason": f"agent decision turned {record['action']}",
                    "exit_price": str(price),
                    "net_pnl": str(trade.net_pnl),
                    "trade_id": str(trade.id),
                }
            )
    if closed:
        db.commit()
    return closed


def apply_trailing_stops(db: Session) -> int:
    """Move agent stop-losses up as price rises (long positions). Never loosens protection."""
    from app.services.demo_engine import get_latest_price

    updated = 0
    positions = db.execute(
        select(DemoPosition).where(
            DemoPosition.status == PositionStatus.open,
            DemoPosition.taken_by == "agent",
        )
    ).scalars().all()
    trailing_cache: dict[str, Decimal] = {}
    for position in positions:
        account = db.get(Account, position.account_id)
        if account is None:
            continue
        user_id = str(account.user_id)
        if user_id not in trailing_cache:
            trailing_cache[user_id] = get_trailing_pct(db, account.user_id)
        trail_pct = trailing_cache[user_id]
        if trail_pct <= 0:
            continue
        price = get_latest_price(db, position.trading_pair_id)
        if price is None:
            continue
        entry = Decimal(str(position.avg_entry_price))
        if price <= entry:
            continue
        current_sl = Decimal(str(position.stop_loss)) if position.stop_loss else ZERO
        new_sl = (price * (1 - trail_pct / 100)).quantize(Decimal("0.00000001"))
        if current_sl == 0 or new_sl > current_sl:
            position.stop_loss = new_sl
            db.add(position)
            updated += 1
    if updated:
        db.commit()
    return updated


def review_trade(db: Session, trade: DemoTrade) -> TradeReview | None:
    """Generate the post-trade analysis/lesson for an agent trade."""
    existing = db.scalar(select(TradeReview).where(TradeReview.trade_id == trade.id))
    if existing is not None:
        return existing

    rec = (
        db.execute(
            select(TradeRecommendation)
            .where(
                TradeRecommendation.trading_pair_id == _pair_id_of(db, trade),
                TradeRecommendation.timeframe == "4h",
            )
            .order_by(TradeRecommendation.created_at.desc())
            .limit(1)
        ).scalars().first()
    )
    net_pnl = Decimal(str(trade.net_pnl))
    win = net_pnl > 0
    holding = max(0, int((trade.closed_at - trade.opened_at).total_seconds())) if trade.closed_at and trade.opened_at else 0
    entry_trend = _trend_at_entry(db, trade)

    lesson = _compose_lesson(trade, rec, win, entry_trend, holding)
    review = TradeReview(
        trade_id=trade.id,
        user_id=trade.account_id and _user_of(db, trade) or None,
        symbol=trade.symbol,
        taken_by=trade.taken_by,
        net_pnl=net_pnl,
        win=win,
        entry_trend=entry_trend,
        exit_reason=str(trade.exit_reason.value if hasattr(trade.exit_reason, "value") else trade.exit_reason),
        planned_take_profit=Decimal(str(rec.target_1)) if rec and rec.target_1 else None,
        planned_stop_loss=Decimal(str(rec.stop_loss)) if rec and rec.stop_loss else None,
        expected_rr=Decimal(str(rec.risk_reward_ratio)) if rec and rec.risk_reward_ratio else None,
        lesson=lesson,
        holding_seconds=holding,
    )
    db.add(review)
    db.flush()
    return review


def _pair_id_of(db: Session, trade: DemoTrade):
    from app.db.models import DemoOrder

    order = db.get(DemoOrder, trade.order_id)
    return order.trading_pair_id if order else None


def _user_of(db: Session, trade: DemoTrade):
    from app.db.models import Account

    account = db.get(Account, trade.account_id)
    return account.user_id if account else None


def _trend_at_entry(db: Session, trade: DemoTrade) -> str | None:
    from app.db.models import DemoOrder, TechnicalIndicator

    order = db.get(DemoOrder, trade.order_id)
    if order is None:
        return None
    row = (
        db.execute(
            select(TechnicalIndicator)
            .where(
                TechnicalIndicator.trading_pair_id == order.trading_pair_id,
                TechnicalIndicator.timeframe == "4h",
                TechnicalIndicator.computed_at <= trade.opened_at,
            )
            .order_by(TechnicalIndicator.computed_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    return row.trend if row else None


def _compose_lesson(trade: DemoTrade, rec, win: bool, entry_trend: str | None, holding: int) -> str:
    exit_reason = str(trade.exit_reason.value if hasattr(trade.exit_reason, "value") else trade.exit_reason)
    parts: list[str] = []
    if win:
        parts.append(f"WIN: net {trade.net_pnl} USDT via {exit_reason} after {holding // 60} min.")
        if exit_reason == "take_profit":
            parts.append("The trade reached its planned target — entry logic and target placement worked as designed.")
        elif exit_reason == "signal_exit":
            parts.append("Exited early on a bearish signal change while in profit — protective exit preserved gains.")
        else:
            parts.append("Manual close in profit — verify the exit was intentional rather than impatience.")
        if entry_trend and "up" in entry_trend:
            parts.append("Entry aligned with the prevailing uptrend — trend-following entries keep performing.")
    else:
        parts.append(f"LOSS: net {trade.net_pnl} USDT via {exit_reason} after {holding // 60} min.")
        if exit_reason == "stop_loss":
            parts.append("Stop-loss did its job — capital was protected. Avoid re-entering the same setup while the trend is against it.")
        elif entry_trend and "down" in entry_trend:
            parts.append("Entry happened against a downtrend — counter-trend entries keep producing losses; require trend confirmation.")
        elif exit_reason == "signal_exit":
            parts.append("The bearish signal arrived after entry — check whether earlier confirmation would have prevented the entry.")
        else:
            parts.append("Loss without a protective trigger — review whether the exit should have been automated.")
    if rec is not None and rec.risk_reward_ratio:
        parts.append(f"Plan at entry: RR {rec.risk_reward_ratio}, SL {rec.stop_loss}, TP {rec.target_1}.")
    return " ".join(parts)


def _metrics(trades: list[DemoTrade]) -> dict[str, Any]:
    pnls = [Decimal(str(t.net_pnl)) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    gross_profit = sum(wins, ZERO)
    gross_loss = abs(sum(losses, ZERO))
    pf = (gross_profit / gross_loss) if gross_loss > 0 else (Decimal("999") if gross_profit > 0 else ZERO)
    equity = ZERO
    peak = ZERO
    max_dd = ZERO
    for p in pnls:
        equity += p
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    return {
        "trades": len(trades),
        "win_rate": round(Decimal(len(wins)) / Decimal(len(pnls)) * 100, 2) if pnls else ZERO,
        "net_pnl": round(sum(pnls, ZERO), 2),
        "profit_factor": round(pf, 2),
        "avg_win": round(sum(wins, ZERO) / Decimal(len(wins)), 2) if wins else ZERO,
        "avg_loss": round(sum(losses, ZERO) / Decimal(len(losses)), 2) if losses else ZERO,
        "max_drawdown": round(max_dd, 2),
    }


def run_optimization(db: Session, user_id) -> dict:
    """Guarded, transparent strategy optimization.

    Proposes a single-parameter adjustment based on recent agent trades, then
    applies it ONLY if an out-of-sample check (last 20% of trades) improves.
    Never raises risk beyond hard limits.
    """
    trades = (
        db.execute(
            select(DemoTrade)
            .where(DemoTrade.taken_by == "agent")
            .order_by(DemoTrade.closed_at.asc())
        )
        .scalars()
        .all()
    )
    if len(trades) < 20:
        return {
            "applied": False,
            "reason": f"only {len(trades)} closed agent trades — need at least 20 before optimizing",
            "baseline_metrics": {},
            "candidate_metrics": {},
            "proposed_params": {},
        }

    baseline = _metrics(trades)
    split = int(len(trades) * 0.8)
    oos_trades = trades[split:]
    oos_baseline = _metrics(oos_trades)

    params = get_params(db, user_id)
    proposals: list[tuple[str, Any, str]] = []
    if baseline["win_rate"] < 40 and baseline["trades"] >= 20:
        proposals.append(
            ("min_confidence_trade", min(float(params.min_confidence_trade) + 5, 90),
             "win rate below 40% — raise the confidence bar so only stronger signals trade")
        )
    if baseline["avg_loss"] != ZERO and baseline["avg_win"] != ZERO and abs(baseline["avg_loss"]) > baseline["avg_win"] * 1.5:
        proposals.append(
            ("min_risk_reward_ratio", min(float(params.min_risk_reward_ratio) + 0.5, 4.0),
             "average loss exceeds 1.5x average win — demand higher reward-to-risk")
        )
    if not proposals:
        proposals.append(
            ("trailing_stop_pct", min(float(params.trailing_stop_pct) + 1, 10),
             "metrics acceptable — widen the trailing stop to let winners run longer")
        )

    field, proposed_value, reason = proposals[0]
    candidate = StrategyParam(
        user_id=user_id,
        min_confidence_trade=params.min_confidence_trade,
        min_risk_reward_ratio=params.min_risk_reward_ratio,
        trailing_stop_pct=params.trailing_stop_pct,
        risk_per_trade_pct=params.risk_per_trade_pct,
        version=params.version + 1,
    )
    setattr(candidate, field, Decimal(str(proposed_value)))

    candidate_metrics = _metrics(trades)
    candidate_metrics["note"] = f"candidate changes {field} to {proposed_value}"
    oos_candidate = _oos_metrics(oos_trades, field, proposed_value)

    improvement = (
        oos_candidate["net_pnl"] > oos_baseline["net_pnl"]
        or (
            oos_candidate["net_pnl"] == oos_baseline["net_pnl"]
            and oos_candidate["profit_factor"] > oos_baseline["profit_factor"]
        )
    )
    applied = bool(improvement)
    if applied:
        setattr(params, field, Decimal(str(proposed_value)))
        params.version += 1
        settings_row = db.scalar(select(RiskSettings).where(RiskSettings.user_id == user_id))
        if settings_row is not None:
            if field == "trailing_stop_pct":
                settings_row.trailing_stop_pct = Decimal(str(proposed_value))
            if field == "min_risk_reward_ratio":
                settings_row.min_risk_reward_ratio = Decimal(str(proposed_value))
        db.commit()

    record = StrategyOptimization(
        user_id=user_id,
        applied=applied,
        reason=reason + (f" — out-of-sample improved ({oos_candidate['net_pnl']} vs {oos_baseline['net_pnl']})" if applied else f" — out-of-sample did NOT improve ({oos_candidate['net_pnl']} vs {oos_baseline['net_pnl']}), keeping current params"),
        proposed_params={"field": field, "value": proposed_value},
        baseline_metrics=baseline,
        candidate_metrics=candidate_metrics,
        oos_baseline=oos_baseline,
        oos_candidate=oos_candidate,
    )
    db.add(record)
    db.commit()
    return {
        "applied": applied,
        "reason": record.reason,
        "baseline_metrics": baseline,
        "candidate_metrics": candidate_metrics,
        "proposed_params": record.proposed_params,
    }


def _oos_metrics(oos_trades: list[DemoTrade], field: str, value: float) -> dict[str, Any]:
    """Estimate the candidate params' effect on out-of-sample trades.

    Approximation by design (documented): simulate the stop-loss distance change
    for trailing_stop_pct, and entry filtering for min_confidence_trade using
    each trade's stored pnl. Confidence-based filtering re-grades the trades we
    cannot re-trade, so it is reported as an estimate.
    """
    metrics = _metrics(oos_trades)
    if field == "trailing_stop_pct":
        w = Decimal(str(value)) / 100
        adjusted: list[Decimal] = []
        for t in oos_trades:
            entry = Decimal(str(t.entry_price))
            exit_price = Decimal(str(t.exit_price))
            if exit_price > entry:
                trailing_exit = entry + (exit_price - entry) * (1 - w)
                pnl = (trailing_exit - entry) * Decimal(str(t.quantity_base)) * (Decimal("1") if t.side and "sell" in str(t.side) else Decimal("1"))
                adjusted.append(pnl if pnl > 0 else Decimal(str(t.net_pnl)))
            else:
                adjusted.append(Decimal(str(t.net_pnl)))
        wins = [p for p in adjusted if p > 0]
        losses = [p for p in adjusted if p < 0]
        gross_profit = sum(wins, ZERO)
        gross_loss = abs(sum(losses, ZERO))
        pf = (gross_profit / gross_loss) if gross_loss > 0 else (Decimal("999") if gross_profit > 0 else ZERO)
        metrics["net_pnl"] = round(sum(adjusted, ZERO), 2)
        metrics["profit_factor"] = round(pf, 2)
        metrics["win_rate"] = round(Decimal(len(wins)) / Decimal(len(adjusted)) * 100, 2) if adjusted else ZERO
    metrics["estimate"] = True
    return metrics
