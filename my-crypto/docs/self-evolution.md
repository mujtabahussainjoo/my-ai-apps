# Self-Evolution Implementation Plan

> Roadmap to make the trading agent **learn from its own mistakes and evolve regularly**,
> while keeping every change audited, guarded and reversible.
> Track progress with the checkboxes. Implement one phase at a time; do not skip ahead.

## Current state (audited 2026-12-29)

| Component | Location | Status |
|---|---|---|
| Outcome labeling | `app/services/outcomes.py` (beat: every cycle) | ✅ working |
| Post-trade lessons | `app/services/agent_runtime.py` `review_trade()` | ✅ generated, ❌ never fed back |
| Confidence calibration | `app/agents/scoring.py` `calibration_bonus()` | ❌ dead code — live path omits `past_performance` |
| Param optimizer (3 params) | `app/services/agent_runtime.py` `run_optimization()` (beat: 6h) | ✅ auto-applies with OOS guard |
| Rubric weight optimizer | `app/services/backtest.py` `optimize_rubrics()` | ⚠️ emits "adopt/keep", nothing consumes it |
| LLM memory | — | ❌ none (LLM enabled 2026-12-29, stateless) |

---

## Phase 1 — Wire existing machinery (effort: 1–2 days, risk: low)

Goal: the agent's confidence adapts to real results and optimized weights are actually used.

- [x] **1.1 Activate confidence calibration**
  - File: `backend/app/agents/orchestrator.py` (function `decide`, line ~250)
  - Change: call `scoring.confidence_score(weighted, quality, past_performance=past)` where `past`
    comes from recent labeled outcomes (win rate + count) via `app/services/performance.py`.
  - Behavior after ≥10 closed recs: winning system → confidence bonus (max +10);
    losing system → confidence penalty (max −10) → fewer, stronger trades.
  - Test: `backend/tests/test_scoring.py` — add case passing `past_performance`.

- [x] **1.2 Persist per-user rubric weights (make "adopt" real)**
  - New model: `StrategyWeights` in `app/db/models.py`
    (`user_id, weights JSON, min_confidence_trade, version, adopted_at, source_run_id`).
  - Migration: `alembic revision` + upgrade.
  - `app/agents/scoring.py::weighted_total()` → accept `weights` argument (default `DEFAULT_WEIGHTS`).
  - `orchestrator.decide()` → load DB weights for the planning account, fall back to defaults.

- [x] **1.3 Adopt optimizer recommendation automatically**
  - File: `app/services/agent_runtime.py` `run_optimization()`
  - Add step: run `backtest.optimize_rubrics()`; if `recommendation == "adopt"`
    AND held-out expectancy beats baseline → write new `StrategyWeights` row (version+1),
    else log `StrategyOptimization(applied=False, reason=...)`.
  - Guard: require ≥2 consecutive adopt verdicts before switching (store last verdict in `AgentState`).

- [x] **1.4 Change budget (anti-drift guardrail)**
  - File: `app/core/config.py` + `agent_runtime.run_optimization()`
  - New settings: `max_param_changes_per_week` (default 3), `optimization_cooldown_minutes` (default 240).
  - After a kill-switch pause: block optimization until manually resumed.
  - Every applied change → existing `StrategyOptimization` row (audit) + `AuditLog`
    (`evolution.param_applied` / `evolution.adoption_applied` / `evolution.rollback`).

- [x] **1.5 Tests**
  - `test_agent_runtime.py`: adopt path, reject path, cooldown, budget cap.
  - `test_orchestrator.py`: decision uses DB weights; confidence uses past performance.

---

## Phase 2 — Give the LLM memory (effort: 2–3 days, risk: low)

Goal: past mistakes enter the LLM's context so it stops repeating them.

- [x] **2.1 Create `agent_memory` table**
  - Model: `kind` (`lesson` | `pattern` | `symbol_note`), `symbol` (nullable = market-wide),
    `text` (Text), `strength` (Float, decays), `source_run_id`, `created_at`, `expires_at`.
  - Migration + indexes on `(kind, symbol)` and `expires_at` (migration `b1c2d3e4f5a7`).

- [x] **2.2 Populate memory from existing feedback sources**
  - `review_trade()`: after rule-based lesson, call the LLM once per closed trade with
    (evidence-at-entry, outcome, planned SL/TP vs actual) → structured lesson JSON
    → upsert into `agent_memory` (reinforce `strength` when pattern repeats).
  - `label_recommendation_outcomes()`: on stop_hit/expired recs, store a `pattern` note
    (rule combination that preceded the failure).
  - Symbol notes: when a symbol accumulates ≥3 stop-outs in the same trend regime,
    write a `symbol_note` (e.g. "VVV/USDT: 3 stop-outs in downtrend — treat breakouts as suspect").
  - Numbers in lessons must come from stored stats only (respect `UNTRUSTED_DATA_DIRECTIVE`).

- [x] **2.3 Inject memory into every analysis cycle**
  - File: `orchestrator.analyze_candidate()` (injected after `gather_evidence`)
  - Add `evidence["memory"]`: top-K relevant entries (symbol match first, then market-wide),
    ordered by `strength × recency`; include a rolling self-stats block:
    `{"agent_win_rate_30d": ..., "closed_agent_trades_30d": ..., "worst_pattern": ..., "recent_lessons": [...]}`.
  - Keep injection small (≤ ~600 tokens) — do not flood the evidence payload.

