from __future__ import annotations

import logging

from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.services import agent_runtime
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _run(fn_name: str, fn, *args, **kwargs):
    db = SessionLocal()
    try:
        result = fn(db, *args, **kwargs)
        logger.info("task %s result: %s", fn_name, result)
        return result
    finally:
        db.close()


@celery_app.task(name="market.sync_universe")
def sync_universe_task() -> dict:
    from app.services.market_data import sync_universe

    return _run("market.sync_universe", sync_universe)


@celery_app.task(name="market.update_candles")
def update_candles_task() -> dict:
    from app.services.market_data import update_candles

    return _run("market.update_candles", update_candles)


@celery_app.task(name="market.backfill_candles")
def backfill_candles_task(timeframe: str, days: int, pair_limit: int | None = None) -> dict:
    from app.services.market_data import backfill_candles

    return _run("market.backfill_candles", backfill_candles, timeframe=timeframe, days=days, pair_limit=pair_limit)


@celery_app.task(name="market.snapshot")
def snapshot_markets_task() -> dict:
    from app.services.market_data import snapshot_markets

    return _run("market.snapshot", snapshot_markets)


@celery_app.task(name="market.compute_indicators")
def compute_indicators_task() -> dict:
    from app.services.analysis import cleanup_old_indicators, compute_all_indicators

    def run(db):
        result = compute_all_indicators(db)
        result["cleaned_rows"] = cleanup_old_indicators(db)
        return result

    return _run("market.compute_indicators", run)


@celery_app.task(name="market.scan")
def scan_market_task() -> dict:
    from app.services.scanner import scan_market

    def run(db):
        candidates = scan_market(db)
        db.commit()
        return {"candidates": len(candidates), "top": [c.symbol for c in candidates[:10]]}

    return _run("market.scan", run)


@celery_app.task(name="agents.run_pipeline")
def run_pipeline_task() -> dict:
    from app.agents.orchestrator import run_full_analysis
    from app.services import agent_runtime, market_data
    from app.services.demo_engine import execute_actionable_recommendations, record_auto_execution

    def run(db):
        steps: dict = {}
        try:
            steps["snapshots"] = market_data.snapshot_markets(db)
        except Exception:
            logger.exception("pipeline snapshots failed")
            db.rollback()
        try:
            steps["candles"] = market_data.update_candles(db)
        except Exception as exc:
            logger.warning("pipeline candle update failed (%s); using stored candles", exc)
            db.rollback()
        analysis = run_full_analysis(db)
        steps["analysis"] = {
            "run_id": analysis.get("run_id"),
            "candidates": len(analysis.get("candidates", [])),
            "decisions": len(analysis.get("decisions", [])),
        }
        steps["signal_exits"] = agent_runtime.apply_signal_exits(db, analysis.get("decisions", []))
        try:
            from app.services.outcomes import label_recommendation_outcomes

            steps["outcomes"] = label_recommendation_outcomes(db)
        except Exception:
            logger.exception("outcome labeling failed")
            db.rollback()
        try:
            from app.services.agent_memory import decay_and_cleanup

            steps["memory_hygiene"] = decay_and_cleanup(db)
        except Exception:
            logger.exception("memory hygiene failed")
            db.rollback()
        executed = execute_actionable_recommendations(db)
        record_auto_execution(analysis["run_id"], executed)
        return {"status": "completed", "steps": steps, "auto_executed": executed}

    return _run("agents.run_pipeline", run)


@celery_app.task(name="agents.run_analysis")
def run_analysis_task() -> dict:
    from app.agents.orchestrator import run_full_analysis
    from app.services import agent_runtime
    from app.services.demo_engine import execute_actionable_recommendations, record_auto_execution

    result = _run("agents.run_analysis", run_full_analysis)
    if isinstance(result, dict) and "run_id" in result:
        result["signal_exits"] = _run("agents.signal_exits", agent_runtime.apply_signal_exits, result.get("decisions", []))
        result["auto_executed"] = _run("agents.auto_execute", execute_actionable_recommendations)
        record_auto_execution(result["run_id"], result["auto_executed"])
    return result


@celery_app.task(name="agents.nightly_evolution")
def nightly_evolution_task() -> dict:
    """Nightly self-evolution cycle: outcome labeling, memory hygiene, and the
    guarded optimizer (params + rubric adoption with shadow gate + streak)."""
    from app.db.models import Account

    def run(db):
        from sqlalchemy import select

        results = []
        accounts = (
            db.execute(select(Account).where(Account.account_type == "demo", Account.auto_trade.is_(True)))
            .scalars()
            .all()
        )
        for account in accounts:
            results.append({"user_id": str(account.user_id), **agent_runtime.run_optimization(db, account.user_id)})
        try:
            from app.services.outcomes import label_recommendation_outcomes

            outcomes = label_recommendation_outcomes(db)
        except Exception:
            logger.exception("nightly outcome labeling failed")
            outcomes = {}
        try:
            from app.services.agent_memory import decay_and_cleanup

            memory = decay_and_cleanup(db)
        except Exception:
            logger.exception("nightly memory hygiene failed")
            memory = {}
        return {"optimized": results, "outcomes": outcomes, "memory": memory}

    return _run("agents.nightly_evolution", run)


