# CryptoIntel — Autonomous AI Crypto Trading Agent

An autonomous trading system: it continuously streams live market prices, runs its
technical-analysis pipeline around the clock, decides independently, executes demo
trades automatically, manages open positions (trailing stops, signal-based exits,
SL/TP) and improves its own strategy parameters from post-trade reviews — always
inside hard risk limits.

**Trading restrictions (hard-coded):** spot only · buy/sell owned assets only ·
no futures · no options · no perps · no margin · no leverage (1x) · no shorting · no borrowing.

## How the autonomous loop works

```
live prices (WS → Redis) → scanner → technical analysis → decisions
  → risk validation → auto execution (agent mode) → position monitoring
  → trailing stops + SL/TP + signal exits → post-trade reviews
  → guarded strategy optimization (out-of-sample checked) → repeat
```

- **Runs 24/7 in the backend** (Celery worker + beat + a dedicated price-streamer
  container) — independent of any browser. Pause/resume/stop from the dashboard.
- **Live prices**: Binance/bybit WebSocket streams into Redis (`crypto-streamer`);
  the frontend subscribes to the exchange WS directly and shows a LIVE/Reconnecting badge.
- **Manual vs Agent**: every trade is tagged; the Performance page compares the two.
- **Self-learning**: every agent trade gets a post-trade review (what worked, why it
  lost, lessons), and a guarded optimizer adjusts one parameter at a time only when
  an out-of-sample check improves — never bypassing risk limits.
- **Risk limits are code**: per-trade risk, exposure, daily trades, max positions,
  mandatory stop-loss, kill switch, suspension on bad data.

## Stack

| Layer     | Technology                                                              |
|-----------|-------------------------------------------------------------------------|
| Frontend  | Next.js 15, React 19, TypeScript, Tailwind CSS 4, TradingView Lightweight Charts, SWR |
| Backend   | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic              |
| Data      | PostgreSQL 16, Redis 7                                                  |
| Background| Celery (worker + beat) with Redis broker                                |
| AI        | LangGraph multi-agent orchestration, OpenAI structured outputs (optional) |
| Data providers | CCXT (exchange candles/tickers/order execution), CoinGecko, DeFiLlama, alternative.me (Fear & Greed), RSS news feeds |

## Repository layout

```
backend/
  app/
    core/          config (pydantic-settings), security (JWT/bcrypt/Fernet), logging, deps
    db/            SQLAlchemy models (22 tables), session
    api/v1/        auth, health, markets, demo, live, recommendations, agents, risk, meta
    services/      indicators (deterministic), market_data, scanner, analysis, demo_engine,
                   live_engine, performance, ccxt/coingecko/defillama clients
    agents/        LangGraph orchestrator, scoring rubrics, risk agent, validation agent,
                   sentiment (Fear&Greed + RSS), LLM wrapper
    workers/       celery app + scheduled tasks
  alembic/         migrations
  tests/           185+ unit & integration tests
frontend/
  src/app/         17 screens + login (dark fintech UI)
  src/components/  UI kit + lightweight-charts wrapper
docs/              architecture, agents, trading-engine, api, deployment
docker-compose.yml postgres + redis + api + worker + beat + frontend
```

## Quick start (local development)

Prerequisites: Docker, Python 3.12+, Node 20+.

**Single URL:** the frontend is the only entry point — it proxies all API calls
internally (`/api/*` → backend). The API itself is not exposed to the host.

```bash
# 1. Environment
cp .env.example .env
#   Generate secrets:
#   SECRET_KEY=$(openssl rand -hex 32)
#   ENCRYPTION_KEY=$(openssl rand -hex 32)
#   Optional: OPENAI_API_KEY=sk-...   (system works fully without it — deterministic mode)

# 2. Full stack
docker compose up -d --build
#   App: http://localhost:3000  (set FRONTEND_PORT in .env to change)

# 3. First data sync: log in, open "AI Agent Activity", click "Run AI analysis now".
#    The pipeline then repeats automatically on the configured schedule.
```

## Tests

Integration tests need the dev Postgres/Redis running (see step 2). The test suite uses a
separate `crypto_test` database (auto-created on first postgres start).

```bash
cd backend
DATABASE_URL='postgresql+psycopg://crypto:crypto_dev_password@localhost:5433/crypto_test' \
  .venv/bin/pytest tests/
```

Coverage highlights: indicator golden values (Wilder RSI/ATR cross-implementation checks),
scanner behavior on synthetic trends, demo order lifecycle (fills/fees/slippage/SL/TP),
qualification gate, live-trading safety gates (kill switch, activation,
two-step confirmation, preflight rejections), auth flows.

## Docker (full stack)

```bash
docker compose up -d --build
# app: http://localhost:3000  (single url — frontend proxies the API internally)
```

## Safety model (summary)

1. **Spot only** — order paths accept `market`/`limit` spot operations exclusively.
2. **LLMs never invent numbers** — all prices, indicators, scores and risk math come from
   deterministic Python; LLMs only interpret evidence and can gate (never boost) decisions.
3. **Risk limits are code** — per-trade risk, open-risk cap, exposure cap, daily trade cap,
   min R/R, liquidity floor; enforced before any order.
4. **Every recommendation stored** — including rejected/expired signals, with full evidence.
5. **Demo-to-live qualification gate** — `GET /api/v1/live/qualification` evaluates the demo
   record (min trades, min days, win rate, profit factor, positive net P&L, drawdown cap,
   out-of-sample result, no critical errors) as individual PASS/FAIL checks. Activation via
   `POST /api/v1/live/activate` is refused until every check passes, plus `LIVE_TRADING_ENABLED=true`,
   the typed confirmation phrase, and two-step order confirmation.
6. **Dual currency (USD/INR)** — live USD/INR rate fetched with fallbacks; a dashboard toggle
   switches the primary display currency; every closed demo trade stores the FX rate and INR
   P&L at transaction time (historical rates are never overwritten).
7. **Untrusted data isolation** — news/documents are fed to the LLM with strict instructions
   never to alter system rules or trade permissions.

## Documentation

- [docs/architecture.md](docs/architecture.md) — system & data architecture
- [docs/agents.md](docs/agents.md) — multi-agent design, scoring & decision engine
- [docs/trading-engine.md](docs/trading-engine.md) — demo & live engines
- [docs/api.md](docs/api.md) — API surface overview (interactive docs at `/docs`)
- [docs/deployment.md](docs/deployment.md) — deployment, operations, security notes

## Disclaimer

This software is for research and education. Crypto trading involves substantial risk.
The system never guarantees profits and deliberately *rejects* most opportunities.
