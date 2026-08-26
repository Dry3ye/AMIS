"""Base runtime: deterministic composition root shared by all contexts."""

from __future__ import annotations

from typing import Callable

from atos.db.event_store import EventStore
from atos.domain.intent import Intent
from atos.events.base import DomainEvent
from atos.events.types import (
    IntentAdmittedEvent,
    IntentCreatedEvent,
    IntentRejectedEvent,
    OrderFilledEvent,
)
from atos.execution.adapter import ExecutionAdapter
from atos.kernel.bus import EventBus
from atos.kernel.execution import ExecutionPlanner
from atos.kernel.risk import RiskGate, RiskLimits
from atos.kernel.time import Clock

StrategyHook = Callable[[dict, DomainEvent], list[Intent]]


class Runtime:
    """Composes clock + bus + strategy + risk + planner + adapter."""

    def __init__(
        self,
        clock: Clock,
        adapter: ExecutionAdapter,
        strategy: StrategyHook,
        risk: RiskGate | None = None,
        planner: ExecutionPlanner | None = None,
        persistence: EventStore | None = None,
        run_id: str | None = None,
    ) -> None:
        self.clock = clock
        self.bus = EventBus()
        self.adapter = adapter
        self.strategy = strategy
        self.risk = risk or RiskGate(RiskLimits())
        self.planner = planner or ExecutionPlanner()
        self.persistence = persistence
        self.run_id = run_id
        self._state: dict = {"events": []}
        self.adapter.on_event(self.bus.publish)
        self.bus.subscribe("order.filled", self._on_order_filled)
        if self.persistence is not None:
            self.bus.subscribe("*", self._persist_event)

    @staticmethod
    def _notional(intent: Intent) -> float:
        """Deterministic notional estimate for risk admission."""
        return float(intent.metadata.get("notional_usd", 1.0))

    def _on_order_filled(self, event: DomainEvent) -> None:
        """Settle risk exposure when a fill lands."""
        if isinstance(event, OrderFilledEvent):
            self.risk.settle(
                event.payload["intent_id"],
                event.payload["quantity"],
            )

    def _persist_event(self, event: DomainEvent) -> None:
        """Append every published event to the event log, scoped to run_id."""
        if self.persistence is not None:
            self.persistence.append(event, run_id=self.run_id)

    def step(self, event: DomainEvent) -> None:
        """Process one bar through the Core-Step-Pipeline.

        Pending orders from the previous bar are filled against THIS bar
        first (no same-bar look-ahead bias), then the strategy evaluates
        this bar and submits new orders (filled on the next bar).
        """
        self.adapter.feed_bar(event)
        self.bus.publish(event)
        self._state["events"].append(event)
        intents = self.strategy(self._state, event)
        for intent in intents:
            self.bus.publish(IntentCreatedEvent(
                aggregate_id=intent.instrument_symbol,
                payload={"intent_id": intent.intent_id},
            ))
            decision = self.risk.admit(intent, self._notional(intent))
            if decision.admitted:
                self.bus.publish(IntentAdmittedEvent(
                    aggregate_id=intent.instrument_symbol,
                    payload={"intent_id": intent.intent_id},
                ))
                plan = self.planner.plan(intent)
                self.adapter.submit(plan)
            else:
                self.bus.publish(IntentRejectedEvent(
                    aggregate_id=intent.instrument_symbol,
                    payload={"intent_id": intent.intent_id, "reason": decision.reason_code},
                ))
        self.bus.drain()