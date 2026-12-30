from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, TypedDict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import risk as risk_agent
from app.agents import scoring
from app.agents import validation as validation_agent
from app.agents.llm import get_llm
from app.agents.schemas import AgentInterpretation, FinalDecision, TradeRecommendationOut
from app.agents.sentiment import sentiment_evidence
from app.core.config import settings
from app.db.models import (
    Account,
    AgentAnalysis,
    AgentRun,
    MarketSnapshot,
    RecommendationAction,
    RecommendationStatus,
    RunStatus,
    TradeRecommendation,
    TradingPair,
)
from app.services.analysis import fundamental_evidence, technical_evidence

logger = logging.getLogger(__name__)


class AnalysisState(TypedDict, total=False):
    run_id: str
    timeframe: str
    candidates: list[dict]
    evidence: dict
    decisions: list[dict]
    errors: list[str]


def _deterministic_interpretation(role: str, evidence: dict, score: float) -> AgentInterpretation:
    verdict = "neutral"
    if score >= 60:
        verdict = "bullish"
    elif score <= 40:
        verdict = "bearish"
    return AgentInterpretation(
        verdict=verdict,
        summary=f"Deterministic rubric score {score:.0f}/100 for {role} analysis. LLM interpretation unavailable (no API key configured).",
        key_points=[],
        risk_flags=[],
        reliability="medium",
    )


def _interpret(role: str, evidence: dict, score: float) -> AgentInterpretation:
    llm = get_llm()
    parsed = llm.interpret(role, evidence, AgentInterpretation)
    if parsed is None:
        return _deterministic_interpretation(role, evidence, score)
    return parsed


def gather_evidence(db: Session, pair: TradingPair, snapshot: MarketSnapshot | None, timeframe: str) -> dict:
    coin = pair.cryptocurrency
    evidence: dict[str, Any] = {"pair": pair.symbol, "timeframe": timeframe}

    evidence["market"] = {
        "price": float(snapshot.price) if snapshot else None,
        "change_pct_24h": float(snapshot.change_pct_24h) if snapshot and snapshot.change_pct_24h else None,
        "volume_24h_usd": float(snapshot.volume_24h) if snapshot and snapshot.volume_24h else None,
        "spread_bps": float(snapshot.spread_bps) if snapshot and snapshot.spread_bps else None,
        "liquidity_score": float(snapshot.liquidity_score) if snapshot and snapshot.liquidity_score else None,
        "snapshot_at": snapshot.snapshot_at.isoformat() if snapshot else None,
    }
    evidence["liquidity"] = dict(evidence["market"])
    evidence["liquidity"]["rel_volume"] = None

    try:
        evidence["technical"] = technical_evidence(db, pair)
        evidence["technical"]["primary_timeframe"] = timeframe
        primary = evidence["technical"]["timeframes"].get(timeframe) or next(
            (v for v in evidence["technical"]["timeframes"].values() if v.get("status") == "ok"), {}
        )
        primary_analysis = primary.get("analysis", {})
        evidence["liquidity"]["rel_volume"] = primary_analysis.get("rel_volume")
        evidence["chart"] = primary_analysis
    except Exception:
        logger.exception("technical evidence failed for %s", pair.symbol)
        evidence["technical"] = {"status": "insufficient_data", "timeframes": {}}
        evidence["chart"] = {}

    if coin:
        try:
            evidence["fundamental"] = fundamental_evidence(db, coin)
        except Exception:
            logger.exception("fundamental evidence failed for %s", pair.symbol)
            evidence["fundamental"] = {"status": "no_data"}
        try:
            evidence["sentiment"] = sentiment_evidence(coin.name, pair.base_symbol)
        except Exception:
            logger.exception("sentiment evidence failed for %s", pair.symbol)
            evidence["sentiment"] = {"status": "no_data"}
    else:
        evidence["fundamental"] = {"status": "no_data"}
        evidence["sentiment"] = {"status": "no_data"}

    return evidence


