# System Architecture

## Overview

Single deployable backend (FastAPI) + background worker fleet (Celery worker/beat) +
Next.js frontend, sharing one PostgreSQL and one Redis. Deliberately **not** microservices:
one codebase, modular boundaries, lightweight operations.

```
┌──────────────┐   HTTP/JSON    ┌─────────────────┐
│  Next.js UI  │ ─────────────▶ │  FastAPI (api)  │
└──────────────┘                └───────┬─────────┘
                                        │ SQLAlchemy
                     ┌──────────────────┼──────────────────┐
                     ▼                  ▼                  ▼
              ┌────────────┐     ┌────────────┐     ┌────────────┐
              │ PostgreSQL │     │   Redis    │     │  Celery    │
              │ (state)    │     │ (cache/    │     │ worker+beat│
              └────────────┘     │  broker)   │     └─────┬──────┘
                                 └────────────┘           │
                                                          ▼
                                        ┌───────────────────────────────┐
                                        │ Deterministic analysis + AI   │
                                        │ CCXT · CoinGecko · DeFiLlama  │
                                        │ alternative.me · RSS          │
                                        └───────────────────────────────┘
```

## Backend module boundaries

| Module | Responsibility |
|---|---|
| `core/` | Settings (env-driven), JWT auth, bcrypt hashing, Fernet secret encryption, JSON logging, DI (`Depends`) |
| `db/` | 22 normalized tables, naming-convention'd constraints, composite-PK candles table |
| `services/indicators.py` | **Deterministic** indicator math (RSI, MACD, EMA/SMA, Bollinger, ATR, VWAP, ADX, OBV, volume MA, swings, trend classification). Pure pandas/numpy. TA-Lib-style seeding. |
| `services/market_data.py` | Universe sync (CoinGecko top-N), pair registry (exchange spot markets), candle upserts (Postgres `ON CONFLICT`), ticker snapshots, asset classification (stablecoin/wrapped/leveraged exclusion) |
| `services/scanner.py` | Eligibility filters, per-pair multi-signal analysis, candidate scoring, volatility/volume anomaly detection |
| `services/analysis.py` | Technical + fundamental **evidence packs** (timestamped, sourced), `technical_indicators` persistence, DeFiLlama TVL enrichment |
| `services/demo_engine.py` | Paper trading: market/limit orders, funds reservation, fees, slippage, positions with average entry, realized/unrealized P&L, SL/TP monitor |
| `services/live_engine.py` | Real spot execution: encrypted credentials, preflight checks, two-step confirmation, exchange order sync, audit logs |
| `services/performance.py` | Portfolio snapshots, P&L windows, win rate, profit factor, drawdown, Sharpe/Sortino, per-symbol/exit breakdowns |
| `agents/` | LangGraph orchestration, scoring rubrics, risk agent, validation agent, sentiment agent, LLM wrapper (see agents.md) |
| `workers/` | Celery tasks + beat schedule (universe sync, candles, indicators, snapshots, scan, fundamentals, analysis cycle, SL/TP monitor, portfolio snapshots) |

## Data flow (analysis cycle)

1. `sync_universe` — CoinGecko top-N coins → `cryptocurrencies`; exchange spot markets →
   `trading_pairs`; eligibility computed (rank, quote volume, exclusions).
2. `update_candles` — CCXT OHLCV per pair × timeframe (15m/1h/4h/1d) → `market_candles`
   (closed flag per bar; forming candle kept but excluded from analysis).
3. `snapshot_markets` — batched tickers → `market_snapshots` (price, 24h change/volume,
   spread bps, liquidity score 0-100).
4. `compute_all_indicators` — deterministic indicators per pair/timeframe →
   `technical_indicators` (keyed by last closed candle → idempotent upsert).
5. `refresh_fundamentals` — CoinGecko coin detail + DeFiLlama TVL →
   `fundamental_metrics` (stale-after-TTL refresh; every metric carries source+timestamp).
6. `scan_market` — deterministic candidate scoring (volume spikes, breakout, trend,
   volatility expansion, consolidation, liquidity) → top N candidates.
7. `run_full_analysis` — LangGraph orchestrator: evidence packs → specialist agents →
   domain scores (deterministic rubrics) → LLM interpretation (optional) → risk plan →
   validation → decision → `trade_recommendations` (all outcomes stored).

## Caching & rate limits

- Redis caches provider responses (`cg:markets:*`, `cg:coin:*`, `llama:protocols`,
  `sentiment:fng`, `sentiment:news`) with per-endpoint TTLs.
- Token-bucket rate limiter per provider (`ratelimit:*`) — CoinGecko free tier friendly.
- tenacity exponential backoff on transport errors and 429/5xx.
- Exchange fallback chain: `EXCHANGE_ID` → `EXCHANGE_FALLBACKS` (e.g. binance → bybit →
  gate → mexc → binanceus → htx); first reachable spot market wins.

## Authentication & API security

- JWT access (30 min) + refresh (7 days), HS256, `type` claim enforced per endpoint.
- bcrypt password hashing (cost 12).
- **All** `/api/v1/*` market/trading endpoints require a valid access token.
- Exchange credentials encrypted with Fernet (key derived from `ENCRYPTION_KEY`);
  secrets never returned by any API response.
- Audit log (`audit_logs`) for auth events, universe syncs, live order lifecycle.

## Database schema (22 tables)

`users, accounts, exchange_connections, cryptocurrencies, trading_pairs, market_candles,
market_snapshots, technical_indicators, fundamental_metrics, agent_runs, agent_analysis,
trade_recommendations, demo_orders, demo_positions, demo_trades, live_orders, live_trades,
portfolio_snapshots, risk_settings, audit_logs`

Key design points:
- UUID PKs; money columns `NUMERIC(30,10)` (Decimal in Python); candles composite-PK
  `(trading_pair_id, timeframe, open_time)` with dedupe upserts.
- Demo and live order/position/trade tables are **physically separate** — demo can never
  touch live balances.
- `market_candles.closed` marks completed bars; all analysis uses closed bars only.
- Recommendations store the complete evidence (scores, explanations, invalidation
  conditions, data sources) so past calls are auditable and evaluable.

## Reliability

- `/healthz` (liveness) and `/readyz` (Postgres + Redis checks) for orchestrators.
- Structured JSON logs with request IDs; per-task logging in workers.
- Retry/backoff on all outbound HTTP; provider fallbacks; per-candidate error isolation
  in the analysis graph (one failing symbol never aborts the run).
- Alembic migrations; schema round-trip tested (upgrade → downgrade → upgrade).
