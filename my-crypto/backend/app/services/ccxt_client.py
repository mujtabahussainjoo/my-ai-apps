from __future__ import annotations

import logging

import ccxt

logger = logging.getLogger(__name__)

TIMEFRAME_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}


class ExchangeClient:
    def __init__(self, exchange_id: str = "", config: dict | None = None):
        from app.core.config import settings

        self.exchange_id = exchange_id or settings.exchange_id
        if not hasattr(ccxt, self.exchange_id):
            raise ValueError(f"Unknown ccxt exchange id: {self.exchange_id}")
        self.exchange: ccxt.Exchange = getattr(ccxt, self.exchange_id)(
            {
                "enableRateLimit": True,
                "options": {"defaultType": "spot"},
                **(config or {}),
            }
        )
        self._markets: dict[str, dict] | None = None

    def spot_markets(self) -> list[dict]:
        if self._markets is None:
            raw = self.exchange.load_markets()
            self._markets = {
                symbol: m
                for symbol, m in raw.items()
                if m.get("spot") and m.get("active", True)
            }
        return [
            {
                "symbol": symbol,
                "base": m["base"],
                "quote": m["quote"],
                "min_notional": _min_notional(m),
                "tick_size": _precision_value(m, "price"),
                "step_size": _precision_value(m, "amount"),
            }
            for symbol, m in self._markets.items()
            if m.get("quote") == "USDT"
        ]

    def fetch_ohlcv(
        self, symbol: str, timeframe: str, limit: int = 300, since: int | None = None
    ) -> list[list]:
        return self.exchange.fetch_ohlcv(
            symbol, timeframe=timeframe, limit=limit, since=since
        )

    def fetch_tickers(self, symbols: list[str] | None = None) -> dict[str, dict]:
        try:
            tickers = self.exchange.fetch_tickers(symbols)
        except ccxt.NotSupported:
            tickers = {}
            for symbol in symbols or []:
                tickers[symbol] = self.exchange.fetch_ticker(symbol)
        return tickers

    def fetch_ticker(self, symbol: str) -> dict:
        return self.exchange.fetch_ticker(symbol)

    def fetch_balance(self) -> dict:
        return self.exchange.fetch_balance()

    def create_spot_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        amount: float,
        price: float | None = None,
        params: dict | None = None,
    ) -> dict:
        if order_type not in ("market", "limit"):
            raise ValueError(f"Only spot market/limit orders allowed, got {order_type}")
        return self.exchange.create_order(
            symbol, order_type, side, amount, price, params or {}
        )

    def fetch_order(self, order_id: str, symbol: str) -> dict:
        return self.exchange.fetch_order(order_id, symbol)

    def close(self) -> None:
        try:
            self.exchange.close()
        except Exception:
            pass


def get_exchange() -> ExchangeClient:
    from app.core.config import settings

    candidates = [settings.exchange_id] + [
        x.strip() for x in settings.exchange_fallbacks.split(",") if x.strip()
    ]
    last_error: Exception | None = None
    for exchange_id in candidates:
        try:
            client = ExchangeClient(exchange_id)
            client.spot_markets()
            return client
        except Exception as exc:
            last_error = exc
            logger.warning("exchange %s unavailable, trying next: %s", exchange_id, exc)
    raise RuntimeError(f"No exchange reachable, last error: {last_error}")


def _min_notional(m: dict) -> float | None:
    limits = m.get("limits", {}).get("cost", {})
    if limits.get("min") is not None:
        return float(limits["min"])
    market_limits = m.get("limits", {}).get("market", {}).get("cost", {})
    return float(market_limits.get("min")) if market_limits.get("min") else None


def _precision_value(m: dict, kind: str) -> float | None:
    precision = m.get("precision", {})
    value = precision.get(kind)
    if value is None:
        return None
    if isinstance(value, int):
        return float(10**-value)
    return float(value)