- [x] **2.4 Memory decay & hygiene**
  - Beat task or piggyback on `label_outcomes_task`: exponential `strength` decay,
    delete expired, cap rows per symbol (e.g. 20).

- [x] **2.5 Tests**
  - Lesson generation (mock LLM), injection into evidence, decay math,
    prompt stays within token budget.

---

## Phase 3 — Evolve the decision rules themselves (effort: 3–5 days, risk: medium)

Goal: rubric thresholds/scores improve from backtest evidence, not just weights.

- [x] **3.1 Extend `optimize_rubrics()` search space**
  - File: `backend/app/services/backtest.py`
  - Beyond weights + trade threshold: search rule thresholds
    (RSI band, ADX gate, volume-confirm multiplier) and score-band multipliers.
  - Source of truth for rule quality already exists: `_rules_report()` (win rate / avg R per rule).

- [x] **3.2 Persist a rubric profile**
  - New model `RubricProfile` (`user_id nullable = global, params JSON, version, adopted_at`).
  - `scoring.py` `_score_*` functions → read thresholds from active profile
    (load once per run, cache in Redis; fall back to hardcoded values).

- [x] **3.3 Shadow mode before adoption (mandatory)**
  - At adoption time: `shadow_compare()` replays what the candidate WOULD have decided
    on the last 30 labeled recommendations — refuses adoption if it would have upgraded
    any rec whose realized outcome was `stop_hit` (buying a known loser).
  - After adoption: `review_adoption_health()` (daily beat task `agents.shadow_review`,
    03:00 UTC) compares average agent-trade PnL after vs before the adoption —
    **2 consecutive degrading reviews auto-rollback the adoption** (`rollback_last_adoption`,
    audited as `— ROLLED BACK`).

- [x] **3.4 Nightly evolution beat schedule**
  - `celery_app.beat_schedule` additions:
    - `nightly-evolution-0200` → `agents.nightly_evolution` @ 02:00 UTC cron
    - `adoption-health-review` → `agents.shadow_review` @ 03:00 UTC cron
  - Keep `agents.optimize` (6h) and per-cycle outcome labeling as-is.

- [x] **3.5 Hard invariants (never tunable)**
  - Risk caps (`max_open_risk_pct`, `max_portfolio_exposure_pct`, `max_daily_trades`),
    kill switch thresholds, and live-trading preflight stay OUTSIDE the optimization surface.
  - Evolution applies to demo/rubric layer only; live execution untouched.

- [x] **3.6 Tests**
  - Profile loading/fallback, shadow comparison math, rollback trigger.

---

## Guardrails that apply to every phase

1. **Out-of-sample or it didn't happen** — no change without OOS/shadow improvement.
2. **Versioned + audited** — every adopted change = new version row + audit log; one-query rollback.
3. **Bounded drift** — max one parameter-family change per optimizer cycle; hard caps on step size.
4. **20-trade minimum** — never evolve on thin data (existing gate in `run_optimization`).
5. **Demo-only** — the LLM/memory layer may *suggest*; live orders still require the two-step human confirmation and deterministic preflight.

## Suggested implementation order

`1.1 → 1.4 → 2.1 → 2.2 → 2.3 → 1.2 → 1.3 → 3.1 → 3.3 → 3.2 → 3.4`

(Phase 1.2/1.3 are pulled after Phase 2 memory work so each deploy is independently testable;
reorder is fine, but never deploy 3.x without 3.3 shadow mode.)

## Verification checklist (after each phase)

- [x] `pytest backend/tests` green, new tests added for changed paths (103/103 passing)
- [x] One manual `run_pipeline` executed: no LLM errors, decisions produced
- [x] `StrategyOptimization` / audit rows written for any auto-applied change
- [x] Rollback path exercised once (restore previous version — `rollback_last_adoption`, tested)
- [ ] Worker logs show no new exceptions over 24h (0 exceptions so far; re-check 2026-12-30)

## Remaining deviations (accepted, low value)

- `3.1`: score-band *multipliers* (beyond the implemented threshold + bonus knobs) — the current
  search space already moves the effective thresholds; multipliers are a future refinement.
- `3.2`: rule params are loaded per analysis run from the DB (no Redis cache) — load cost is one
  indexed query per run, not worth the cache-invalidation complexity.
- `2.3`: injection is ordered symbol-first then by strength with a 200-row recency prefilter —
  a literal `strength × recency` product ranking would add little over this.

## Rollback procedure (operational)

Every adoption stores the full previous state on its `StrategyOptimization` record
(`proposed_params.previous` = weights, threshold, version, rule params, profile version).
To undo the latest adoption:

```python
from app.db.session import SessionLocal
from app.services.agent_runtime import rollback_last_adoption
db = SessionLocal()
print(rollback_last_adoption(db, user_id))  # restores weights + rule params + versions
db.close()
```

The rolled-back record stays in `strategy_optimizations` with reason `— ROLLED BACK`,
so the audit trail shows both the adoption and its reversal.

## API visibility (operational)

- `GET /api/v1/agents/evolution` — current self-evolution state for the signed-in user:
  agent state, adopted weights + version, active rubric params + profile version,
  memory counts + top recent lessons, optimizer readiness (agent-trade sample size),
  and the last 10 `StrategyOptimization` audit records.
- `POST /api/v1/agents/evolution/rollback` — undo the latest adoption via
  `rollback_last_adoption` (404 when nothing has been adopted).
- Tests: `backend/tests/test_evolution_api.py`.
