# API Overview

Interactive OpenAPI docs: **http://localhost:8000/docs** (Bearer auth via the Authorize
button). All `/api/v1/*` endpoints require a JWT access token except registration, login,
refresh and health.

## Health & meta
| Method | Path | Description |
|---|---|---|
| GET | `/healthz` | liveness |
| GET | `/readyz` | Postgres + Redis readiness |
| GET | `/api/v1/meta` | app configuration snapshot |

## Auth
| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/auth/register` | create account (returns tokens; creates demo 10k USDT + locked live account) |
| POST | `/api/v1/auth/login` | login |
| POST | `/api/v1/auth/refresh` | rotate tokens |
| GET | `/api/v1/auth/me` | current user |
| POST | `/api/v1/auth/logout` | client-side discard helper |

## Markets
| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/markets/pairs` | searchable/sortable pair list w/ latest snapshot + scan summary |
| GET | `/api/v1/markets/pairs/{id}` | pair detail incl. stored indicators per timeframe |
| GET | `/api/v1/markets/pairs/{id}/candles` | OHLCV (`timeframe`, `limit`) |
| GET | `/api/v1/markets/pairs/{id}/technical` | multi-timeframe technical evidence pack |
| GET | `/api/v1/markets/pairs/{id}/fundamentals` | fundamental evidence pack (sourced, timestamped) |
| GET | `/api/v1/markets/scan/latest` | latest scanner candidates ordered by scan score |
| POST | `/api/v1/markets/sync` | dispatch universe/candles/scan tasks (Celery; inline fallback) |

## AI
| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/recommendations` | stored recommendations (filters: status, action, symbol) |
| GET | `/api/v1/recommendations/{id}` | full evidence trail |
| GET | `/api/v1/agents/runs` | orchestrator run history |
| GET | `/api/v1/agents/runs/{id}` | per-agent verdicts/scores/payloads |

## Demo trading
| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/demo/account` | demo account |
| GET | `/api/v1/demo/portfolio` | valuation + open positions with marks |
| POST | `/api/v1/demo/orders` | place market/limit order (`quote_amount` or `quantity_base`, optional SL/TP) |
| DELETE | `/api/v1/demo/orders/{id}` | cancel pending limit order (releases reserved funds) |
| GET | `/api/v1/demo/orders` | order history |
| GET | `/api/v1/demo/positions` | open/closed positions |
| POST | `/api/v1/demo/positions/{id}/close` | market close |
| GET | `/api/v1/demo/trades` | closed trades |
| POST | `/api/v1/demo/execute-recommendation` | execute an active BUY/STRONG_BUY recommendation on demo |

## Live trading (locked by default)
| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/live/status` | switches + connections (never secrets) |
| POST | `/api/v1/live/activate` | requires exact phrase `ENABLE LIVE SPOT TRADING` + global flag |
| POST | `/api/v1/live/deactivate` | disarm |
| POST | `/api/v1/live/connections` | store encrypted API credentials |
| POST | `/api/v1/live/connections/{id}/verify` | connectivity check |
| DELETE | `/api/v1/live/connections/{id}` | remove |
| POST | `/api/v1/live/orders` | stage order → returns confirmation token (120s window) |
| POST | `/api/v1/live/orders/{id}/confirm` | two-step confirmation → preflight → exchange execution |
| GET | `/api/v1/live/orders` · `/api/v1/live/trades` | records incl. exchange order ids |

## Backtesting & performance
| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/performance/{demo\|live}` | P&L windows, win rate, profit factor, drawdown, Sharpe/Sortino, breakdowns |

## Risk settings
| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/risk/settings` | effective risk parameters |
| PUT | `/api/v1/risk/settings` | update (server-side sanity bounds enforced) |

## Error model
Consistent FastAPI errors: 401 unauthenticated, 400 domain rejections (risk/validation
messages included in `detail`), 404, 422 validation. Unhandled errors are logged with a
request id and returned as a generic 500 (no stack traces to clients).
