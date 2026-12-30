from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession
from app.db.models import (
    AgentAnalysis,
    AgentMemory,
    AgentRun,
    AgentState,
    DemoTrade,
    RiskSettings,
    RubricProfile,
    StrategyOptimization,
    StrategyWeights,
    TradeRecommendation,
)
from app.schemas.trading import PerformanceOut

logger = logging.getLogger(__name__)

router = APIRouter(tags=["app"])


class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    pair_symbol: str
    crypto_name: str
    action: str
    status: str
    current_price: Decimal
    entry_price: Decimal | None
    entry_range_low: Decimal | None
    entry_range_high: Decimal | None
    stop_loss: Decimal | None
    target_1: Decimal | None
    target_2: Decimal | None
    risk_reward_ratio: Decimal | None
    position_size_quote: Decimal | None
    confidence: Decimal
    timeframe: str
    expected_holding_period: str | None
    technical_explanation: str
    fundamental_explanation: str | None
    chart_explanation: str | None
    sentiment_explanation: str | None
    risk_assessment: str | None
    invalidation_conditions: list | None
    data_sources: list | None
    scores: dict | None
    expires_at: datetime | None
    created_at: datetime


@router.get("/recommendations", response_model=list[RecommendationOut])
def list_recommendations(
    db: DbSession,
    current_user: CurrentUser,
    status_filter: str | None = Query(None, alias="status"),
    action: str | None = Query(None),
    symbol: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
) -> list[RecommendationOut]:
    query = select(TradeRecommendation)
    if status_filter:
        query = query.where(TradeRecommendation.status == status_filter)
    if action:
        query = query.where(TradeRecommendation.action == action)
    if symbol:
        query = query.where(TradeRecommendation.pair_symbol.ilike(f"%{symbol}%"))
    rows = (
        db.execute(query.order_by(TradeRecommendation.created_at.desc()).limit(limit))
        .scalars()
        .all()
    )
    return [RecommendationOut.model_validate(r) for r in rows]


