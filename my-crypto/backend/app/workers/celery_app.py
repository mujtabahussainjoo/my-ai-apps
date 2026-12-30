import logging

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

logger = logging.getLogger(__name__)

celery_app = Celery(
    "crypto_intel",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    timezone="UTC",
    task_acks_late=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=600,
    beat_schedule={
        "sync-universe": {
            "task": "market.sync_universe",
            "schedule": 6 * 3600,
        },
        "update-candles": {
            "task": "market.update_candles",
            "schedule": max(settings.scanner_interval_minutes, 10) * 60,
        },
        "compute-indicators": {
            "task": "market.compute_indicators",
            "schedule": max(settings.scanner_interval_minutes, 10) * 60,
        },
        "snapshot-markets": {
            "task": "market.snapshot",
            "schedule": max(settings.market_cache_ttl_seconds, 30),
        },
        "scan-market": {
            "task": "market.scan",
            "schedule": max(settings.scanner_interval_minutes, 10) * 60,
        },
        "refresh-fundamentals": {
            "task": "agents.refresh_fundamentals",
            "schedule": 12 * 3600,
        },
        "run-agent-analysis": {
            "task": "agents.run_analysis",
            "schedule": max(settings.agent_analysis_interval_minutes, 15) * 60,
        },
        "monitor-demo-positions": {
            "task": "trading.monitor_demo",
            "schedule": 60,
        },
        "sync-live-orders": {
            "task": "trading.sync_live_orders",
            "schedule": 60,
        },
        "trailing-stops": {
            "task": "agents.trailing_stops",
            "schedule": 60,
        },
        "strategy-optimization": {
            "task": "agents.optimize",
            "schedule": 6 * 3600,
        },
        "nightly-evolution": {
            "task": "agents.nightly_evolution",
            "schedule": 24 * 3600,
        },
        "nightly-evolution-0200": {
            "task": "agents.nightly_evolution",
            "schedule": crontab(hour=2, minute=0),
        },
        "adoption-health-review": {
            "task": "agents.shadow_review",
            "schedule": crontab(hour=3, minute=0),
        },
        "portfolio-snapshots": {
            "task": "trading.portfolio_snapshots",
            "schedule": 300,
        },
    },
)
