"""Typed connectivity ports; implementations and third-party SDKs stay at the edges."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Protocol, runtime_checkable

from atos.connectivity.models import (
    AccountSnapshot,
    BrokerCapabilities,
    ExecutionRecord,
    InstrumentMapping,
    MarketBar,
    PositionSnapshot,
    WorkingOrder,
)
from atos.execution.types import SubmissionAck
from atos.kernel.execution import ExecutionPlan


@runtime_checkable
class HistoricalMarketDataProvider(Protocol):
    """Fetch completed historical bars for an explicitly mapped instrument."""

    provider_name: str

    def fetch_bars(
        self,
        mapping: InstrumentMapping,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> Iterable[MarketBar]: ...


@runtime_checkable
class CompletedBarFeed(Protocol):
    """Subscribe to completed bars; implementations must not emit partial bars."""

    provider_name: str

    def subscribe_completed_bars(self, mapping: InstrumentMapping) -> Iterable[MarketBar]: ...


@runtime_checkable
class BrokerConnector(Protocol):
    """Broker-facing port. No provider SDK or credentials enter the domain/kernel."""

    connector_name: str

    def discover_instruments(self) -> Sequence[InstrumentMapping]: ...

    def capabilities(self, mapping: InstrumentMapping) -> BrokerCapabilities: ...

    def account_snapshot(self, account_id: str) -> AccountSnapshot: ...

    def positions(self, account_id: str) -> Sequence[PositionSnapshot]: ...

    def working_orders(self, account_id: str) -> Sequence[WorkingOrder]: ...

    def submit(
        self, account_id: str, plan: ExecutionPlan, client_order_id: str
    ) -> SubmissionAck: ...

    def cancel(self, account_id: str, client_order_id: str) -> bool: ...

    def executions_since(
        self, account_id: str, cursor: str | None
    ) -> Sequence[ExecutionRecord]: ...

    def reconcile(self, account_id: str, client_order_id: str) -> WorkingOrder | None: ...


__all__ = ["BrokerConnector", "CompletedBarFeed", "HistoricalMarketDataProvider"]
