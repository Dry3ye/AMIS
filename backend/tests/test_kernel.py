"""Kernel determinism and pipeline tests (Phase 2)."""

from datetime import datetime, timezone

from atos.kernel.time import FixedClock, VirtualClock
from atos.kernel.bus import EventBus
from atos.kernel.risk import RiskGate, RiskLimits, RiskDecision
from atos.kernel.execution import ExecutionPlanner, ExecutionPlan, OrderType
from atos.domain.intent import Intent, IntentSide
from atos.events.base import DomainEvent
from atos.events.types import IntentCreatedEvent, MarketDataEvent


# ─── Clock tests ──────────────────────────────────────────────────────────────


def test_fixed_clock_always_returns_same_time() -> None:
    clock = FixedClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert clock.utcnow() == clock.utcnow()


def test_virtual_clock_advances_by_step() -> None:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    clock = VirtualClock(start)
    t1 = clock.utcnow()
    t2 = clock.utcnow()
    assert t1 != t2
    assert t2 > t1


# ─── EventBus tests ───────────────────────────────────────────────────────────


def test_bus_fires_handler_in_publish_order() -> None:
    bus = EventBus()
    received: list[str] = []
    bus.subscribe("test.event", lambda e: received.append(e.aggregate_id))
    bus.publish(DomainEvent(event_type="test.event", aggregate_id="a"))
    bus.publish(DomainEvent(event_type="test.event", aggregate_id="b"))
    bus.publish(DomainEvent(event_type="test.event", aggregate_id="c"))
    bus.drain()
    assert received == ["a", "b", "c"]


def test_bus_preserves_determinism_across_multiple_runs() -> None:
    def run() -> list[str]:
        bus = EventBus()
        received: list[str] = []
        bus.subscribe("test.event", lambda e: received.append(e.aggregate_id))
        bus.publish(DomainEvent(event_type="test.event", aggregate_id="x"))
        bus.publish(DomainEvent(event_type="test.event", aggregate_id="y"))
        bus.drain()
        return received

    assert run() == run()  # deterministic same inputs


def test_bus_subscribe_is_idempotent() -> None:
    bus = EventBus()
    received: list[str] = []
    handler = lambda e: received.append(e.aggregate_id)
    bus.subscribe("test.event", handler)
    bus.subscribe("test.event", handler)  # duplicate ignored
    bus.publish(DomainEvent(event_type="test.event", aggregate_id="x"))
    bus.drain()
    assert received == ["x"]


def test_bus_pending_and_processed_counts() -> None:
    bus = EventBus()
    bus.publish(DomainEvent(event_type="test.event", aggregate_id="a"))
    bus.publish(DomainEvent(event_type="test.event", aggregate_id="b"))
    assert bus.pending_count == 2
    assert bus.processed_count == 0
    bus.drain()
    assert bus.pending_count == 0
    assert bus.processed_count == 2


# ─── RiskGate tests ───────────────────────────────────────────────────────────


def _make_intent(strategy: str = "strat.statarb.pairs") -> Intent:
    return Intent(side=IntentSide.BUY, instrument_symbol="BTCUSDT",
                  hypothesis_id="hyp.test", strategy=strategy)


def test_risk_gate_admits_valid_intent() -> None:
    gate = RiskGate(RiskLimits())
    decision = gate.admit(_make_intent(), intent_notional_usd=5_000)
    assert decision.admitted
    assert decision.reason_code is None
    assert gate.open_intent_count == 1


def test_risk_gate_rejects_disallowed_strategy() -> None:
    gate = RiskGate(RiskLimits())
    decision = gate.admit(_make_intent(strategy="strat.unapproved"), intent_notional_usd=5_000)
    assert decision.rejected
    assert decision.reason_code == "strategy_not_allowed"


def test_risk_gate_rejects_max_open_intents() -> None:
    gate = RiskGate(RiskLimits(max_open_intents=2))
    gate.admit(_make_intent(), intent_notional_usd=1_000)
    gate.admit(_make_intent(), intent_notional_usd=1_000)
    decision = gate.admit(_make_intent(), intent_notional_usd=1_000)
    assert decision.rejected
    assert decision.reason_code == "max_open_intents_exceeded"


def test_risk_gate_rejects_max_intent_notional() -> None:
    gate = RiskGate(RiskLimits(max_intent_notional_usd=1_000))
    decision = gate.admit(_make_intent(), intent_notional_usd=5_000)
    assert decision.rejected
    assert decision.reason_code == "max_intent_notional_exceeded"


def test_risk_gate_rejects_net_exposure() -> None:
    gate = RiskGate(RiskLimits(max_net_exposure_usd=10_000))
    gate.admit(_make_intent(), intent_notional_usd=8_000)
    decision = gate.admit(_make_intent(), intent_notional_usd=5_000)
    assert decision.rejected
    assert decision.reason_code == "max_net_exposure_exceeded"


def test_risk_gate_settle_reduces_exposure() -> None:
    gate = RiskGate(RiskLimits(max_net_exposure_usd=10_000))
    intent = _make_intent()
    gate.admit(intent, intent_notional_usd=8_000)
    gate.settle(intent.intent_id, notional_usd=8_000)
    assert gate.open_intent_count == 0
    assert gate.net_exposure_usd == 0.0


# ─── ExecutionPlanner tests ──────────────────────────────────────────────────


def test_execution_planner_builds_market_order() -> None:
    planner = ExecutionPlanner()
    plan = planner.plan(_make_intent())
    assert plan.order_type == OrderType.MARKET
    assert plan.instrument_symbol == "BTCUSDT"
    assert plan.side == IntentSide.BUY


def test_execution_planner_unresolvable_qty_raises() -> None:
    planner = ExecutionPlanner(qty_by_rule={})
    intent = Intent(side=IntentSide.BUY, instrument_symbol="BTCUSDT",
                    hypothesis_id="hyp.x", strategy="strat.x", qty_rule="unknown")
    import pytest
    with pytest.raises(ValueError, match="unresolvable qty_rule"):
        planner.plan(intent)