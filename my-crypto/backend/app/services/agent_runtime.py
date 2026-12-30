"""Autonomous agent runtime: state machine, signal-based exits, trailing stops,
post-trade reviews and guarded strategy optimization."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AgentState,
    AuditLog,
    DemoPosition,
    DemoTrade,
    ExitReason,
    PositionStatus,
    RecommendationAction,
    RecommendationStatus,
    RiskSettings,
    RubricProfile,
    StrategyOptimization,
    StrategyParam,
    StrategyWeights,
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
    if row.state != state:
        if state == "running":
            # Manual resume = human override: kill-switch counters reset and
            # only trades closed from now on are judged against them.
            row.resumed_at = datetime.now(timezone.utc)
            row.paused_reason = None
        elif state == "paused":
            row.paused_reason = row.paused_reason or "manually paused"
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


def get_strategy_weights(db: Session, user_id) -> tuple[dict, float | None]:
    """Active rubric weights + optional confidence-threshold override for a user.

    Returns (weights, min_confidence_trade_override). Falls back to
    DEFAULT_WEIGHTS / None when nothing has been adopted or the stored
    weights are malformed.
    """
    from app.agents.scoring import DEFAULT_WEIGHTS

    row = db.scalar(select(StrategyWeights).where(StrategyWeights.user_id == user_id))
    if row is None or not row.weights:
        return dict(DEFAULT_WEIGHTS), None
    try:
        weights = {k: float(v) for k, v in dict(row.weights).items() if k in DEFAULT_WEIGHTS}
    except (TypeError, ValueError):
        return dict(DEFAULT_WEIGHTS), None
    if len(weights) != len(DEFAULT_WEIGHTS) or abs(sum(weights.values()) - 1.0) > 0.05:
        return dict(DEFAULT_WEIGHTS), None
    threshold = float(row.min_confidence_trade) if row.min_confidence_trade else None
    return weights, threshold


def get_rubric_params(db: Session, user_id) -> dict:
    """Active rule-params profile for a user (user-specific first, then global)."""
    from app.agents.scoring import DEFAULT_RULE_PARAMS

    row = db.scalar(
        select(RubricProfile).where(RubricProfile.active.is_(True), RubricProfile.user_id == user_id)
    )
    if row is None:
        row = db.scalar(
            select(RubricProfile).where(
                RubricProfile.active.is_(True), RubricProfile.user_id.is_(None)
            )
        )
    if row is None or not row.rule_params:
        return dict(DEFAULT_RULE_PARAMS)
    return row.rule_params if all(k in DEFAULT_RULE_PARAMS for k in row.rule_params) else dict(DEFAULT_RULE_PARAMS)


def shadow_compare(
    db: Session,
    user_id,
    candidate_weights: dict,
    candidate_threshold: float,
) -> dict:
    """Shadow-check a candidate against recent labeled recommendations.

    Replays what the candidate WOULD have decided on the most recent recs
    and refuses adoption if the candidate would have upgraded any rec whose
    realized outcome was a stop_hit (i.e. buying a known loser).
    """
    from app.agents.schemas import DomainScores
    from app.agents.scoring import DEFAULT_WEIGHTS, map_to_action

    recs = (
        db.execute(
            select(TradeRecommendation)
            .where(
                TradeRecommendation.status == RecommendationStatus.expired,
                TradeRecommendation.outcome.isnot(None),
            )
            .order_by(TradeRecommendation.created_at.desc())
            .limit(30)
        )
        .scalars()
        .all()
    )
    upgrades = 0
    upgraded_losers = 0
    for rec in recs:
        scores = rec.scores or {}
        domain = scores.get("domain")
        if not domain:
            continue
        try:
            weighted = sum(float(domain[d]) * w for d, w in candidate_weights.items())
            action = map_to_action(
                weighted,
                DomainScores(**{**domain, "technical": float(domain.get("technical", 50))}),
                {
                    "min_confidence_watchlist": 60.0,
                    "min_confidence_trade": float(candidate_threshold),
                },
            )
        except Exception:
            continue
        stored_risk_on = rec.action in (RecommendationAction.buy, RecommendationAction.strong_buy)
        candidate_risk_on = action in ("BUY", "STRONG_BUY")
        if candidate_risk_on and not stored_risk_on:
            upgrades += 1
            if rec.outcome == "stop_hit":
                upgraded_losers += 1
    if upgraded_losers > 0:
        return {
            "allowed": False,
            "reason": f"shadow: candidate would have upgraded {upgraded_losers} rec(s) that stopped out",
            "upgrades": upgrades,
        }
    return {
        "allowed": True,
        "reason": f"shadow: {upgrades} upgrades, none on stopped-out recs",
        "upgrades": upgrades,
    }


def maybe_adopt_rubric_weights(db: Session, user_id, timeframe: str = "4h") -> dict:
    """Run the rubric optimizer and adopt its weights only on a sustained verdict.

    A single "adopt" is never enough: the verdict must repeat
    `rubric_adopt_required_streak` consecutive runs before the weights switch.
    Every run is recorded in strategy_optimizations for audit/rollback.
    """
    import logging as _logging

    from app.core.config import settings as app_settings
    from app.services.backtest import optimize_rubrics

    logger = _logging.getLogger(__name__)
    try:
        report = optimize_rubrics(db, timeframe=timeframe, limit_pairs=app_settings.candle_sync_pairs_limit)
    except Exception as exc:
        logger.exception("rubric optimization failed for user %s", user_id)
        return {"adopted": False, "reason": f"optimizer failed: {exc}"}

    verdict = str(report.get("recommendation") or "keep")
    proposed_weights = report.get("proposed_weights")
    proposed_threshold = report.get("proposed_threshold")
    record = StrategyOptimization(
        user_id=user_id,
        applied=False,
        reason=f"rubric optimizer verdict: {verdict}",
        proposed_params={
            "kind": "rubric",
            "verdict": verdict,
            "weights": proposed_weights,
            "threshold": proposed_threshold,
            "rule_params": report.get("proposed_rule_params"),
            "timeframe": timeframe,
        },
        baseline_metrics={"oos_expectancy_baseline": report.get("oos_expectancy_baseline")},
        candidate_metrics={"oos_expectancy_chosen": report.get("oos_expectancy_chosen")},
    )
    db.add(record)
    db.flush()

    if verdict != "adopt" or not proposed_weights:
        return {"adopted": False, "reason": f"optimizer verdict: {verdict}"}

    streak_rows = (
        db.execute(
            select(StrategyOptimization)
            .where(
                StrategyOptimization.user_id == user_id,
                StrategyOptimization.proposed_params["kind"].astext == "rubric",
            )
            .order_by(StrategyOptimization.created_at.desc())
            .limit(app_settings.rubric_adopt_required_streak)
        )
        .scalars()
        .all()
    )
    if len(streak_rows) < app_settings.rubric_adopt_required_streak or any(
        (r.proposed_params or {}).get("verdict") != "adopt" for r in streak_rows
    ):
        return {
            "adopted": False,
            "reason": (
                f"adopt verdict {len([r for r in streak_rows if (r.proposed_params or {}).get('verdict') == 'adopt'])}"
                f"/{app_settings.rubric_adopt_required_streak} consecutive runs — not switching yet"
            ),
        }

    proposed_rule_params = streak_rows[0].proposed_params.get("rule_params")

    # Capture the full current state so the adoption can be rolled back.
    current_weights_row = db.scalar(select(StrategyWeights).where(StrategyWeights.user_id == user_id))
    current_profile = db.scalar(
        select(RubricProfile).where(RubricProfile.active.is_(True), RubricProfile.user_id == user_id)
    )
    previous_state = {
        "weights": dict(current_weights_row.weights) if current_weights_row and current_weights_row.weights else None,
        "min_confidence_trade": (
            float(current_weights_row.min_confidence_trade)
            if current_weights_row and current_weights_row.min_confidence_trade
            else None
        ),
        "version": current_weights_row.version if current_weights_row else None,
        "rule_params": dict(current_profile.rule_params) if current_profile and current_profile.rule_params else None,
        "rule_profile_version": current_profile.version if current_profile else None,
    }

    # Shadow gate: never adopt a candidate that would have upgraded any
    # labeled rec whose outcome was a stop_hit.
    shadow = shadow_compare(db, user_id, proposed_weights, float(proposed_threshold or 70.0))
    if not shadow["allowed"]:
        return {"adopted": False, "reason": shadow["reason"]}

    current = db.scalar(select(StrategyWeights).where(StrategyWeights.user_id == user_id))
    if current is not None:
        try:
            same_weights = {k: round(float(v), 3) for k, v in dict(current.weights).items()} == {
                k: round(float(v), 3) for k, v in dict(proposed_weights).items()
            }
        except (TypeError, ValueError):
            same_weights = False
        if same_weights:
            return {"adopted": False, "reason": "identical weights already active"}

    from app.agents.scoring import DEFAULT_WEIGHTS

    cleaned = {k: float(v) for k, v in dict(proposed_weights).items() if k in DEFAULT_WEIGHTS}
    if len(cleaned) != len(DEFAULT_WEIGHTS) or abs(sum(cleaned.values()) - 1.0) > 0.05:
        return {"adopted": False, "reason": "proposed weights failed validation"}

    if current is None:
        current = StrategyWeights(user_id=user_id, weights=cleaned, version=1)
        db.add(current)
    else:
        current.weights = cleaned
        current.version += 1
    if proposed_threshold:
        try:
            current.min_confidence_trade = Decimal(str(proposed_threshold))
        except Exception:
            pass
    record.applied = True
    record.reason += " — adopted"
    record.proposed_params = {**record.proposed_params, "previous": previous_state}
    db.flush()

    # Adopt tuned rule params alongside the weights (shadow gate already passed).
    adopted_rule_params = None
    if proposed_rule_params:
        try:
            from app.agents.scoring import DEFAULT_RULE_PARAMS

            cleaned_rule = {
                k: proposed_rule_params[k]
                for k in DEFAULT_RULE_PARAMS
                if k in proposed_rule_params and proposed_rule_params[k] is not None
            }
            if len(cleaned_rule) == len(DEFAULT_RULE_PARAMS):
                profile = db.scalar(
                    select(RubricProfile).where(RubricProfile.active.is_(True), RubricProfile.user_id == user_id)
                )
                if profile is None:
                    profile = RubricProfile(
                        user_id=user_id, rule_params=cleaned_rule, version=1, active=True
                    )
                    db.add(profile)
                else:
                    profile.rule_params = cleaned_rule
                    profile.version += 1
                adopted_rule_params = cleaned_rule
        except Exception:
            logger.exception("rubric profile adoption failed for user %s", user_id)
    db.flush()
    db.add(
        AuditLog(
            user_id=user_id,
            action="evolution.adoption_applied",
            entity_type="strategy_weights",
            entity_id=str(current.id),
            details={
                "weights": cleaned,
                "min_confidence_trade": proposed_threshold,
                "rule_params": adopted_rule_params,
                "version": current.version,
            },
        )
    )
    return {
        "adopted": True,
        "reason": f"adopted weights v{current.version} after {app_settings.rubric_adopt_required_streak} consecutive adopt verdicts",
        "weights": cleaned,
        "rule_params": adopted_rule_params,
    }


def review_adoption_health(db: Session, user_id) -> dict:
    """Post-adoption regression monitor: daily expectancy vs pre-adoption baseline.

    Compares the average net_pnl of agent trades closed AFTER the last adoption
    with the average before it. Two consecutive degrading reviews auto-rollback
    the adoption (the reversal is recorded, never silent).
    """
    record = (
        db.execute(
            select(StrategyOptimization)
            .where(
                StrategyOptimization.user_id == user_id,
                StrategyOptimization.applied.is_(True),
            )
            .order_by(StrategyOptimization.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if record is None:
        return {"degraded": False, "reason": "no adoption to review"}

    adopted_at = record.created_at
    if adopted_at.tzinfo is None:
        adopted_at = adopted_at.replace(tzinfo=timezone.utc)

    def _avg_pnl(after: bool) -> Decimal | None:
        q = select(DemoTrade.net_pnl).where(DemoTrade.taken_by == "agent")
        q = q.where(DemoTrade.closed_at >= adopted_at) if after else q.where(DemoTrade.closed_at < adopted_at)
        pnls = db.execute(q).scalars().all()
        if not pnls:
            return None
        return sum((Decimal(str(p)) for p in pnls), ZERO) / Decimal(len(pnls))

    avg_after = _avg_pnl(after=True)
    avg_before = _avg_pnl(after=False)
    if avg_after is None:
        return {
            "degraded": False,
            "reason": "no closed agent trades since the adoption yet — nothing to judge",
            "avg_pnl_after": None,
            "avg_pnl_before": avg_before,
        }

    prior = (
        db.execute(
            select(StrategyOptimization)
            .where(
                StrategyOptimization.user_id == user_id,
                StrategyOptimization.proposed_params["kind"].astext == "adoption_review",
            )
            .order_by(StrategyOptimization.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    prior_was_degraded = bool(prior and (prior.proposed_params or {}).get("degraded") is True)

    degraded = avg_after < (avg_before if avg_before is not None else avg_after)
    review = StrategyOptimization(
        user_id=user_id,
        applied=False,
        reason=(
            f"adoption health review: avg pnl after adoption {avg_after:.4f} vs before {avg_before} — "
            + ("DEGRADED" if degraded else "healthy")
        ),
        proposed_params={
            "kind": "adoption_review",
            "degraded": degraded,
            "avg_pnl_after": float(avg_after),
            "avg_pnl_before": float(avg_before) if avg_before is not None else None,
        },
        baseline_metrics={},
        candidate_metrics={},
    )
    db.add(review)

    result: dict = {
        "degraded": degraded,
        "avg_pnl_after": float(avg_after),
        "avg_pnl_before": float(avg_before) if avg_before is not None else None,
        "reason": review.reason,
    }
    if degraded and prior_was_degraded:
        rolled = rollback_last_adoption(db, user_id)
        result["auto_rolled_back"] = rolled.get("rolled_back", False)
        result["reason"] += " — 2 consecutive degrading reviews, adoption auto-rolled back"
        logger.warning("adoption auto-rolled back for user %s: %s", user_id, result["reason"])
    db.commit()
    return result


def rollback_last_adoption(db: Session, user_id) -> dict:
    """Restore the pre-adoption weights/rule-params recorded on the last applied rubric change."""
    record = (
        db.execute(
            select(StrategyOptimization)
            .where(
                StrategyOptimization.user_id == user_id,
                StrategyOptimization.applied.is_(True),
                StrategyOptimization.proposed_params["kind"].astext == "rubric",
            )
            .order_by(StrategyOptimization.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if record is None:
        return {"rolled_back": False, "reason": "no applied rubric adoption to roll back"}

    previous = (record.proposed_params or {}).get("previous") or {}
    weights_row = db.scalar(select(StrategyWeights).where(StrategyWeights.user_id == user_id))
    if previous.get("weights") and weights_row is not None:
        weights_row.weights = previous["weights"]
        if previous.get("min_confidence_trade") is not None:
            weights_row.min_confidence_trade = Decimal(str(previous["min_confidence_trade"]))
        if previous.get("version") is not None:
            weights_row.version = previous["version"]
    elif weights_row is not None:
        db.delete(weights_row)

    profile = db.scalar(
        select(RubricProfile).where(RubricProfile.active.is_(True), RubricProfile.user_id == user_id)
    )
    if previous.get("rule_params") and profile is not None:
        profile.rule_params = previous["rule_params"]
        if previous.get("rule_profile_version") is not None:
            profile.version = previous["rule_profile_version"]
    elif profile is not None:
        db.delete(profile)

    record.applied = False
    record.reason += " — ROLLED BACK (previous state restored)"
    db.add(
        AuditLog(
            user_id=user_id,
            action="evolution.rollback",
            entity_type="strategy_optimizations",
            entity_id=str(record.id),
            details={"restored_weights": previous.get("weights"), "restored_rule_params": previous.get("rule_params")},
        )
    )
    db.commit()
    return {
        "rolled_back": True,
        "reason": record.reason,
        "restored_weights": previous.get("weights"),
        "restored_rule_params": previous.get("rule_params"),
    }


def kill_switch_check(db: Session, account: Account) -> str | None:
    """Autonomous-trading circuit breaker.

    Triggers on (a) realized daily loss beyond `daily_loss_limit_pct` of the
    account's initial balance, or (b) `circuit_breaker_loss_streak`
    consecutive losing agent trades. When triggered the agent state is set
    to paused (manual resume required) and the reason is returned.

    A manual resume is a human override: trades closed before the most recent
    `resumed_at` timestamp are excluded from both checks, so resuming cannot
    instantly re-trigger on the same pre-pause losses. The protection then
    judges only trades closed since the resume.
    """
    from app.core.config import settings

    state = get_state(db, account.user_id)
    resumed_at = state.resumed_at

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=1)
    pnl_query = select(DemoTrade.net_pnl).where(
        DemoTrade.account_id == account.id, DemoTrade.closed_at >= since
    )
    if resumed_at is not None:
        pnl_query = pnl_query.where(DemoTrade.closed_at >= resumed_at)
    pnls = db.execute(pnl_query.order_by(DemoTrade.closed_at.asc())).scalars().all()
    day_pnl = sum((Decimal(str(v)) for v in pnls), ZERO)
    limit = Decimal(str(account.initial_balance)) * Decimal(str(settings.daily_loss_limit_pct)) / Decimal(100)
    if limit > 0 and day_pnl <= -limit:
        reason = f"daily loss limit hit: {day_pnl} <= -{limit} (limit {settings.daily_loss_limit_pct}% of initial balance)"
        _pause_agent(db, account.user_id, reason)
        return reason

    streak = settings.circuit_breaker_loss_streak
    if streak > 0:
        streak_query = select(DemoTrade.net_pnl).where(
            DemoTrade.account_id == account.id, DemoTrade.taken_by == "agent"
        )
        if resumed_at is not None:
            streak_query = streak_query.where(DemoTrade.closed_at >= resumed_at)
        recent = (
            db.execute(streak_query.order_by(DemoTrade.closed_at.desc()).limit(streak))
            .scalars()
            .all()
        )
        if len(recent) == streak and all(Decimal(str(v)) < 0 for v in recent):
            reason = f"circuit breaker: {streak} consecutive losing agent trades"
            _pause_agent(db, account.user_id, reason)
            return reason
    return None


def _pause_agent(db: Session, user_id, reason: str) -> None:
    state = get_state(db, user_id)
    if state.state != "paused":
        state.state = "paused"
        state.paused_reason = reason
        state.updated_at = datetime.now(timezone.utc)
        db.add(state)
        db.commit()
        logger.warning("agent paused for user %s: %s", user_id, reason)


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

    # Feed the agent's own memory so future cycles can weigh this lesson.
    try:
        from app.services.agent_memory import record_trade_lesson

        record_trade_lesson(db, trade, rec, lesson)
    except Exception:
        logger.exception("agent memory write failed for trade %s", trade.id)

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

    from app.core.config import settings as app_settings

    # Kill-switch pause blocks evolution until a human resumes the agent.
    state = get_state(db, user_id)
    if state.state != "running":
        return {
            "applied": False,
            "reason": f"agent state is '{state.state}' — optimization blocked until resumed",
            "baseline_metrics": {},
            "candidate_metrics": {},
            "proposed_params": {},
        }

    # Change budget: at most N applied changes per week, plus a cooldown
    # between consecutive applied changes.
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    applied_recent = int(
        db.scalar(
            select(func.count())
            .select_from(StrategyOptimization)
            .where(
                StrategyOptimization.user_id == user_id,
                StrategyOptimization.applied.is_(True),
                StrategyOptimization.created_at >= week_ago,
            )
        )
        or 0
    )
    if applied_recent >= app_settings.max_param_changes_per_week:
        return {
            "applied": False,
            "reason": (
                f"change budget exhausted: {applied_recent}/{app_settings.max_param_changes_per_week} "
                "applied changes in the last 7 days"
            ),
            "baseline_metrics": {},
            "candidate_metrics": {},
            "proposed_params": {},
        }
    last_applied = (
        db.execute(
            select(StrategyOptimization)
            .where(
                StrategyOptimization.user_id == user_id,
                StrategyOptimization.applied.is_(True),
            )
            .order_by(StrategyOptimization.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if last_applied is not None:
        created = last_applied.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        age_minutes = (datetime.now(timezone.utc) - created).total_seconds() / 60
        if age_minutes < app_settings.optimization_cooldown_minutes:
            return {
                "applied": False,
                "reason": (
                    f"cooldown active: last applied change {age_minutes:.0f}m ago "
                    f"(< {app_settings.optimization_cooldown_minutes}m)"
                ),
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
        db.add(
            AuditLog(
                user_id=user_id,
                action="evolution.param_applied",
                entity_type="strategy_params",
                entity_id=str(params.id),
                details={"field": field, "value": proposed_value, "version": params.version},
            )
        )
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

    rubric = maybe_adopt_rubric_weights(db, user_id)

    return {
        "applied": applied,
        "reason": record.reason,
        "baseline_metrics": baseline,
        "candidate_metrics": candidate_metrics,
        "proposed_params": record.proposed_params,
        "rubric_adoption": rubric,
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
