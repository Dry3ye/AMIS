"""Base runtime: deterministic composition root shared by all contexts."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from atos.db.event_store import EventStore
from atos.domain.intent import Intent
from atos.events.base import DomainEvent
from atos.events.types import (
    IntentAdmittedEvent,
    IntentCreatedEvent,
    IntentRejectedEvent,
    OrderFilledEvent,
    OrderSubmittedEvent,
)
from atos.execution.adapter import ExecutionAdapter
from atos.kernel.bus import EventBus
from atos.kernel.execution import ExecutionPlanner
from atos.kernel.risk import RiskGate, RiskLimits
from atos.kernel.time import Clock

StrategyHook = Callable[[dict[str, Any], DomainEvent], list[Intent]]


class Runtime:
    """Composes clock + bus + strategy + risk + planner + adapter.

    The runtime holds no per-bar history: ``state`` carries only the run
    counter, and bars are not retained after they are processed. Strategies that
    need price history own their own bounded window.
    """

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
        # A run identity is required to derive deterministic event ids; ad-hoc
        # runtimes (tests, notebooks) get one, but reproducible replay requires
        # the caller to supply it (BacktestService does).
        self.run_id = run_id or f"run.{uuid4().hex[:12]}"
        self._event_seq = 0
        self._intent_seq = 0
        self._now: datetime = datetime(1970, 1, 1, tzinfo=UTC)
        self._state: dict[str, Any] = {"bars_processed": 0}
        # Notional is recorded at admission and released on the fill, so the two
        # sides of the exposure ledger are always denominated in the same unit.
        self._admitted_notional: dict[str, float] = {}
        self.adapter.on_event(self.bus.publish)
        self.bus.subscribe("order.filled", self._on_order_filled)
        if self.persistence is not None:
            self.bus.subscribe("*", self._persist_event)

    def _on_order_filled(self, event: DomainEvent) -> None:
        """Settle risk exposure when a fill lands."""
        if isinstance(event, OrderFilledEvent):
            intent_id = event.payload["intent_id"]
            notional = self._admitted_notional.pop(intent_id, 0.0)
            self.risk.settle(intent_id, notional)

    def _persist_event(self, event: DomainEvent) -> None:
        """Append every published event, stamped deterministically for this run."""
        if self.persistence is None:
            return
        self._event_seq += 1
        stamped = event.stamped(
            event_id=f"evt.{self.run_id}.{self._event_seq:08d}",
            occurred_at=self._now,
        )
        self.persistence.append(stamped, run_id=self.run_id)

    def _execute(self, intent: Intent) -> None:
        """Drive one Intent through admission, planning and submission."""
        # Run-scoped identity: plan ids derived from intent ids must be
        # reproducible when the same run_id and inputs are replayed.
        self._intent_seq += 1
        intent = intent.with_id(f"int.{self.run_id}.{self._intent_seq:06d}")
        self.bus.publish(
            IntentCreatedEvent(
                aggregate_id=intent.instrument_symbol,
                payload={"intent_id": intent.intent_id},
            )
        )
        decision = self.risk.admit(intent, intent.notional_usd)
        if not decision.admitted:
            self.bus.publish(
                IntentRejectedEvent(
                    aggregate_id=intent.instrument_symbol,
                    payload={"intent_id": intent.intent_id, "reason": decision.reason_code},
                )
            )
            return

        self._admitted_notional[intent.intent_id] = intent.notional_usd
        self.bus.publish(
            IntentAdmittedEvent(
                aggregate_id=intent.instrument_symbol,
                payload={"intent_id": intent.intent_id},
            )
        )
        plan = self.planner.plan(intent)
        # Submissions belong in the audit trail: an admitted intent that never
        # reached a venue must be distinguishable from one that did.
        self.bus.publish(
            OrderSubmittedEvent(
                aggregate_id=plan.instrument_symbol,
                payload={
                    "plan_id": plan.plan_id,
                    "intent_id": intent.intent_id,
                    "quantity": plan.quantity,
                    "order_type": plan.order_type.value,
                    "side": plan.side.value,
                },
            )
        )
        self.adapter.submit(plan)

    def step(self, event: DomainEvent) -> None:
        """Process one bar through the Core-Step-Pipeline.

        Pending orders from the previous bar are filled against THIS bar
        first (no same-bar look-ahead bias), then the strategy evaluates
        this bar and submits new orders (filled on the next bar).
        """
        # One clock tick per bar: every decision made on this bar is stamped
        # with this bar's time, never with the wall clock.
        self._now = self.clock.utcnow()
        self.adapter.feed_bar(event)
        self.bus.publish(event)
        self._state["bars_processed"] += 1
        for intent in self.strategy(self._state, event):
            self._execute(intent)
        self.bus.drain()
