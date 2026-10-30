"""Deterministic simulated exchange (P0 fill model)."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from atos.events.base import DomainEvent
from atos.events.types import OrderFilledEvent
from atos.execution.adapter import ExecutionAdapter
from atos.execution.cost import CostModel
from atos.execution.types import SubmissionAck
from atos.kernel.execution import ExecutionPlan, OrderType


class _PendingOrder:
    __slots__ = ("plan",)

    def __init__(self, plan: ExecutionPlan) -> None:
        self.plan = plan


class SimulatedExchange(ExecutionAdapter):
    """Bar-driven deterministic exchange used by Backtest and Replay runtimes."""

    def __init__(self, cost: CostModel | None = None) -> None:
        self._cost = cost or CostModel()
        self._pending: dict[str, _PendingOrder] = {}
        self._callback: Callable[[DomainEvent], None] | None = None
        self._fills: list[tuple[str, str, str, float, float]] = []

    def on_event(self, callback: Callable[[DomainEvent], None]) -> None:
        self._callback = callback

    def submit(self, plan: ExecutionPlan) -> SubmissionAck:
        self._pending[plan.plan_id] = _PendingOrder(plan)
        ack_id = f"ack.{uuid.uuid4().hex[:8]}"
        return SubmissionAck(plan_id=plan.plan_id, ack_id=ack_id)

    def feed_bar(self, event: DomainEvent) -> None:
        if event.event_type != "market.bar":
            return
        symbol = event.aggregate_id
        close = float(event.payload["close"])
        high = float(event.payload["high"])
        low = float(event.payload["low"])
        for plan_id, pending in list(self._pending.items()):
            plan = pending.plan
            if plan.instrument_symbol != symbol:
                continue
            fill = self._maybe_fill(plan, close, high, low)
            if fill is None:
                continue
            self._pending.pop(plan_id)
            self._fills.append((plan_id, symbol, plan.side.value, fill, plan.quantity))
            self._emit_fill(plan, fill)

    def _maybe_fill(
        self, plan: ExecutionPlan, close: float, high: float, low: float
    ) -> float | None:
        if plan.order_type == OrderType.MARKET:
            return self._cost.apply(close, plan.quantity, is_buy=plan.side.value == "buy")
        if plan.order_type == OrderType.LIMIT and plan.limit_price is not None:
            touched = (
                low <= plan.limit_price if plan.side.value == "buy" else high >= plan.limit_price
            )
            return plan.limit_price if touched else None
        if plan.order_type == OrderType.STOP and plan.stop_price is not None:
            touched = (
                high >= plan.stop_price if plan.side.value == "buy" else low <= plan.stop_price
            )
            if not touched:
                return None
            slippage = plan.stop_price * self._cost.slippage_bps / 10_000
            return (
                plan.stop_price + slippage
                if plan.side.value == "buy"
                else plan.stop_price - slippage
            )
        return None

    def _emit_fill(self, plan: ExecutionPlan, price: float) -> None:
        if self._callback is None:
            return
        self._callback(
            OrderFilledEvent(
                aggregate_id=plan.instrument_symbol,
                payload={
                    "plan_id": plan.plan_id,
                    "intent_id": plan.intent_id,
                    "fill_price": price,
                    "quantity": plan.quantity,
                    "side": plan.side.value,
                },
            )
        )

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    @property
    def fill_count(self) -> int:
        return len(self._fills)

    @property
    def fills(self) -> list[tuple[str, str, str, float, float]]:
        """Completed fills: (plan_id, symbol, side, fill_price, quantity)."""
        return list(self._fills)