@router.get("/recommendations/{rec_id}", response_model=RecommendationOut)
def get_recommendation(rec_id: UUID, db: DbSession, current_user: CurrentUser) -> RecommendationOut:
    rec = db.get(TradeRecommendation, rec_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    return RecommendationOut.model_validate(rec)


class AgentAnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agent_name: str
    verdict: str | None
    score: Decimal | None
    payload: dict | None
    created_at: datetime


class AgentRunOut(BaseModel):
    id: UUID
    run_type: str
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    summary: dict | None
    error: str | None


class AgentRunDetail(AgentRunOut):
    analyses: list[AgentAnalysisOut]


@router.get("/agents/runs", response_model=list[AgentRunOut])
def list_agent_runs(
    db: DbSession, current_user: CurrentUser, limit: int = Query(30, ge=1, le=100)
) -> list[AgentRunOut]:
    rows = (
        db.execute(select(AgentRun).order_by(AgentRun.started_at.desc()).limit(limit))
        .scalars()
        .all()
    )
    return [
        AgentRunOut(
            id=r.id,
            run_type=r.run_type,
            trigger=r.trigger,
            status=r.status.value if hasattr(r.status, "value") else str(r.status),
            started_at=r.started_at,
            finished_at=r.finished_at,
            summary=_scoped_summary(r.summary, current_user.id),
            error=r.error,
        )
        for r in rows
    ]


def _scoped_summary(summary: dict | None, user_id) -> dict | None:
    """Hide other accounts' auto-execution results from a run summary.

    Analysis cycles are global but order fills/skips are per-account;
    only entries belonging to the requesting user (or user-less global
    entries) are returned.
    """
    if not summary:
        return summary
    scoped = dict(summary)
    auto = scoped.get("auto_executed")
    if isinstance(auto, list):
        scoped["auto_executed"] = [
            e for e in auto if isinstance(e, dict) and (e.get("user_id") is None or e.get("user_id") == str(user_id))
        ]
    return scoped


@router.get("/agents/runs/{run_id}", response_model=AgentRunDetail)
def get_agent_run(run_id: UUID, db: DbSession, current_user: CurrentUser) -> AgentRunDetail:
    run = db.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Agent run not found")
    analyses = (
        db.execute(
            select(AgentAnalysis)
            .where(AgentAnalysis.run_id == run.id)
            .order_by(AgentAnalysis.created_at.asc())
        )
        .scalars()
        .all()
    )
    return AgentRunDetail(
        id=run.id,
        run_type=run.run_type,
        trigger=run.trigger,
        status=run.status.value if hasattr(run.status, "value") else str(run.status),
        started_at=run.started_at,
        finished_at=run.finished_at,
        summary=_scoped_summary(run.summary, current_user.id),
        error=run.error,
        analyses=[AgentAnalysisOut.model_validate(a) for a in analyses],
    )


class EvolutionStatusOut(BaseModel):
    agent_state: str
    optimizer_ready: bool
    closed_agent_trades: int
    min_trades_required: int
    weights: dict
    weights_version: int
    weights_adopted: bool
    min_confidence_trade_override: float | None
    rubric_params: dict
    rubric_profile_version: int | None
    memory_counts: dict
    recent_memory: list[dict]
    optimizations: list[dict]


@router.get("/agents/evolution", response_model=EvolutionStatusOut)
def get_evolution_status(db: DbSession, current_user: CurrentUser) -> EvolutionStatusOut:
    """Current self-evolution state: adopted weights/rubric params, memory and optimization audit."""
    from sqlalchemy import func

    from app.core.config import settings
    from app.services.agent_runtime import get_rubric_params, get_state, get_strategy_weights

    state = get_state(db, current_user.id)
    weights, threshold = get_strategy_weights(db, current_user.id)
    weights_row = db.scalar(select(StrategyWeights).where(StrategyWeights.user_id == current_user.id))
    profile = db.scalar(
        select(RubricProfile).where(RubricProfile.active.is_(True), RubricProfile.user_id == current_user.id)
    )
    rubric_params = get_rubric_params(db, current_user.id)

    closed = int(
        db.scalar(
            select(func.count())
            .select_from(DemoTrade)
            .where(DemoTrade.taken_by == "agent")
        )
        or 0
    )
    memory_rows = (
        db.execute(select(AgentMemory).order_by(AgentMemory.created_at.desc()).limit(100))
        .scalars()
        .all()
    )
    counts: dict[str, int] = {}
    for row in memory_rows:
        counts[row.kind] = counts.get(row.kind, 0) + 1
    opt_rows = (
        db.execute(
            select(StrategyOptimization)
            .where(StrategyOptimization.user_id == current_user.id)
            .order_by(StrategyOptimization.created_at.desc())
            .limit(10)
        )
        .scalars()
        .all()
    )
    return EvolutionStatusOut(
        agent_state=state.state,
        optimizer_ready=closed >= settings.rubric_adopt_required_streak and closed >= 20,
        closed_agent_trades=closed,
        min_trades_required=20,
        weights=weights,
        weights_version=weights_row.version if weights_row else 0,
        weights_adopted=weights_row is not None,
        min_confidence_trade_override=threshold,
        rubric_params=rubric_params,
        rubric_profile_version=profile.version if profile else None,
        memory_counts=counts,
        recent_memory=[
            {"kind": m.kind, "symbol": m.symbol, "strength": float(m.strength), "text": m.text}
            for m in memory_rows[:5]
        ],
        optimizations=[
            {
                "applied": r.applied,
                "reason": r.reason,
                "proposed_params": r.proposed_params,
                "created_at": r.created_at.isoformat(),
            }
            for r in opt_rows
        ],
    )


@router.post("/agents/evolution/rollback")
def rollback_evolution(db: DbSession, current_user: CurrentUser) -> dict:
    """Undo the latest adopted rubric-weight change (restores previous state)."""
    from app.services.agent_runtime import rollback_last_adoption

    result = rollback_last_adoption(db, current_user.id)
    db.commit()
    if not result.get("rolled_back"):
        raise HTTPException(status_code=404, detail=result.get("reason", "nothing to roll back"))
    return result


@router.post("/agents/run-now")
def run_agents_now(db: DbSession, current_user: CurrentUser) -> dict:
    """Trigger the full AI pipeline in the background worker: refresh market
    data, analyze, decide, auto-execute actionable recommendations on demo."""
    from app.workers.tasks import run_pipeline_task

    try:
        task = run_pipeline_task.delay()
        return {
            "status": "dispatched",
            "task_id": task.id,
            "message": "AI pipeline started in the background. Results appear on this page and in Agent Activity within a couple of minutes.",
        }
    except Exception as exc:
        logger.warning("celery dispatch failed (%s); running inline", exc)
        from app.agents.orchestrator import run_full_analysis
        from app.services import market_data
        from app.services.demo_engine import execute_actionable_recommendations, record_auto_execution

        errors: list[str] = []
        try:
            market_data.snapshot_markets(db)
        except Exception as e:
            errors.append(f"snapshots: {e}")
            db.rollback()
        try:
            market_data.update_candles(db)
        except Exception:
            errors.append("candle refresh conflict; used stored candles")
            db.rollback()
        analysis = run_full_analysis(db)
        executed = execute_actionable_recommendations(db)
        record_auto_execution(analysis.get("run_id"), executed)
        return {
            "status": "completed",
            "steps": {"candidates": len(analysis.get("candidates", [])), "decisions": len(analysis.get("decisions", []))},
            "auto_executed": executed,
            "errors": errors,
        }


@router.get("/performance/{account_type}", response_model=PerformanceOut)
def get_performance(account_type: str, db: DbSession, current_user: CurrentUser) -> PerformanceOut:
    if account_type not in ("demo", "live"):
        raise HTTPException(status_code=400, detail="account_type must be demo or live")
    from app.db.models import DemoTrade, LiveTrade
    from app.services import demo_engine, performance

    account = demo_engine.get_account(db, current_user.id, account_type)
    trade_cls = LiveTrade if account_type == "live" else DemoTrade
    result = performance.compute_performance(db, account, trade_cls=trade_cls)
    return PerformanceOut(**result)


class RiskSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    risk_per_trade_pct: Decimal
    max_open_risk_pct: Decimal
    max_daily_trades: int
    max_portfolio_exposure_pct: Decimal
    min_confidence_watchlist: Decimal
    min_confidence_trade: Decimal
    min_risk_reward_ratio: Decimal
    slippage_bps: Decimal
    taker_fee_bps: Decimal
    updated_at: datetime


class RiskSettingsUpdate(BaseModel):
    risk_per_trade_pct: Decimal | None = None
    max_open_risk_pct: Decimal | None = None
    max_daily_trades: int | None = None
    max_portfolio_exposure_pct: Decimal | None = None
    min_confidence_watchlist: Decimal | None = None
    min_confidence_trade: Decimal | None = None
    min_risk_reward_ratio: Decimal | None = None
    slippage_bps: Decimal | None = None
    taker_fee_bps: Decimal | None = None


def _risk_row(db: DbSession, current_user) -> RiskSettings:
    from app.agents.risk import get_risk_settings

    return get_risk_settings(db, current_user.id)


@router.get("/risk/settings", response_model=RiskSettingsOut)
def get_risk_settings(db: DbSession, current_user: CurrentUser) -> RiskSettingsOut:
    return RiskSettingsOut.model_validate(_risk_row(db, current_user))


@router.put("/risk/settings", response_model=RiskSettingsOut)
def update_risk_settings(payload: RiskSettingsUpdate, db: DbSession, current_user: CurrentUser) -> RiskSettingsOut:
    row = _risk_row(db, current_user)
    updates = payload.model_dump(exclude_unset=True)
    _guard_risk_limits(updates)
    for key, value in updates.items():
        if value is not None:
            setattr(row, key, value)
    row.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    return RiskSettingsOut.model_validate(row)


def _guard_risk_limits(updates: dict) -> None:
    risk = updates.get("risk_per_trade_pct")
    max_open = updates.get("max_open_risk_pct")
    if risk is not None and (risk <= 0 or risk > 5):
        raise HTTPException(status_code=400, detail="risk_per_trade_pct must be between 0 and 5")
    if max_open is not None and (max_open <= 0 or max_open > 20):
        raise HTTPException(status_code=400, detail="max_open_risk_pct must be between 0 and 20")
    rr = updates.get("min_risk_reward_ratio")
    if rr is not None and rr < 1:
        raise HTTPException(status_code=400, detail="min_risk_reward_ratio must be at least 1")


@router.get("/meta")
def get_meta(db: DbSession, current_user: CurrentUser) -> dict:
    from app.core.config import settings as app_settings

    return {
        "app_name": app_settings.app_name,
        "version": "0.1.0",
        "live_trading_enabled": app_settings.live_trading_enabled,
        "exchange_id": app_settings.exchange_id,
        "scan_top_n": app_settings.crypto_scan_top_n,
        "timeframes": app_settings.timeframe_list,
        "agent_analysis_interval_minutes": app_settings.agent_analysis_interval_minutes,
        "scanner_interval_minutes": app_settings.scanner_interval_minutes,
        "demo_initial_balance": app_settings.demo_initial_balance,
        "openai_configured": bool(app_settings.openai_api_key),
    }
