"""Deterministic in-memory event bus (single-writer, ordered dispatch)."""

from __future__ import annotations

import heapq
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

from atos.events.base import DomainEvent

EventHandler = Callable[[DomainEvent], None]


@dataclass(frozen=True)
class Envelope:
    """Event wrapper carrying the canonical processing order."""

    seq: int
    event: DomainEvent

    def __lt__(self, other: "Envelope") -> bool:
        return self.seq < other.seq


class EventBus:
    """In-process bus preserving FIFO order per event_type.

    Determinism guarantee: handlers receive events in the exact order they
    were published (single writer). No unordered collection iteration affects
    decision order.
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)
        self._seq = 0
        self._queue: list[Envelope] = []
        self._published: list[DomainEvent] = []

    def subscribe(self, event_type: str, handler: EventHandler) -> None:
        if event_type not in self._handlers or handler not in self._handlers[event_type]:
            self._handlers[event_type].append(handler)

    def publish(self, event: DomainEvent) -> None:
        self._seq += 1
        heapq.heappush(self._queue, Envelope(self._seq, event))
        self._published.append(event)

    def drain(self) -> None:
        """Deliver all pending events in canonical order."""
        while self._queue:
            envelope = heapq.heappop(self._queue)
            handlers = list(self._handlers.get(envelope.event.event_type, []))
            handlers += self._handlers.get("*", [])
            for handler in handlers:
                handler(envelope.event)

    @property
    def processed_count(self) -> int:
        return self._published.__len__() - len(self._queue)

    @property
    def pending_count(self) -> int:
        return len(self._queue)