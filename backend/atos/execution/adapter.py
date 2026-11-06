"""Execution adapter boundary (hexagonal).

Per Engine-Research-Execution: adapters are OUTSIDE the deterministic core.
They normalize venue traffic to/from canonical events.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable

from atos.events.base import DomainEvent
from atos.execution.types import SubmissionAck
from atos.kernel.execution import ExecutionPlan


class ExecutionAdapter(ABC):
    """Contract shared by SimulatedExchange and Mt5Adapter.

    submit() returns a synchronous acknowledgement; actual fills arrive
    as canonical events via on_event(callback).
    REJECTED means the venue definitively did not accept or fill the order.
    If the outcome is uncertain, raise an exception for the runtime to handle.
    """

    @abstractmethod
    def submit(self, plan: ExecutionPlan) -> SubmissionAck:
        """Submit an order plan to the venue."""
        raise NotImplementedError

    @abstractmethod
    def on_event(self, callback: Callable[[DomainEvent], None]) -> None:
        """Register the kernel's callback for execution events."""
        raise NotImplementedError

    @abstractmethod
    def feed_bar(self, event: DomainEvent) -> None:
        """Push market data into the venue (sim consumes bars; MT5 ignores)."""
        raise NotImplementedError
