"""Agent memory: lessons the system learns from its own closed trades and
labeled recommendation outcomes, persisted in agent_memory and injected into
every analysis cycle so the agent stops repeating its mistakes.

Numbers written into memory come ONLY from stored outcomes/stats — the same
no-invented-data discipline as the LLM evidence directive.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AgentMemory, DemoTrade, TradeRecommendation

logger = logging.getLogger(__name__)

MAX_ROWS_PER_SYMBOL = 20
MIN_STRENGTH = Decimal("0.1")
DECAY_FACTOR = Decimal("0.95")
LESSON_TTL_DAYS = 30
SYMBOL_NOTE_TTL_DAYS = 14
MAX_INJECT_ROWS = 8


class MemoryLesson(BaseModel):
    lesson: str
    pattern: str
    applies_to_symbol: bool


def upsert_memory(
    db: Session,
    kind: str,
    text: str,
    symbol: str | None,
    source_run_id=None,
    ttl_days: int | None = None,
    strength_step: Decimal = Decimal("1"),
) -> AgentMemory | None:
    """Insert a memory row, or reinforce an existing near-duplicate."""
    if not text or not text.strip():
        return None
    text = text.strip()[:600]
    fingerprint = text[:80].lower()
    existing = (
        db.execute(
            select(AgentMemory).where(
                AgentMemory.kind == kind,
                AgentMemory.symbol == symbol,
            )
        )
        .scalars()
        .all()
    )
    for row in existing:
        if (row.text or "").strip().lower()[:80] == fingerprint:
            row.strength = min(Decimal("5"), Decimal(str(row.strength)) + Decimal("0.25"))
            db.flush()
            return row
    expires_at = (
        datetime.now(UTC) + timedelta(days=ttl_days) if ttl_days else None
    )
    row = AgentMemory(
        kind=kind,
        symbol=symbol,
        text=text,
        strength=strength_step,
        source_run_id=source_run_id,
        expires_at=expires_at,
    )
    db.add(row)
    db.flush()
    return row


def record_trade_lesson(db: Session, trade: DemoTrade, planned_rec: TradeRecommendation | None, rule_lesson: str) -> None:
    """Persist a lesson for a closed agent trade (LLM if available, rule text otherwise)."""
    from app.agents.llm import get_llm
    from app.services.agent_runtime import _trend_at_entry

    holding = (
        max(0, int((trade.closed_at - trade.opened_at).total_seconds() // 60))
        if trade.closed_at and trade.opened_at
        else 0
    )
    evidence = {
        "trade": {
            "symbol": trade.symbol,
            "exit_reason": str(getattr(trade.exit_reason, "value", trade.exit_reason)),
            "net_pnl": str(trade.net_pnl),
            "holding_minutes": holding,
            "trend_at_entry": _trend_at_entry(db, trade),
        },
        "plan_at_entry": (
            {
                "stop_loss": str(planned_rec.stop_loss) if planned_rec.stop_loss else None,
                "target_1": str(planned_rec.target_1) if planned_rec.target_1 else None,
                "risk_reward_ratio": str(planned_rec.risk_reward_ratio) if planned_rec.risk_reward_ratio else None,
            }
            if planned_rec
            else None
        ),
        "recent_symbol_lessons": recent_lessons(db, trade.symbol, limit=3),
    }
    lesson_text = rule_lesson
    pattern = f"trade:{evidence['trade']['exit_reason']}"
    llm = get_llm()
    parsed = llm.interpret("Memory Writer", evidence, MemoryLesson)
    if parsed is not None and parsed.lesson:
        lesson_text = f"{parsed.lesson} Pattern: {parsed.pattern}."
        pattern = parsed.pattern

    upsert_memory(
        db,
        kind="lesson",
        text=lesson_text,
        symbol=trade.symbol,
        ttl_days=LESSON_TTL_DAYS,
    )
    if Decimal(str(trade.net_pnl)) < 0:
        _maybe_symbol_note(db, trade.symbol)


def record_outcome_pattern(db: Session, rec: TradeRecommendation, outcome: str) -> None:
    """Persist a pattern note when a labeled recommendation stops out or expires."""
    if outcome == "target_hit":
        return
    scores = rec.scores or {}
    interpretations = scores.get("interpretations") or {}
    verdicts = {k: v.get("verdict") for k, v in interpretations.items() if isinstance(v, dict)}
    pattern_text = (
        f"{rec.pair_symbol}: {outcome} — recommendation ({rec.action.value}) with agent verdicts "
        f"{verdicts} failed forward; confidence was {rec.confidence}."
    )
    upsert_memory(
        db,
        kind="pattern",
        text=pattern_text,
        symbol=rec.pair_symbol,
        ttl_days=LESSON_TTL_DAYS,
        strength_step=Decimal("0.5"),
    )


def _maybe_symbol_note(db: Session, symbol: str) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=14)
    rows = (
        db.execute(
            select(DemoTrade.net_pnl).where(
                DemoTrade.symbol == symbol,
                DemoTrade.taken_by == "agent",
            )
        )
        .scalars()
        .all()
    )
    losses = sum(
        1
        for p in rows
        if Decimal(str(p)) < 0
    )
    if losses >= 3:
        upsert_memory(
            db,
            kind="symbol_note",
            text=f"{symbol}: {losses} losing lessons in the last 14 days — treat fresh breakout signals on this symbol as suspect and demand stronger confirmation.",
            symbol=symbol,
            ttl_days=SYMBOL_NOTE_TTL_DAYS,
        )


def recent_lessons(db: Session, symbol: str | None = None, limit: int = 5) -> list[str]:
    q = select(AgentMemory).where(AgentMemory.kind == "lesson")
    if symbol:
        q = q.where(AgentMemory.symbol == symbol)
    rows = db.execute(q.order_by(AgentMemory.created_at.desc()).limit(limit)).scalars().all()
    return [r.text for r in rows]


def inject_into_evidence(db: Session, symbol: str | None, planning_user_id=None) -> dict:
    """Top-K relevant memories + rolling self-stats for the analysis prompt."""
    memories = (
        db.execute(
            select(AgentMemory)
            .where(
                AgentMemory.kind.in_(["lesson", "pattern", "symbol_note"]),
            )
            .order_by(AgentMemory.created_at.desc())
            .limit(200)
        )
        .scalars()
        .all()
    )
    symbol_rows = [m for m in memories if m.symbol and symbol and m.symbol.upper() == symbol.upper()]
    market_rows = [m for m in memories if not m.symbol or not symbol]

    def _strength(row: AgentMemory) -> float:
        return float(row.strength)

    picked = sorted(symbol_rows, key=_strength, reverse=True)[: MAX_INJECT_ROWS // 2]
    picked += sorted(market_rows, key=_strength, reverse=True)[: MAX_INJECT_ROWS - len(picked)]

    self_stats: dict = {}
    if planning_user_id is not None:
        try:
            from app.db.models import Account, DemoTrade
            from app.services.performance import past_agent_performance

            account = (
                db.execute(
                    select(Account).where(
                        Account.user_id == planning_user_id,
                        Account.account_type == "demo",
                    )
                )
                .scalars()
                .first()
            )
            if account is not None:
                perf = past_agent_performance(db, account, days=30)
                worst_pattern = None
                pattern_rows = (
                    db.execute(
                        select(AgentMemory.text).where(
                            AgentMemory.kind == "pattern",
                            AgentMemory.symbol == symbol,
                        )
                    )
                    .scalars()
                    .all()
                )
                if pattern_rows:
                    worst_pattern = pattern_rows[0]
                self_stats = {
                    "agent_win_rate_30d": perf["win_rate"],
                    "closed_agent_trades_30d": perf["count"],
                    "worst_pattern": worst_pattern,
                    "note": "calibration already applies this to confidence",
                }
        except Exception:
            logger.exception("self stats lookup failed")

    return {
        "recent_lessons": [
            {"text": m.text, "strength": float(m.strength), "symbol": m.symbol} for m in picked
        ],
        "self_stats": self_stats,
        "instruction": (
            "These are lessons from this system's own past trades and outcomes. "
            "Weigh them when forming your verdict, especially when the current "
            "evidence resembles a pattern that previously failed."
        ),
    }


def decay_and_cleanup(db: Session) -> dict:
    """Age all memory rows, drop expired/weak rows, cap rows per symbol."""
    rows = db.execute(select(AgentMemory)).scalars().all()
    decayed = 0
    deleted = 0
    now = datetime.now(UTC)
    for row in rows:
        if row.expires_at is not None:
            expires = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
            if expires < now:
                db.delete(row)
                deleted += 1
                continue
        new_strength = Decimal(str(row.strength)) * DECAY_FACTOR
        if new_strength < MIN_STRENGTH:
            db.delete(row)
            deleted += 1
            continue
        if new_strength != Decimal(str(row.strength)):
            row.strength = new_strength.quantize(Decimal("0.0001"))
            decayed += 1
    db.flush()

    # Cap rows per (symbol, kind).
    by_bucket: dict[tuple, list[AgentMemory]] = {}
    for row in db.execute(select(AgentMemory)).scalars().all():
        by_bucket.setdefault((row.symbol, row.kind), []).append(row)
    for bucket_rows in by_bucket.values():
        if len(bucket_rows) > MAX_ROWS_PER_SYMBOL:
            keep = sorted(bucket_rows, key=lambda r: (float(r.strength), r.created_at), reverse=True)[
                :MAX_ROWS_PER_SYMBOL
            ]
            for row in bucket_rows:
                if row not in keep:
                    db.delete(row)
                    deleted += 1
    db.commit()
    return {"decayed": decayed, "deleted": deleted}
