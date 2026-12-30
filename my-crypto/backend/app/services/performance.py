from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    DemoOrder,
    DemoTrade,
    PortfolioSnapshot,
    TradeRecommendation,
)
from app.services.demo_engine import portfolio_valuation

logger = logging.getLogger(__name__)

ZERO = Decimal(0)


def record_portfolio_snapshots(db: Session) -> dict:
    accounts = db.execute(select(Account)).scalars().all()
    written = 0
    for account in accounts:
        valuation = portfolio_valuation(db, account)
        last = (
            db.execute(
                select(PortfolioSnapshot)
                .where(PortfolioSnapshot.account_id == account.id)
                .order_by(PortfolioSnapshot.snapshot_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        now = datetime.now(UTC)
        if last is not None and (now - last.snapshot_at) < timedelta(minutes=4):
            continue
        daily_pnl = _pnl_since(db, account, now - timedelta(days=1), DemoTrade)
        db.add(
            PortfolioSnapshot(
                account_id=account.id,
                total_value=valuation["total_value"],
                cash_balance=valuation["cash_balance"],
                positions_value=valuation["positions_value"],
                unrealized_pnl=valuation["unrealized_pnl"],
                realized_pnl_cumulative=_realized_cumulative(db, account, DemoTrade),
                daily_pnl=daily_pnl,
                snapshot_at=now,
            )
        )
        written += 1
    db.commit()
    return {"snapshots_written": written}


def past_agent_performance(db: Session, account: Account, days: int = 30) -> dict:
    """Win rate (0-1) and sample size of recent closed agent trades on the account.

    Feeds scoring.calibration_bonus so confidence reflects realised results.
    """
    since = datetime.now(UTC) - timedelta(days=days)
    pnls = (
        db.execute(
            select(DemoTrade.net_pnl).where(
                DemoTrade.account_id == account.id,
                DemoTrade.taken_by == "agent",
                DemoTrade.closed_at >= since,
            )
        )
        .scalars()
        .all()
    )
    count = len(pnls)
    if count == 0:
        return {"win_rate": None, "count": 0}
    wins = sum(1 for p in pnls if Decimal(str(p)) > 0)
    return {"win_rate": wins / count, "count": count}


def _realized_cumulative(db: Session, account: Account, trade_cls=DemoTrade) -> Decimal:
    total = db.execute(
        select(trade_cls.net_pnl).where(trade_cls.account_id == account.id)
    ).scalars().all()
    return sum((Decimal(str(v)) for v in total), ZERO)


def _pnl_since(db: Session, account: Account, since: datetime, trade_cls=DemoTrade) -> Decimal:
    total = db.execute(
        select(trade_cls.net_pnl).where(
            trade_cls.account_id == account.id, trade_cls.closed_at >= since
        )
    ).scalars().all()
    return sum((Decimal(str(v)) for v in total), ZERO)


def compute_performance(db: Session, account: Account, trade_cls=DemoTrade) -> dict:
    trades = (
        db.execute(
            select(trade_cls)
            .where(trade_cls.account_id == account.id)
            .order_by(trade_cls.closed_at.asc())
        )
        .scalars()
        .all()
    )
    snapshots = (
        db.execute(
            select(PortfolioSnapshot)
            .where(PortfolioSnapshot.account_id == account.id)
            .order_by(PortfolioSnapshot.snapshot_at.asc())
        )
        .scalars()
        .all()
    )
    valuation = portfolio_valuation(db, account)
    now = datetime.now(UTC)

    net_pnls = [Decimal(str(t.net_pnl)) for t in trades]
    wins = [p for p in net_pnls if p > 0]
    losses = [p for p in net_pnls if p < 0]
    win_rate = Decimal(len(wins)) / Decimal(len(net_pnls)) * 100 if net_pnls else ZERO
    gross_profit = sum(wins, ZERO)
    gross_loss = abs(sum(losses, ZERO))
    profit_factor = (
        (gross_profit / gross_loss) if gross_loss > 0 else (Decimal(999) if gross_profit > 0 else ZERO)
    )

    daily = _pnl_since(db, account, now - timedelta(days=1), trade_cls)
    weekly = _pnl_since(db, account, now - timedelta(days=7), trade_cls)
    monthly = _pnl_since(db, account, now - timedelta(days=30), trade_cls)

    equity_series = [Decimal(str(s.total_value)) for s in snapshots]
    if valuation["total_value"] > 0:
        equity_series.append(Decimal(str(valuation["total_value"])))
    max_drawdown_pct = _max_drawdown(equity_series)

    daily_returns = _daily_returns(snapshots, valuation)
    sharpe = _annualized_ratio(daily_returns, kind="sharpe")
    sortino = _annualized_ratio(daily_returns, kind="sortino")

    avg_rr = _avg_risk_reward(db, account)

    by_symbol = _performance_by(db, account, key=lambda t: t.symbol, trade_cls=trade_cls)
    by_exit = _performance_by(db, account, key=lambda t: str(t.exit_reason), trade_cls=trade_cls)
    by_taken_by = _performance_by(db, account, key=lambda t: t.taken_by, trade_cls=trade_cls)

    return {
        "account_id": str(account.id),
        "account_type": str(account.account_type),
        "total_value": valuation["total_value"],
        "cash_balance": valuation["cash_balance"],
        "positions_value": valuation["positions_value"],
        "unrealized_pnl": valuation["unrealized_pnl"],
        "realized_pnl_total": _realized_cumulative(db, account, trade_cls),
        "daily_pnl": daily,
        "weekly_pnl": weekly,
        "monthly_pnl": monthly,
        "total_pnl": Decimal(str(valuation["total_value"])) - Decimal(str(account.initial_balance)),
        "win_rate": win_rate.quantize(Decimal("0.01")),
        "profit_factor": profit_factor.quantize(Decimal("0.01")),
        "avg_winning_trade": (sum(wins, ZERO) / Decimal(len(wins))).quantize(Decimal("0.01")) if wins else ZERO,
        "avg_losing_trade": (sum(losses, ZERO) / Decimal(len(losses))).quantize(Decimal("0.01")) if losses else ZERO,
        "max_drawdown_pct": max_drawdown_pct,
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "trades_count": len(trades),
        "avg_risk_reward": avg_rr,
        "equity_curve": [
            {
                "t": s.snapshot_at.isoformat(),
                "v": Decimal(str(s.total_value)),
            }
            for s in snapshots
        ],
        "by_symbol": by_symbol,
        "by_exit_reason": by_exit,
        "by_taken_by": by_taken_by,
    }


def _max_drawdown(equity: list[Decimal]) -> Decimal:
    if len(equity) < 2:
        return ZERO
    peak = equity[0]
    max_dd = ZERO
    for value in equity:
        peak = max(peak, value)
        if peak > 0:
            dd = (peak - value) / peak * 100
            max_dd = max(max_dd, dd)
    return max_dd.quantize(Decimal("0.01"))


def _daily_returns(snapshots, valuation) -> list[float]:
    by_day: dict[str, Decimal] = {}
    for s in snapshots:
        day = s.snapshot_at.date().isoformat()
        by_day[day] = Decimal(str(s.total_value))
    current = Decimal(str(valuation["total_value"]))
    if current > 0:
        by_day[datetime.now(UTC).date().isoformat()] = current
    values = [v for v in by_day.values() if v > 0]
    returns = []
    for prev, curr in zip(values, values[1:]):
        returns.append(float((curr - prev) / prev))
    return returns


def _annualized_ratio(returns: list[float], kind: str) -> Decimal:
    if len(returns) < 2:
        return ZERO
    arr = np.array(returns, dtype=float)
    mean = arr.mean()
    downside = arr[arr < 0]
    if kind == "sharpe":
        std = arr.std(ddof=1)
        if std == 0:
            return ZERO
        ratio = mean / std * np.sqrt(365)
    else:
        if len(downside) < 1:
            return Decimal(999)
        dstd = downside.std(ddof=1)
        if dstd == 0:
            return ZERO
        ratio = mean / dstd * np.sqrt(365)
    return Decimal(str(round(ratio, 4)))


def _avg_risk_reward(db: Session, account: Account) -> Decimal | None:
    recs = (
        db.execute(
            select(TradeRecommendation.risk_reward_ratio)
            .where(TradeRecommendation.status == "executed")
        )
        .scalars()
        .all()
    )
    values = [Decimal(str(r)) for r in recs if r is not None]
    if not values:
        return None
    return (sum(values, ZERO) / Decimal(len(values))).quantize(Decimal("0.01"))


def _performance_by(db: Session, account: Account, key, trade_cls=DemoTrade) -> list[dict]:
    trades = db.execute(
        select(trade_cls).where(trade_cls.account_id == account.id)
    ).scalars().all()
    grouped: dict[str, dict] = {}
    for trade in trades:
        name = key(trade)
        entry = grouped.setdefault(name, {"key": name, "trades": 0, "net_pnl": ZERO, "wins": 0})
        entry["trades"] += 1
        entry["net_pnl"] += Decimal(str(trade.net_pnl))
        if Decimal(str(trade.net_pnl)) > 0:
            entry["wins"] += 1
    for entry in grouped.values():
        entry["win_rate"] = (
            Decimal(entry["wins"]) / Decimal(entry["trades"]) * 100
        ).quantize(Decimal("0.01")) if entry["trades"] else ZERO
        entry["net_pnl"] = entry["net_pnl"].quantize(Decimal("0.01"))
        del entry["wins"]
    return sorted(grouped.values(), key=lambda e: e["net_pnl"], reverse=True)


def slippage_report(db: Session, account: Account, trade_cls=DemoTrade) -> dict:
    """Realized execution quality vs the signal plan.

    For every executed trade that came from a recommendation, compares the
    filled entry with the recommendation's planned entry (entry slippage)
    and the realized exit with the planned take-profit (exit drift), in bps.
    Positive entry slippage = filled higher than planned (costly for longs).
    """
    rows = (
        db.execute(
            select(trade_cls, DemoOrder.recommendation_id)
            .join(DemoOrder, trade_cls.order_id == DemoOrder.id)
            .where(
                trade_cls.account_id == account.id,
                DemoOrder.recommendation_id.isnot(None),
            )
            .order_by(trade_cls.closed_at.asc())
        )
        .all()
    )
    entry_slippages: list[Decimal] = []
    exit_drifts: list[Decimal] = []
    for trade, rec_id in rows:
        rec = db.get(TradeRecommendation, rec_id)
        if rec is None:
            continue
        filled_entry = Decimal(str(trade.entry_price))
        if rec.entry_price and Decimal(str(rec.entry_price)) > 0:
            entry_slippages.append(
                (filled_entry - Decimal(str(rec.entry_price))) / Decimal(str(rec.entry_price)) * Decimal(10_000)
            )
        if rec.target_1 and trade.exit_reason and str(getattr(trade.exit_reason, "value", trade.exit_reason)) == "take_profit":
            exit_drifts.append(
                (Decimal(str(trade.exit_price)) - Decimal(str(rec.target_1))) / Decimal(str(rec.target_1)) * Decimal(10_000)
            )

    def _stats(values: list[Decimal]) -> dict:
        if not values:
            return {"count": 0}
        ordered = sorted(values)
        return {
            "count": len(values),
            "avg_bps": round(float(sum(values, ZERO) / Decimal(len(values))), 2),
            "p50_bps": round(float(ordered[len(ordered) // 2]), 2),
            "p95_bps": round(float(ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]), 2),
        }

    return {
        "executed_with_signal": len(rows),
        "entry_slippage": _stats(entry_slippages),
        "exit_vs_target": _stats(exit_drifts),
    }
