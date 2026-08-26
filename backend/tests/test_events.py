"""Canonical event model tests (ADR-006)."""

import json

from atos.events.base import DomainEvent
from atos.events.types import (
    HypothesisCreatedEvent,
    IntentAdmittedEvent,
    IntentCreatedEvent,
    IntentRejectedEvent,
    MarketDataEvent,
)


class TestDomainEventBase:
    def test_defaults(self) -> None:
        evt = DomainEvent(event_type="test.event", aggregate_id="agg.1")
        assert evt.event_id.startswith("evt.")
        assert evt.version == 1
        assert evt.payload == {}

    def test_serialization_round_trip(self) -> None:
        evt = DomainEvent(event_type="test.event", aggregate_id="agg.1", payload={"k": "v"})
        restored = DomainEvent.model_validate_json(evt.model_dump_json())
        assert restored == evt


class TestTypedEvents:
    def test_market_data_event(self) -> None:
        evt = MarketDataEvent(
            aggregate_id="BTCUSDT",
            payload={
                "instrument": "BTCUSDT",
                "interval": "1h",
                "open": 60000.0,
                "high": 61000.0,
                "low": 59500.0,
                "close": 60500.0,
                "volume": 123.4,
                "candle_time": "2026-08-06T00:00:00Z",
            },
        )
        assert evt.event_type == "market.data"

    def test_intent_lifecycle_event_types(self) -> None:
        created = IntentCreatedEvent(aggregate_id="int.a")
        admitted = IntentAdmittedEvent(aggregate_id="int.a")
        rejected = IntentRejectedEvent(aggregate_id="int.a")
        assert created.event_type == "intent.created"
        assert admitted.event_type == "intent.admitted"
        assert rejected.event_type == "intent.rejected"

    def test_hypothesis_event_type(self) -> None:
        evt = HypothesisCreatedEvent(aggregate_id="hyp.1")
        assert evt.event_type == "hypothesis.created"