@celery_app.task(name="agents.shadow_review")
def shadow_review_task() -> dict:
    """Daily post-adoption health review; auto-rolls back a degrading adoption."""
    from app.db.models import Account

    def run(db):
        from sqlalchemy import select

        results = []
        accounts = (
            db.execute(select(Account).where(Account.account_type == "demo", Account.auto_trade.is_(True)))
            .scalars()
            .all()
        )
        for account in accounts:
            results.append({"user_id": str(account.user_id), **agent_runtime.review_adoption_health(db, account.user_id)})
        return {"reviewed": results}

    return _run("agents.shadow_review", run)


@celery_app.task(name="agents.optimize")
def optimize_task() -> dict:
    from app.services.agent_runtime import run_optimization

    def run(db):
        from app.db.models import Account

        results = []
        accounts = db.execute(select(Account).where(Account.account_type == "demo", Account.auto_trade.is_(True))).scalars().all()
        for account in accounts:
            results.append({"user_id": str(account.user_id), **run_optimization(db, account.user_id)})
        return {"optimized": results}

    return _run("agents.optimize", run)


@celery_app.task(name="agents.trailing_stops")
def trailing_stops_task() -> dict:
    from app.services.agent_runtime import apply_trailing_stops

    return _run("agents.trailing_stops", apply_trailing_stops)


@celery_app.task(name="agents.refresh_fundamentals")
def refresh_fundamentals_task() -> dict:
    from sqlalchemy import select

    from app.db.models import Cryptocurrency
    from app.services.analysis import fundamental_evidence

    def run(db):
        coins = db.execute(
            select(Cryptocurrency)
            .where(Cryptocurrency.is_eligible.is_(True))
            .order_by(Cryptocurrency.market_cap_rank.asc().nullslast())
            .limit(settings.candle_sync_pairs_limit)
        ).scalars().all()
        updated = 0
        for coin in coins:
            try:
                fundamental_evidence(db, coin)
                updated += 1
            except Exception:
                logger.exception("fundamentals refresh failed for %s", coin.symbol)
        return {"coins": updated}

    return _run("agents.refresh_fundamentals", run)


@celery_app.task(name="trading.monitor_demo")
def monitor_demo_task() -> dict:
    from app.services import agent_runtime
    from app.services.demo_engine import monitor_positions

    def run(db):
        result = monitor_positions(db)
        result["trailing_stops_updated"] = agent_runtime.apply_trailing_stops(db)
        return result

    return _run("trading.monitor_demo", run)


@celery_app.task(name="trading.sync_live_orders")
def sync_live_orders_task() -> dict:
    from app.services.live_engine import sync_open_live_orders

    return _run("trading.sync_live_orders", sync_open_live_orders)


@celery_app.task(name="trading.portfolio_snapshots")
def portfolio_snapshots_task() -> dict:
    from app.services.performance import record_portfolio_snapshots

    return _run("trading.portfolio_snapshots", record_portfolio_snapshots)


@celery_app.task(name="research.backtest_rubrics")
def backtest_rubrics_task(
    timeframe: str = "1h",
    step: int = 1,
    limit_pairs: int | None = None,
) -> dict:
    from app.services.backtest import run_backtest

    return _run(
        "research.backtest_rubrics",
        run_backtest,
        timeframe=timeframe,
        step=step,
        limit_pairs=limit_pairs,
    )


@celery_app.task(name="research.optimize_rubrics")
def optimize_rubrics_task(
    timeframe: str = "1h",
    folds: int = 3,
    draws: int = 60,
    step: int = 1,
    limit_pairs: int | None = None,
) -> dict:
    from app.services.backtest import optimize_rubrics

    return _run(
        "research.optimize_rubrics",
        optimize_rubrics,
        timeframe=timeframe,
        folds=folds,
        draws=draws,
        step=step,
        limit_pairs=limit_pairs,
    )


@celery_app.task(name="research.label_outcomes")
def label_outcomes_task() -> dict:
    from app.services.outcomes import label_recommendation_outcomes

    result = _run("research.label_outcomes", label_recommendation_outcomes)

    def hygiene(db):
        from app.services.agent_memory import decay_and_cleanup

        return decay_and_cleanup(db)

    result["memory_hygiene"] = _run("research.memory_hygiene", hygiene)
    return result
