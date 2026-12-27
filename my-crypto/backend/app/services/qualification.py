"""Strategy qualification engine: gates live trading on proven demo performance.

A strategy (the user's aggregate demo record) must pass every required check
before live trading can be activated. Thresholds are configurable via settings.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Account, AuditLog, DemoOrder, DemoTrade, PortfolioSnapshot
from app.services.performance import _max_drawdown

logger = logging.getLogger(__name__)

ZERO = Decimal(0)


def _demo_accounts(db: Session, user_id) -> list[Account]:
    return (
        db.execute(
            select(Account).where(Account.user_id == user_id, Account.account_type == "demo")
        )
        .scalars()
        .all()
    )


def evaluate_qualification(db: Session, user_id) -> dict:
    accounts = _demo_accounts(db, user_id)
    account_ids = [a.id for a in accounts]
    checks: list[dict] = []
    metrics: dict = {}

    trades = (
        db.execute(
            select(DemoTrade)
            .where(DemoTrade.account_id.in_(account_ids))
            .order_by(DemoTrade.closed_at.asc())
        )
        .scalars()
        .all()
        if account_ids
        else []
    )
    net_pnls = [Decimal(str(t.net_pnl)) for t in trades]
    wins = [p for p in net_pnls if p > 0]
    losses = [p for p in net_pnls if p < 0]
    gross_profit = sum(wins, ZERO)
    gross_loss = abs(sum(losses, ZERO))
    win_rate = (Decimal(len(wins)) / Decimal(len(net_pnls)) * 100) if net_pnls else ZERO
    profit_factor = (
        (gross_profit / gross_loss)
        if gross_loss > 0
        else (Decimal(999) if gross_profit > 0 else ZERO)
    )
    net_pnl = sum(net_pnls, ZERO)

    first_order = (
        db.execute(
            select(func.min(DemoOrder.created_at)).where(DemoOrder.account_id.in_(account_ids))
        ).scalar()
        if account_ids
        else None
    )
    paper_days = 0
    if first_order is not None:
        first_order = first_order if first_order.tzinfo else first_order.replace(tzinfo=UTC)
        paper_days = max(0, (datetime.now(UTC) - first_order).days)

    equity: list[Decimal] = []
    if account_ids:
        equity = [
            Decimal(str(s.total_value))
            for s in db.execute(
                select(PortfolioSnapshot)
                .where(PortfolioSnapshot.account_id.in_(account_ids))
                .order_by(PortfolioSnapshot.snapshot_at.asc())
            )
            .scalars()
            .all()
        ]
        initial = sum((Decimal(str(a.initial_balance)) for a in accounts), ZERO)
        if initial > 0:
            running = initial
            curve = [running]
            for pnl in net_pnls:
                running += pnl
                curve.append(running)
            equity = curve if len(curve) > len(equity) else [initial] + equity
    max_drawdown = _max_drawdown(equity)

    # Out-of-sample: last 20% of chronological trades must be net positive
    split = int(len(net_pnls) * 0.8)
    oos_pnl = sum(net_pnls[split:], ZERO)

    cutoff = datetime.now(UTC) - timedelta(days=30)
    rejected_orders = 0
    if account_ids:
        rejected_orders = (
            db.execute(
                select(func.count())
                .select_from(DemoOrder)
                .where(
                    DemoOrder.account_id.in_(account_ids),
                    DemoOrder.status == "rejected",
                    DemoOrder.created_at >= cutoff,
                )
            ).scalar()
            or 0
        )
    critical_events = (
        db.execute(
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.user_id == user_id,
                AuditLog.created_at >= cutoff,
                AuditLog.action.in_(["critical_execution_error", "risk_limit_breach"]),
            )
        ).scalar()
        or 0
    )

    metrics = {
        "total_trades": len(trades),
        "paper_trading_days": paper_days,
        "win_rate": float(win_rate.quantize(Decimal("0.01"))),
        "profit_factor": float(profit_factor.quantize(Decimal("0.01"))),
        "net_pnl": float(net_pnl.quantize(Decimal("0.01"))),
        "max_drawdown_pct": float(max_drawdown),
        "out_of_sample_pnl": float(oos_pnl.quantize(Decimal("0.01"))),
        "rejected_orders_30d": int(rejected_orders),
        "critical_events_30d": int(critical_events),
    }

    def add(key: str, label: str, passed: bool, value, threshold) -> None:
        checks.append(
            {"key": key, "label": label, "passed": bool(passed), "value": value, "threshold": threshold}
        )

    add(
        "min_trades",
        f"At least {settings.live_qual_min_trades} completed demo trades",
        len(trades) >= settings.live_qual_min_trades,
        len(trades),
        settings.live_qual_min_trades,
    )
    add(
        "min_days",
        f"At least {settings.live_qual_min_days} days of paper trading",
        paper_days >= settings.live_qual_min_days,
        paper_days,
        settings.live_qual_min_days,
    )
    add(
        "win_rate",
        f"Win rate at least {settings.live_qual_min_win_rate}%",
        win_rate >= Decimal(str(settings.live_qual_min_win_rate)),
        metrics["win_rate"],
        settings.live_qual_min_win_rate,
    )
    add(
        "profit_factor",
        f"Profit factor above {settings.live_qual_min_profit_factor}",
        profit_factor >= Decimal(str(settings.live_qual_min_profit_factor)),
        metrics["profit_factor"],
        settings.live_qual_min_profit_factor,
    )
    add(
        "net_pnl",
        "Positive net P&L after simulated fees and slippage",
        net_pnl > 0,
        metrics["net_pnl"],
        0,
    )
    add(
        "max_drawdown",
        f"Maximum drawdown below {settings.live_qual_max_drawdown_pct}%",
        max_drawdown < Decimal(str(settings.live_qual_max_drawdown_pct)),
        metrics["max_drawdown_pct"],
        settings.live_qual_max_drawdown_pct,
    )
    add(
        "out_of_sample",
        "Positive out-of-sample performance (latest 20% of trades)",
        oos_pnl > 0 and len(net_pnls) >= 10,
        metrics["out_of_sample_pnl"],
        0,
    )
    add(
        "no_critical_errors",
        "No unresolved execution or risk-management errors in the last 30 days",
        rejected_orders == 0 and critical_events == 0,
        rejected_orders + critical_events,
        0,
    )

    qualified = all(c["passed"] for c in checks)
    thresholds = {
        "min_trades": settings.live_qual_min_trades,
        "min_days": settings.live_qual_min_days,
        "min_win_rate": settings.live_qual_min_win_rate,
        "min_profit_factor": settings.live_qual_min_profit_factor,
        "max_drawdown_pct": settings.live_qual_max_drawdown_pct,
    }
    return {"qualified": qualified, "checks": checks, "metrics": metrics, "thresholds": thresholds}


def failed_checks_summary(result: dict) -> str:
    failed = [c["label"] for c in result["checks"] if not c["passed"]]
    return "Demo strategy not qualified for live trading. Failed: " + "; ".join(failed)
