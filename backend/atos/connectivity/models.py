"""Provider-independent instrument, market-data, and broker record contracts."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any


class BrokerOrderStatus(str, Enum):
    SUBMITTED = "submitted"
    WORKING = "working"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class InstrumentSpec:
    """Canonical tradable product; provider and broker symbols are separate mappings."""

    canonical_id: str
    product_type: str
    venue: str
    base_currency: str
    quote_currency: str
    tick_size: float
    quantity_step: float
    multiplier: float = 1.0
    session: str = "24x5"
    expiry: str | None = None

    def __post_init__(self) -> None:
        if not all((self.canonical_id, self.product_type, self.venue)):
            raise ValueError("canonical_id, product_type, and venue are required")
        for name in ("tick_size", "quantity_step", "multiplier"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a finite positive number")


@dataclass(frozen=True)
class InstrumentMapping:
    """Exact external-symbol mapping for one canonical instrument."""

    instrument: InstrumentSpec
    provider: str
    provider_symbol: str
    broker: str | None = None
    broker_symbol: str | None = None

    def __post_init__(self) -> None:
        if not self.provider or not self.provider_symbol:
            raise ValueError("provider and provider_symbol are required")
        if (self.broker is None) != (self.broker_symbol is None):
            raise ValueError("broker and broker_symbol must be configured together")


@dataclass(frozen=True)
class MarketBar:
    """Completed OHLCV bar with canonical identity and source provenance."""

    timestamp: datetime
    instrument_id: str
    provider_symbol: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    provenance: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        ts = self.timestamp
        if ts.tzinfo is None or ts.utcoffset() is None:
            raise ValueError("bar timestamp must include a timezone")
        object.__setattr__(self, "timestamp", ts.astimezone(UTC))
        if not self.instrument_id or not self.provider_symbol:
            raise ValueError("instrument_id and provider_symbol are required")
        values = (self.open, self.high, self.low, self.close, self.volume)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("OHLCV values must be finite")
        if min(self.open, self.high, self.low, self.close) <= 0 or self.volume < 0:
            raise ValueError("prices must be positive and volume must be non-negative")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("high must be at least open, close, and low")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("low must be at most open, close, and high")


@dataclass(frozen=True)
class FeedHealth:
    """Observable provider freshness and continuity status."""

    provider: str
    status: str
    observed_at: datetime
    last_bar_at: datetime | None = None
    delay_seconds: float | None = None
    gaps: tuple[datetime, ...] = ()
    detail: str | None = None


@dataclass(frozen=True)
class AccountSnapshot:
    account_id: str
    currency: str
    balance: float
    equity: float
    captured_at: datetime


@dataclass(frozen=True)
class PositionSnapshot:
    account_id: str
    broker_symbol: str
    quantity: float
    average_price: float
    captured_at: datetime


@dataclass(frozen=True)
class WorkingOrder:
    account_id: str
    client_order_id: str
    broker_order_id: str | None
    broker_symbol: str
    status: BrokerOrderStatus
    quantity: float


@dataclass(frozen=True)
class ExecutionRecord:
    account_id: str
    client_order_id: str
    broker_order_id: str
    execution_id: str
    broker_symbol: str
    side: str
    quantity: float
    price: float
    occurred_at: datetime


@dataclass(frozen=True)
class BrokerCapabilities:
    supported_order_types: frozenset[str]
    supports_client_order_id: bool
    supports_protective_orders: bool
    supports_cancel: bool


__all__ = [
    "AccountSnapshot",
    "BrokerCapabilities",
    "BrokerOrderStatus",
    "ExecutionRecord",
    "FeedHealth",
    "InstrumentMapping",
    "InstrumentSpec",
    "MarketBar",
    "PositionSnapshot",
    "WorkingOrder",
]