def _latest_snapshot(db: Session, pair_id) -> MarketSnapshot | None:
    return (
        db.execute(
            select(MarketSnapshot)
            .where(MarketSnapshot.trading_pair_id == pair_id)
            .order_by(MarketSnapshot.snapshot_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )


def analyze_candidate(
    db: Session,
    pair: TradingPair,
    timeframe: str,
    weights: dict | None = None,
    min_confidence_trade_override: float | None = None,
    rule_params: dict | None = None,
) -> tuple[dict, list[AgentAnalysis]]:
    snapshot = _latest_snapshot(db, pair.id)
    evidence = gather_evidence(db, pair, snapshot, timeframe)
    scores = scoring.compute_domain_scores(evidence, rule_params=rule_params)
    evidence["rule_params_used"] = rule_params or scoring.DEFAULT_RULE_PARAMS
    weights = weights or scoring.DEFAULT_WEIGHTS
    weighted = scoring.weighted_total(scores, weights)
    quality = scoring.evidence_quality(evidence)
    evidence["weights_used"] = weights
    evidence["min_confidence_trade_override"] = min_confidence_trade_override

    try:
        from app.services.agent_memory import inject_into_evidence

        account = _planning_account(db)
        evidence["memory"] = inject_into_evidence(
            db, pair.symbol, planning_user_id=account.user_id if account else None
        )
    except Exception:
        logger.exception("memory injection failed for %s", pair.symbol)
        evidence["memory"] = {"recent_lessons": [], "self_stats": {}}

    interpretations: dict[str, AgentInterpretation] = {}
    interpretations["technical"] = _interpret("Technical Analysis Agent", evidence["technical"], scores.technical)
    interpretations["fundamental"] = _interpret("Fundamental Analysis Agent", evidence["fundamental"], scores.fundamental)
    interpretations["chart"] = _interpret("Chart Pattern Agent", {"chart": evidence["chart"], "technical_primary": evidence["technical"].get("timeframes", {}).get(timeframe, {})}, scores.chart)
    interpretations["sentiment"] = _interpret("News and Sentiment Agent", evidence["sentiment"], scores.sentiment)

    analyses = []
    for agent_name, interpretation in interpretations.items():
        analyses.append(
            AgentAnalysis(
                agent_name=agent_name,
                cryptocurrency_id=pair.cryptocurrency_id,
                trading_pair_id=pair.id,
                timeframe=timeframe,
                verdict=interpretation.verdict,
                score=Decimal(str(scores.model_dump()[_agent_score_key(agent_name)])),
                confidence=Decimal(str(quality)),
                payload={
                    "summary": interpretation.summary,
                    "key_points": interpretation.key_points,
                    "risk_flags": interpretation.risk_flags,
                    "reliability": interpretation.reliability,
                },
            )
        )

    evidence["scores"] = scores.model_dump()
    evidence["weighted_total"] = weighted
    evidence["evidence_quality"] = quality
    evidence["interpretations"] = {
        k: {"verdict": v.verdict, "summary": v.summary, "risk_flags": v.risk_flags, "reliability": v.reliability}
        for k, v in interpretations.items()
    }
    return evidence, analyses


def _agent_score_key(agent_name: str) -> str:
    mapping = {
        "technical": "technical",
        "fundamental": "fundamental",
        "chart": "chart",
        "sentiment": "sentiment",
    }
    return mapping.get(agent_name, "technical")


def decide(db: Session, pair: TradingPair, evidence: dict, timeframe: str, account=None) -> FinalDecision:
    scores = scoring.DomainScores(**evidence["scores"])
    weighted = evidence["weighted_total"]
    quality = evidence["evidence_quality"]

    verdicts = [v["verdict"] for v in evidence["interpretations"].values() if v.get("reliability") != "low"]
    gate = scoring.llm_gate(verdicts)

    thresholds = {
        "min_confidence_watchlist": float(Decimal(str(settings.min_confidence_watchlist))),
        "min_confidence_trade": float(Decimal(str(settings.min_confidence_trade))),
    }
    weights_used = evidence.get("weights_used") or scoring.DEFAULT_WEIGHTS
    override_threshold = evidence.get("min_confidence_trade_override")
    if override_threshold:
        thresholds["min_confidence_trade"] = float(override_threshold)
    action = scoring.map_to_action(weighted, scores, thresholds, gate=gate)

    market_price = evidence["market"]["price"]
    entry_price = Decimal(str(market_price)) if market_price else None
    risk_plan = None
    validation = validation_agent.ValidationResult(passed=False, failures=["not evaluated"])
    notes: list[str] = []

    if action in ("STRONG_BUY", "BUY"):
        primary_analysis = evidence["technical"]["timeframes"].get(timeframe, {}).get("analysis", {})
        atr = _infer_atr(db, pair, timeframe)
        support = primary_analysis.get("support")
        risk_plan = risk_agent.plan_position(
            db,
            account,
            pair.symbol,
            entry_price=entry_price,
            atr_value=Decimal(str(atr)) if atr else (entry_price * Decimal("0.02")),
            support_level=Decimal(str(support)) if support else None,
            quote_volume_24h=Decimal(str(evidence["market"]["volume_24h_usd"] or 0)),
            action=action,
        )
        if risk_plan.rejected_reasons:
            action = "WAIT" if "risk/reward" in " ".join(risk_plan.rejected_reasons) else action
            if any("exceed max" in r or "limit reached" in r for r in risk_plan.rejected_reasons):
                action = "WAIT"
        validation = validation_agent.validate_trade(
            evidence=evidence,
            action=action,
            entry_price=risk_plan.entry_price if risk_plan else entry_price,
            stop_loss=risk_plan.stop_loss if risk_plan else None,
            target_1=risk_plan.target_1 if risk_plan else None,
            target_2=risk_plan.target_2 if risk_plan else None,
            risk_reward_ratio=risk_plan.risk_reward_ratio if risk_plan else None,
            position_size_quote=risk_plan.position_size_quote if risk_plan else None,
            timeframe=timeframe,
            min_risk_reward=Decimal(str(settings.min_risk_reward_ratio)),
            min_notional=Decimal(5),
        )
    elif action in ("EXIT", "HOLD", "WAIT", "AVOID"):
        atr = _infer_atr(db, pair, timeframe)
        primary_analysis = evidence["technical"]["timeframes"].get(timeframe, {}).get("analysis", {})
        support = primary_analysis.get("support")
        risk_plan = risk_agent.plan_position(
            db,
            None,
            pair.symbol,
            entry_price=entry_price,
            atr_value=Decimal(str(atr)) if atr else (entry_price * Decimal("0.02")),
            support_level=Decimal(str(support)) if support else None,
            quote_volume_24h=Decimal(str(evidence["market"]["volume_24h_usd"] or 0)),
            action=action,
            hypothetical=True,
        )
        notes.append("hypothetical watch plan: what the AI would do if this signal fired")
        validation = validation_agent.ValidationResult(
            passed=True, warnings=["no trade execution required for this action"]
        )

    past_performance = None
    if account is not None:
        try:
            from app.services.performance import past_agent_performance

            past_performance = past_agent_performance(db, account)
        except Exception:
            logger.exception("past performance lookup failed for %s", pair.symbol)
    confidence = scoring.confidence_score(weighted, quality, past_performance=past_performance)
    if gate == "bearish":
        notes.append("reliable bearish agent verdicts capped the action level")
    for warning in validation.warnings:
        notes.append(f"validation warning: {warning}")

    recommendation = None
    if action in ("STRONG_BUY", "BUY", "WAIT", "HOLD", "AVOID", "EXIT"):
        recommendation = _build_recommendation(
            db, pair, evidence, action, confidence, timeframe, risk_plan, validation
        )
    return FinalDecision(
        pair_symbol=pair.symbol,
        action=action,
        confidence=confidence,
        scores=scores,
        weighted_total=weighted,
        recommendation=recommendation,
        validation=validation,
        risk=risk_plan,
        notes=notes,
    )


def _infer_atr(db: Session, pair: TradingPair, timeframe: str) -> float | None:
    from app.db.models import TechnicalIndicator

    row = (
        db.execute(
            select(TechnicalIndicator)
            .where(
                TechnicalIndicator.trading_pair_id == pair.id,
                TechnicalIndicator.timeframe == timeframe,
            )
            .order_by(TechnicalIndicator.computed_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    return float(row.atr_14) if row and row.atr_14 else None


def _build_recommendation(
    db: Session,
    pair: TradingPair,
    evidence: dict,
    action: str,
    confidence: float,
    timeframe: str,
    risk_plan,
    validation,
) -> TradeRecommendationOut:
    interpretations = evidence["interpretations"]
    coin = pair.cryptocurrency
    risk_plan_payload = risk_plan.model_dump(mode="json") if risk_plan else None
    invalidation = [
        "Price closes below stop-loss level",
        "Primary trend flips to the opposite direction on the decision timeframe",
        "Volume collapses below 20-bar average while price stalls",
        "Material negative news or project-specific adverse event",
    ]
    if action in ("STRONG_BUY", "BUY") and risk_plan:
        invalidation.append(
            f"Entry not filled within entry range and signal expires at {risk_agent.signal_expiry(timeframe).isoformat()}"
        )
    return TradeRecommendationOut(
        cryptocurrency_name=coin.name if coin else pair.base_symbol,
        pair_symbol=pair.symbol,
        trading_pair_id=pair.id,
        cryptocurrency_id=pair.cryptocurrency_id or pair.id,
        action=action,
        current_price=Decimal(str(evidence["market"]["price"] or 0)),
        entry_price=risk_plan.entry_price if risk_plan else None,
        entry_range_low=(risk_plan.entry_price * Decimal("0.995")) if risk_plan else None,
        entry_range_high=(risk_plan.entry_price * Decimal("1.005")) if risk_plan else None,
        stop_loss=risk_plan.stop_loss if risk_plan else None,
        target_1=risk_plan.target_1 if risk_plan else None,
        target_2=risk_plan.target_2 if risk_plan else None,
        risk_reward_ratio=risk_plan.risk_reward_ratio if risk_plan else None,
        position_size_quote=risk_plan.position_size_quote if risk_plan else None,
        position_size_base=risk_plan.position_size_base if risk_plan else None,
        estimated_fee=risk_plan.estimated_fee if risk_plan else None,
        estimated_slippage_bps=risk_plan.estimated_slippage_bps if risk_plan else None,
        confidence=confidence,
        timeframe=timeframe,
        expected_holding_period=risk_agent.holding_period_for_timeframe(timeframe),
        technical_explanation=_explanation(interpretations["technical"], evidence["technical"]),
        fundamental_explanation=_explanation(interpretations["fundamental"], evidence["fundamental"]),
        chart_explanation=_explanation(interpretations["chart"], evidence.get("chart", {})),
        sentiment_explanation=_explanation(interpretations["sentiment"], evidence["sentiment"]),
        risk_assessment=(
            "Rejected reasons: " + "; ".join(risk_plan.rejected_reasons)
            if risk_plan and risk_plan.rejected_reasons
            else (
                f"Stop {risk_plan.stop_loss}, targets {risk_plan.target_1}/{risk_plan.target_2}, "
                f"R/R {risk_plan.risk_reward_ratio}, risk {risk_plan.risk_pct_of_equity}% of equity."
                if risk_plan
                else "No position sizing applicable for this action."
            )
        )
        + (f" Validation: {'passed' if validation.passed else 'FAILED: ' + ', '.join(validation.failures)}"),
        data_sources=[
            {"provider": "coingecko", "detail": "market data and fundamentals"},
            {"provider": "defillama", "detail": "TVL"},
            {"provider": "alternative.me", "detail": "fear & greed"},
            {"provider": f"ccxt:{pair.exchange_id}", "detail": "candles and tickers"},
            {"provider": "rss", "detail": "news headlines"},
        ],
        invalidation_conditions=invalidation,
        scores={
            "domain": evidence["scores"],
            "weighted_total": evidence["weighted_total"],
            "evidence_quality": evidence["evidence_quality"],
            "weights": evidence.get("weights_used", scoring.DEFAULT_WEIGHTS),
            "interpretations": evidence["interpretations"],
            "validation": validation.model_dump(mode="json"),
            "risk_checks": risk_plan_payload["checks"] if risk_plan_payload else {},
        },
        expires_at=risk_agent.signal_expiry(timeframe),
        run_id=None,
    )


def _explanation(interpretation: dict | AgentInterpretation, evidence: dict) -> str:
    if isinstance(interpretation, AgentInterpretation):
        summary = interpretation.summary
        points = interpretation.key_points
        flags = interpretation.risk_flags
    else:
        summary = interpretation.get("summary", "")
        points = interpretation.get("key_points", [])
        flags = interpretation.get("risk_flags", [])
    status = evidence.get("status")
    if status:
        summary += f" [data status: {status}]"
    if points:
        summary += " Key points: " + "; ".join(points)
    if flags:
        summary += " Risk flags: " + "; ".join(flags)
    return summary


def _planning_account(db: Session):
    """Demo account used for risk planning — prefer the account that auto-trades."""
    trading = db.scalar(
        select(Account).where(Account.account_type == "demo", Account.auto_trade.is_(True)).limit(1)
    )
    if trading is not None:
        return trading
    return db.scalar(select(Account).where(Account.account_type == "demo").limit(1))


def run_full_analysis(db: Session, timeframe: str = "4h", candidate_limit: int | None = None) -> dict:
    from langgraph.graph import END, START, StateGraph

    from app.services.scanner import scan_market

    candidate_limit = candidate_limit or settings.agent_llm_top_n
    run = AgentRun(run_type="analysis", trigger="schedule", status=RunStatus.running)
    db.add(run)
    db.flush()
    run_id = str(run.id)

    class GraphState(TypedDict, total=False):
        candidates: list[dict]
        evidence_map: dict
        decisions: list[dict]
        errors: list[str]

    def node_select_candidates(state: GraphState) -> dict:
        try:
            candidates = scan_market(db, timeframe=timeframe)
        except Exception as exc:
            logger.exception("scan failed inside analysis graph")
            return {"candidates": [], "errors": [f"scan failed: {exc}"]}
        top = candidates[:candidate_limit]
        return {
            "candidates": [
                {"pair_id": c.pair_id, "symbol": c.symbol, "scan_score": c.scan_score}
                for c in top
            ]
        }

    def node_analyze(state: GraphState) -> dict:
        account = _planning_account(db)
        weights, threshold_override = scoring.DEFAULT_WEIGHTS, None
        rubric_params = None
        if account is not None:
            try:
                from app.services.agent_runtime import get_rubric_params, get_strategy_weights

                weights, threshold_override = get_strategy_weights(db, account.user_id)
                rubric_params = get_rubric_params(db, account.user_id)
            except Exception:
                logger.exception("strategy weights lookup failed; using defaults")
        evidence_map: dict = {}
        errors: list[str] = list(state.get("errors", []))
        for candidate in state.get("candidates", []):
            pair = db.get(TradingPair, candidate["pair_id"])
            if pair is None:
                errors.append(f"pair {candidate['pair_id']} not found")
                continue
            try:
                evidence, analyses = analyze_candidate(
                    db,
                    pair,
                    timeframe,
                    weights=weights,
                    min_confidence_trade_override=threshold_override,
                    rule_params=rubric_params,
                )
                for analysis in analyses:
                    analysis.run_id = run.id
                    db.add(analysis)
                evidence_map[candidate["pair_id"]] = evidence
            except Exception as exc:
                logger.exception("candidate analysis failed for %s", candidate["symbol"])
                errors.append(f"{candidate['symbol']}: {exc}")
        db.flush()
        return {"evidence_map": evidence_map, "errors": errors}

    def node_decide(state: GraphState) -> dict:
        account = _planning_account(db)
        decisions: list[dict] = []
        errors: list[str] = list(state.get("errors", []))
        for candidate in state.get("candidates", []):
            pair_id = candidate["pair_id"]
            evidence = state.get("evidence_map", {}).get(pair_id)
            if evidence is None:
                continue
            pair = db.get(TradingPair, pair_id)
            try:
                decision = decide(db, pair, evidence, timeframe, account=account)
                record = {
                    "pair": decision.pair_symbol,
                    "action": decision.action,
                    "confidence": decision.confidence,
                    "weighted_total": decision.weighted_total,
                    "scores": decision.scores.model_dump(),
                    "validation_passed": decision.validation.passed,
                    "validation_failures": decision.validation.failures,
                    "risk_rejected": decision.risk.rejected_reasons if decision.risk else [],
                    "notes": decision.notes,
                    "recommendation": decision.recommendation.model_dump(mode="json") if decision.recommendation else None,
                }
                decisions.append(record)
            except Exception as exc:
                logger.exception("decision failed for %s", candidate["symbol"])
                errors.append(f"{candidate['symbol']} decision: {exc}")
        return {"decisions": decisions, "errors": errors}

    def node_persist(state: GraphState) -> dict:
        for record in state.get("decisions", []):
            recommendation_payload = record.get("recommendation")
            if not recommendation_payload:
                continue
            rec = TradeRecommendationOut(**recommendation_payload)
            status = (
                RecommendationStatus.rejected
                if rec.action == "AVOID" or record.get("validation_passed") is False
                else RecommendationStatus.active
            )
            row = _persist_recommendation(db, run.id, rec, status=status)
            record["recommendation_id"] = str(row.id)
            if status == RecommendationStatus.rejected:
                record["stored_as"] = "rejected"
        summary = {
            "candidates": state.get("candidates", []),
            "decisions": [
                {k: v for k, v in record.items() if k != "recommendation"}
                for record in state.get("decisions", [])
            ],
            "errors": state.get("errors", []),
        }
        run.status = RunStatus.completed
        run.finished_at = datetime.now(UTC)
        run.summary = summary
        db.commit()
        return {"decisions": state.get("decisions", [])}

    builder = StateGraph(GraphState)
    builder.add_node("select_candidates", node_select_candidates)
    builder.add_node("analyze", node_analyze)
    builder.add_node("decide", node_decide)
    builder.add_node("persist", node_persist)
    builder.add_edge(START, "select_candidates")
    builder.add_edge("select_candidates", "analyze")
    builder.add_edge("analyze", "decide")
    builder.add_edge("decide", "persist")
    builder.add_edge("persist", END)
    graph = builder.compile()

    try:
        final_state = graph.invoke({"candidates": [], "evidence_map": {}, "decisions": [], "errors": []})
        decisions = final_state.get("decisions", [])
        logger.info(
            "analysis run complete: %s",
            {d["pair"]: d["action"] for d in decisions},
        )
        return {
            "run_id": run_id,
            "candidates": final_state.get("candidates", []),
            "decisions": [
                {k: v for k, v in record.items() if k != "recommendation"} for record in decisions
            ],
            "errors": final_state.get("errors", []),
        }
    except Exception as exc:
        run.status = RunStatus.failed
        run.finished_at = datetime.now(UTC)
        run.error = str(exc)
        db.commit()
        logger.exception("analysis run failed")
        raise


def _persist_recommendation(
    db: Session,
    run_id,
    recommendation: TradeRecommendationOut,
    status: RecommendationStatus | None = None,
) -> TradeRecommendation:
    from sqlalchemy import update

    db.execute(
        update(TradeRecommendation)
        .where(
            TradeRecommendation.trading_pair_id == recommendation.trading_pair_id,
            TradeRecommendation.timeframe == recommendation.timeframe,
            TradeRecommendation.status == RecommendationStatus.active,
        )
        .values(status=RecommendationStatus.expired)
    )
    rec = recommendation.model_copy(update={"run_id": run_id})
    row = TradeRecommendation(
        run_id=run_id,
        cryptocurrency_id=rec.cryptocurrency_id,
        trading_pair_id=rec.trading_pair_id,
        crypto_name=rec.cryptocurrency_name,
        pair_symbol=rec.pair_symbol,
        action=RecommendationAction(rec.action),
        status=status or RecommendationStatus.active,
        current_price=rec.current_price,
        entry_price=rec.entry_price,
        entry_range_low=rec.entry_range_low,
        entry_range_high=rec.entry_range_high,
        stop_loss=rec.stop_loss,
        target_1=rec.target_1,
        target_2=rec.target_2,
        risk_reward_ratio=rec.risk_reward_ratio,
        position_size_quote=rec.position_size_quote,
        position_size_base=rec.position_size_base,
        estimated_fee=rec.estimated_fee,
        estimated_slippage_bps=rec.estimated_slippage_bps,
        confidence=Decimal(str(rec.confidence)),
        timeframe=rec.timeframe,
        expected_holding_period=rec.expected_holding_period,
        technical_explanation=rec.technical_explanation,
        fundamental_explanation=rec.fundamental_explanation,
        chart_explanation=rec.chart_explanation,
        sentiment_explanation=rec.sentiment_explanation,
        risk_assessment=rec.risk_assessment,
        invalidation_conditions=rec.invalidation_conditions,
        data_sources=rec.data_sources,
        scores=rec.scores,
        expires_at=rec.expires_at,
    )
    db.add(row)
    db.flush()
    return row
