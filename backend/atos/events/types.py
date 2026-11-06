"""Canonical event types per ADR-006."""

from __future__ import annotations

from .base import DomainEvent


class MarketDataEvent(DomainEvent):
    """Canonical market data event: OHLCV candle."""

    event_type: str = "market.data"


class MarketBarEvent(DomainEvent):
    """Canonical bar event for backtest/replay bar streams."""

    event_type: str = "market.bar"


class IntentCreatedEvent(DomainEvent):
    """A strategy module emitted a new Intent."""

    event_type: str = "intent.created"


class IntentAdmittedEvent(DomainEvent):
    """An Intent passed the risk gate."""

    event_type: str = "intent.admitted"


class IntentRejectedEvent(DomainEvent):
    """An Intent was rejected at the risk gate."""

    event_type: str = "intent.rejected"


class HypothesisCreatedEvent(DomainEvent):
    """A research hypothesis was registered."""

    event_type: str = "hypothesis.created"


class OrderSubmittedEvent(DomainEvent):
    """The runtime attempted to submit an execution plan to an adapter."""

    event_type: str = "order.submitted"


class OrderAcknowledgedEvent(DomainEvent):
    """The adapter acknowledged a submission; fills are reported separately."""

    event_type: str = "order.acknowledged"


class OrderSubmissionUncertainEvent(DomainEvent):
    """The runtime could not establish whether the venue accepted the order."""

    event_type: str = "order.submission_uncertain"


class OrderFilledEvent(DomainEvent):
    """An adapter reported a fill against the submitted plan."""

    event_type: str = "order.filled"


class OrderRejectedEvent(DomainEvent):
    """An adapter reported a rejection for a submitted plan."""

    event_type: str = "order.rejected"


__all__ = [
    "DomainEvent",
    "MarketDataEvent",
    "MarketBarEvent",
    "IntentCreatedEvent",
    "IntentAdmittedEvent",
    "IntentRejectedEvent",
    "HypothesisCreatedEvent",
    "OrderSubmittedEvent",
    "OrderAcknowledgedEvent",
    "OrderSubmissionUncertainEvent",
    "OrderFilledEvent",
    "OrderRejectedEvent",
]
