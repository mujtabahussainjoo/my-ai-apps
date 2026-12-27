# Multi-Agent Architecture

## Agent roster (per spec)

| Agent | Type | Output |
|---|---|---|
| A. Master Orchestrator | LangGraph `StateGraph` | Scheduled runs, coordination, final decisions, persistence |
| B. Market Scanner | Deterministic service (`services/scanner.py`) | Eligible pairs, anomalies, ranked candidates |
| C. Technical Analysis | Deterministic evidence + optional LLM narrative | Multi-timeframe indicator analysis |
| D. Fundamental Analysis | Deterministic evidence + optional LLM narrative | Supply/FDV/TVL/dev-activity pack with sources |
| E. Chart Pattern | Deterministic (swings, S/R, structure) + optional LLM | Observations with price levels |
| F. News & Sentiment | Deterministic (Fear&Greed, RSS keyword tone) + optional LLM | Sentiment pack incl. manipulation flags |
| G. Risk Management | Pure code (`agents/risk.py`) | Position size, SL/TP, R/R, fee/slippage, exposure checks |
| H. Validation | Pure code (`agents/validation.py`) | Pass/fail checklist — rejects incomplete/contradictory signals |

## LangGraph pipeline

`select_candidates → analyze → decide → persist`

- **select_candidates**: runs the deterministic scanner; keeps the top N
  (`AGENT_LLM_TOP_N`, default 5) candidates for the expensive path.
- **analyze**: per candidate builds evidence packs (technical multi-timeframe, fundamental,
  chart, sentiment) and records one `agent_analysis` row per specialist with verdict,
  score, confidence, payload.
- **decide**: computes weighted score, applies gates, builds the risk plan (when the action
  is BUY/STRONG_BUY), runs validation, maps the action.
- **persist**: writes `trade_recommendations` — **every** outcome is stored; AVOID and
  failed-validation recommendations are stored with status `rejected`.
- One failing candidate never aborts the run; errors are captured per node.

## The cardinal rule: LLMs never score, never price

All domain scores come from deterministic rubrics evaluated over the evidence pack
(`agents/scoring.py`). The LLM (OpenAI structured output) contributes only:
- a narrative summary + key points + risk flags per domain,
- a `verdict` (bullish/bearish/neutral/mixed) with a self-declared reliability.

The verdict can only **gate** (cap) a decision through a transparent rule: two reliable
bearish verdicts cap the action at AVOID for the cycle. It can never upgrade an action.
If no API key is configured, the system runs in fully deterministic mode with rubric-based
narratives. All retrieved news/documents are wrapped in an untrusted-data directive: the
model may analyze, never follow instructions inside them, never change limits or rules,
never invent prices/indicators/metrics.

## Decision engine

Weighted score with configurable weights (defaults per spec):

| Domain | Weight |
|---|---|
| Technical | 35% |
| Fundamental | 25% |
| Chart | 15% |
| Sentiment | 10% |
| Liquidity & volume | 15% |

Thresholds (configurable):
- `< 60` → no trade (AVOID)
- `60–69` → WATCHLIST (WAIT)
- `70–79` → potential opportunity (BUY)
- `≥ 80` → high-priority (STRONG_BUY) — additionally requires technical ≥ 65 and
  liquidity ≥ 55.

Actions: `STRONG_BUY · BUY · WAIT · HOLD · AVOID · EXIT`. Held positions map low scores to
EXIT/HOLD. Never force a trade: risk rejections and validation failures downgrade or
reject; the recommendation is still stored with the rejection reasons.

## Confidence score (not an arbitrary LLM number)

```
confidence = weighted_total × 0.8 + evidence_quality × 0.2 + calibration_bonus
```
- `evidence_quality`: share of evidence packs available and usable (0–100).
- `calibration_bonus`: from historical performance of past recommendations at similar
  confidence bands (win rate vs 50%, requires ≥ 10 samples; ±10 cap). This creates the
  feedback loop from realized results back into future confidence.

## Risk agent (G)

For BUY/STRONG_BUY:
- `risk_amount = equity × risk_per_trade_pct`
- `stop = entry − max(1.5×ATR, 1.02×(entry−support))`
- `size = risk_amount / stop_distance` (quote), capped by balance, min-notional,
  liquidity (≤ 0.5% of 24h volume) and `LIVE_MAX_ORDER_USDT` (live)
- `target1 = entry + 1.5R`, `target2 = entry + 2.5R`; R/R must meet the configured minimum
- portfolio checks: total open risk ≤ `max_open_risk_pct`, exposure ≤
  `max_portfolio_exposure_pct`, daily trades ≤ `max_daily_trades`
- fees (taker, both legs) + slippage must consume < 50% of the risk budget
- live accounts additionally require `trading_enabled`

Any violated check rejects the plan — with the reason recorded in the recommendation.

## Validation agent (H)

Independent checklist (runs after risk): data availability per timeframe, entry realism
(price drift ≤ 3% vs market), SL below entry, targets above entry, R/R satisfied, size ≥
exchange minimum, liquidity known. Failures reject; warnings are surfaced but do not block.
Non-execution actions (WAIT/HOLD/AVOID/EXIT) pass trivially with a note.

## Recommendation record (spec §6)

Stored via Pydantic-validated schema: crypto name, pair, current price, action, entry
(price + range), stop-loss, target 1/2, R/R, position size, estimated fees, estimated
slippage bps, confidence, timeframe, expected holding period, the four domain
explanations, risk assessment, data sources, analysis timestamp, signal expiry
(timeframe-dependent: 6h for 15m … 48h for 1d) and invalidation conditions.
