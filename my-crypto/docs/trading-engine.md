# Trading Engines

## Demo (paper) trading engine

Independent paper-trading ledger backed by real market prices. Completely isolated from
live balances/execution (separate tables; live account starts at 0 and locked).

- Default balance: **10,000 USDT** (`DEMO_INITIAL_BALANCE`).
- **Market orders** fill immediately at the latest snapshot price (fallback: last closed
  candle) with slippage against the trader: buy at `price × (1 + slip)`, sell at
  `price × (1 − slip)`; taker fee on quote notional.
- **Limit orders** reserve funds on placement (`accounts.locked_balance`); filled by the
  monitor when price crosses the limit (buy at `min(limit, market)` after slippage,
  sell at `max(limit, market)`); released on cancel; rejected at fill if reserved funds
  are short.
- **Positions**: one long position per pair (spot only). Buys average into the position
  (fee included in cost basis); sells realize P&L proportionally — partial fills supported.
- **Stop-loss / take-profit monitoring** runs every minute (Celery beat): SL is
  stop-market semantics (fills at market after slippage), TP is limit semantics (fills at
  TP or better). Every automated exit writes a `demo_trades` row with the exit reason.
- **Immutability**: orders/trades are append-only records; balances move through explicit
  accounting (current_balance + locked_balance); nothing is silently rewritten.
- **No look-ahead**: fills use only price data available at or before execution time.

All money math uses `Decimal`; per-user risk settings provide fee/slippage rates
(defaults: taker 10 bps, slippage 10 bps).

## Live spot trading module

Separate module with layered, fail-closed safety:

1. **Global kill switch** — `LIVE_TRADING_ENABLED=false` blocks everything.
2. **Account activation** — user must POST `/live/activate` with the exact phrase
   `ENABLE LIVE SPOT TRADING`.
3. **Encrypted credentials** — API key/secret/passphrase stored Fernet-encrypted; never
   returned by any endpoint; minimum permissions enforced by policy (read + spot trade,
   **never** withdrawal).
4. **Two-step order confirmation** — orders are *staged* (`pending`) with a one-time token
   valid 120s; execution requires posting the token back; the confirmation window expiry
   cancels the order.
5. **Preflight re-check at confirmation time** (fail-closed):
   - global + account switches, verified connection
   - spot market only
   - order notional ≤ `LIVE_MAX_ORDER_USDT` and ≥ exchange min notional
   - order ≤ 0.5% of 24h quote volume (price-impact guard)
   - request price within 2% of market price (stale-data guard)
   - market data must exist — the engine refuses to "trade blind"
6. **Execution** — via CCXT `create_order` spot only (market/limit); exchange order id and
   response stored on the order; fills recorded as `live_trades`; order status can be
   re-synced from the exchange.
7. **Auditability** — every stage (created / executed / rejected / exchange error) writes an
   `audit_logs` entry.

The application never executes a live trade solely because an LLM recommended it: an LLM
recommendation is at most a *suggestion*; a human must stage **and** confirm, and the
deterministic preflight must pass.

## Performance measurement

- `portfolio_snapshots` every 5 minutes per account (total value, cash, positions value,
  unrealized, cumulative realized, daily P&L).
- `/api/v1/performance/{demo|live}` returns: total/daily/weekly/monthly P&L, win rate,
  profit factor, average win/loss, max drawdown (equity-curve based), annualized Sharpe
  and Sortino (daily snapshot returns), average R/R of executed recommendations,
  breakdowns by symbol and exit reason.
- Demo and live results are always reported separately — never blended.
