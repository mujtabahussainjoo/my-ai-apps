from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class PlaceOrderRequest(BaseModel):
    pair_id: UUID
    side: str
    order_type: str = "market"
    quantity_base: Decimal | None = None
    quote_amount: Decimal | None = None
    limit_price: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    recommendation_id: UUID | None = None
    taken_by: str = "manual"


class ExecuteRecommendationRequest(BaseModel):
    recommendation_id: UUID


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    symbol: str
    side: str
    order_type: str
    status: str
    requested_price: Decimal | None
    filled_price: Decimal | None
    quantity_base: Decimal
    filled_quantity_base: Decimal
    quote_amount: Decimal | None
    fee: Decimal
    stop_loss: Decimal | None
    take_profit: Decimal | None
    recommendation_id: UUID | None
    taken_by: str = "manual"
    created_at: datetime
    filled_at: datetime | None


class PositionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    symbol: str
    status: str
    quantity_base: Decimal
    avg_entry_price: Decimal
    stop_loss: Decimal | None
    take_profit: Decimal | None
    realized_pnl: Decimal
    mark_price: Decimal | None = None
    value: Decimal | None = None
    unrealized_pnl: Decimal | None = None
    recommendation_id: UUID | None
    taken_by: str = "manual"
    opened_at: datetime
    closed_at: datetime | None


class TradeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    symbol: str
    side: str
    entry_price: Decimal
    exit_price: Decimal
    quantity_base: Decimal
    gross_pnl: Decimal
    fees: Decimal
    net_pnl: Decimal
    pnl_pct: Decimal
    exit_reason: str
    opened_at: datetime
    closed_at: datetime
    taken_by: str = "manual"


class AccountOut(BaseModel):
    id: UUID
    account_type: str
    base_currency: str
    initial_balance: Decimal
    current_balance: Decimal
    trading_enabled: bool
    auto_trade: bool = False


class ValuationOut(BaseModel):
    account_id: str
    account_type: str
    cash_balance: Decimal
    positions_value: Decimal
    total_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl_cumulative: Decimal
    open_positions: list[dict[str, Any]]


class PerformanceOut(BaseModel):
    account_id: str
    account_type: str
    total_value: Decimal
    cash_balance: Decimal
    positions_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl_total: Decimal
    daily_pnl: Decimal
    weekly_pnl: Decimal
    monthly_pnl: Decimal
    total_pnl: Decimal
    win_rate: Decimal
    profit_factor: Decimal
    avg_winning_trade: Decimal
    avg_losing_trade: Decimal
    max_drawdown_pct: Decimal
    sharpe_ratio: Decimal
    sortino_ratio: Decimal
    trades_count: int
    avg_risk_reward: Decimal | None
    equity_curve: list[dict[str, Any]]
    by_symbol: list[dict[str, Any]]
    by_exit_reason: list[dict[str, Any]]
    by_taken_by: list[dict[str, Any]] = []
