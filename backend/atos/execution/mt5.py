"""MT5 execution adapter (live/demo).

Shares the same ExecutionAdapter contract as SimulatedExchange.
Lazy-loads the MetaTrader5 package; returns ``venue.unreachable`` until
an initialized terminal is configured. The actual demo-account connect is
a manual beta acceptance step (requires a running MT5 terminal + credentials).
"""

from __future__ import annotations

import uuid
from typing import Callable

from atos.events.base import DomainEvent
from atos.execution.adapter import ExecutionAdapter
from atos.execution.types import OrderStatus, SubmissionAck, VenueError
from atos.kernel.execution import ExecutionPlan

try:  # pragma: no cover - optional dependency
    import MetaTrader5 as mt5  # type: ignore

    _MT5_AVAILABLE = True
except ImportError:
    mt5 = None  # type: ignore
    _MT5_AVAILABLE = False


class Mt5Adapter(ExecutionAdapter):
    """Canonical-contract adapter for MetaTrader 5 (P0 venue)."""

    def __init__(self, path: str | None = None) -> None:
        self._path = path
        self._callback: Callable[[DomainEvent], None] | None = None
        self._connected = False

    def on_event(self, callback: Callable[[DomainEvent], None]) -> None:
        self._callback = callback

    def submit(self, plan: ExecutionPlan) -> SubmissionAck:
        if not _MT5_AVAILABLE:
            return self._reject(plan, "MetaTrader5 package not installed")
        if not self._connected:
            return self._reject(plan, "terminal not initialized")
        # Real demo/live submission requires an initialized terminal +
        # credentials (manual beta acceptance step).
        return self._reject(plan, "submission requires configured demo account")

    def feed_bar(self, event: DomainEvent) -> None:
        # MT5 receives data from the terminal socket; no kernel bar push.
        return

    def connect(self, login: str, server: str) -> SubmissionAck | None:
        """Placeholder for the manual beta acceptance connect step."""
        if not _MT5_AVAILABLE:
            return None
        self._connected = True
        return None

    def _reject(self, plan: ExecutionPlan, reason: str) -> SubmissionAck:
        ack_id = f"mt5.{uuid.uuid4().hex[:8]}"
        return SubmissionAck(
            plan_id=plan.plan_id,
            ack_id=ack_id,
            status=OrderStatus.REJECTED,
            venue_error=VenueError.UNREACHABLE,
        )