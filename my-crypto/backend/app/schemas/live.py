from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ConnectionCreate(BaseModel):
    exchange_id: str = Field(max_length=32)
    label: str = Field(max_length=100)
    api_key: str = Field(min_length=8, max_length=256)
    api_secret: str = Field(min_length=8, max_length=256)
    passphrase: str | None = Field(None, max_length=128)


class ConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    exchange_id: str
    label: str
    status: str
    permissions_note: str | None
    last_checked_at: datetime | None
    created_at: datetime


class ActivationRequest(BaseModel):
    confirmation_phrase: str


class LiveStatusOut(BaseModel):
    globally_enabled: bool
    account_trading_enabled: bool
    confirmation_required: bool
    max_order_usdt: Decimal
    connections: list[ConnectionOut]


class LiveOrderCreate(BaseModel):
    pair_id: UUID
    side: str
    order_type: str = "market"
    quantity_base: Decimal | None = None
    quote_amount: Decimal | None = None
    limit_price: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    recommendation_id: UUID | None = None


class LiveOrderOut(BaseModel):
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
    exchange_order_id: str | None
    created_at: datetime
    filled_at: datetime | None


class ConfirmationRequest(BaseModel):
    confirmation_token: str


class ConfirmationOut(BaseModel):
    order_id: UUID
    confirmation_token: str
    message: str


class LiveTradeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    symbol: str
    side: str
    entry_price: Decimal
    exit_price: Decimal
    quantity_base: Decimal
    fees: Decimal
    net_pnl: Decimal
    tx_hash: str | None
    opened_at: datetime
    closed_at: datetime
