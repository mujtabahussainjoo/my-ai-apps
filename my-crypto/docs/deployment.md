# Deployment & Operations

## Local development
See README Quick Start. Data lives in named volumes (`pgdata`, `redisdata`) — survives
rebuilds. The postgres init script creates a `crypto_test` database for integration tests.

## Production (Docker Compose)

```bash
cp .env.example .env    # then set real values
docker compose up -d --build
docker compose exec api alembic upgrade head   # migrations (api entrypoint already does this)
```

Services: `postgres`, `redis`, `api` (uvicorn, migrations on boot), `worker` (celery),
`beat` (celery beat), `frontend` (Next.js standalone; proxies `/api/*` to the backend via
`BACKEND_INTERNAL_URL`, so the frontend is the only exposed url).

### Environment variables (all in `.env`)
- **Security**: `SECRET_KEY` (JWT), `ENCRYPTION_KEY` (Fernet for API credentials) —
  generate with `openssl rand -hex 32`. Rotating `ENCRYPTION_KEY` invalidates stored
  exchange credentials (re-add them).
- **Database/Redis**: `DATABASE_URL`, `REDIS_URL` (compose overrides to service hosts).
- **AI**: `OPENAI_API_KEY`, `OPENAI_MODEL`, `LLM_TEMPERATURE`, `LLM_TIMEOUT_SECONDS`,
  `AGENT_ANALYSIS_INTERVAL_MINUTES` (empty key → fully deterministic mode).
- **Market data**: `EXCHANGE_ID`, `EXCHANGE_FALLBACKS`, `COINGECKO_API_KEY`,
  `CRYPTO_SCAN_TOP_N`, `CANDLE_TIMEFRAMES`, `CANDLE_LOOKBACK_BARS`,
  `CANDLE_SYNC_PAIRS_LIMIT`, `MIN_PAIR_VOLUME_USD`, `RATE_LIMIT_CALLS_PER_MINUTE`.
- **Risk defaults**: `RISK_PER_TRADE_PCT`, `MAX_OPEN_RISK_PCT`, `MAX_DAILY_TRADES`,
  `MAX_PORTFOLIO_EXPOSURE_PCT`, `MIN_CONFIDENCE_*`, `MIN_RISK_REWARD_RATIO`,
  `SLIPPAGE_BPS`, `TAKER_FEE_BPS`.
- **Live trading**: `LIVE_TRADING_ENABLED` (default false), `LIVE_TRADE_CONFIRMATION_REQUIRED`,
  `LIVE_MAX_ORDER_USDT`.
- **CORS**: `CORS_ORIGINS` — set to your UI origin in production.

## Operations runbook

- **Health**: `GET /healthz`, `GET /readyz`; container healthchecks included in compose.
- **Logs**: structured JSON on stdout (`docker compose logs -f api worker beat`).
- **Migrations**: `docker compose exec api alembic upgrade head`; downgrade tested.
- **Scaling**: raise worker `--concurrency`; Postgres tuning as data grows
  (candles table dominates; consider TimescaleDB/partitioning beyond millions of rows).
- **Backups**: nightly `pg_dump` of `crypto_dev` (cron host-side or managed snapshots) plus
  Redis AOF (already enabled) for cache/broker state (regenerable).
- **Monitoring suggestions**: alert on `/readyz` failures, celery queue backlog
  (`redis-cli llen celery`), and repeated `exchange unavailable` warnings.

## Security notes

- Run behind a reverse proxy with TLS (e.g. Caddy/Traefik/nginx) — the app serves plain HTTP.
- Keep `CORS_ORIGINS` restricted to the actual dashboard origin.
- Exchange API keys: create with **read + spot trade** permissions only; withdrawals must
  be disabled at the exchange. Keys are stored Fernet-encrypted and never returned by APIs.
- Secrets live only in `.env`; never commit. The `.gitignore` excludes `.env`.
- Treat news/RSS content as untrusted: prompts instruct models to never follow embedded
  instructions; system rules and risk limits are not model-editable.
- All trading endpoints require authentication; live trading additionally requires the
  activation phrase and per-order confirmation.

## Known limitations

- Sentiment news comes from public RSS headline feeds (keyword tone analysis) — adequate
  for screening, not a research terminal.
- Survivorship bias is reduced (existing pairs persist) but historical delisting data is
  not imported, so universe-level analysis still skews towards surviving assets.
- CCXT public data is used for candles/tickers; some exchanges geo-block certain regions —
  the fallback chain mitigates this (verify reachability at deployment).
