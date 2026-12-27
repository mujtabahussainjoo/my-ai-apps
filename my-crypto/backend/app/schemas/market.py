from datetime import datetime
from decimal import Decimal
import uuid

from pydantic import BaseModel, ConfigDict


class CoinBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    coingecko_id: str
    symbol: str
    name: str
    image_url: str | None
    market_cap_rank: int | None
    is_eligible: bool
    excluded_reason: str | None


class PairMarketRow(BaseModel):
    pair_id: uuid.UUID
    symbol: str
    exchange_id: str
    base_symbol: str
    quote_symbol: str
    is_eligible: bool
    min_notional: Decimal | None
    price: Decimal | None
    change_pct_24h: Decimal | None
    volume_24h: Decimal | None
    spread_bps: Decimal | None
    liquidity_score: Decimal | None
    snapshot_at: datetime | None
    scan: dict | None
    coin: CoinBrief | None


class CandleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    closed: bool


class PairDetail(BaseModel):
    pair_id: uuid.UUID
    symbol: str
    exchange_id: str
    base_symbol: str
    quote_symbol: str
    coin: CoinBrief | None
    latest_snapshot: dict | None
    indicators_by_timeframe: dict


class ScanCandidateOut(BaseModel):
    symbol: str
    pair_id: str
    cryptocurrency_id: str | None
    price: float
    change_pct_24h: float | None
    volume_24h_usd: float | None
    liquidity_score: float
    rel_volume: float | None
    volatility_pct: float | None
    trend: str
    rsi_14: float | None
    adx_14: float | None
    unusual_volume: bool
    volatility_expansion: bool
    breakout: bool
    consolidation: bool
    scan_score: float
    reasons: list[str]
    analysis: dict


class SyncOut(BaseModel):
    task_id: str | None
    mode: str
    summary: dict | None = None


class FxRateOut(BaseModel):
    base: str
    quote: str
    rate: float
    source: str
    fetched_at: datetime
