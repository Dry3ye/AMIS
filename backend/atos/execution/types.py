"""Execution adapter contract types (shared by sim + MT5 adapters)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class OrderStatus(str, Enum):
    SUBMITTED = "submitted"
    FILLED = "filled"
    REJECTED = "rejected"


class VenueError(str, Enum):
    UNREACHABLE = "venue.unreachable"
    ORDER_REJECTED = "venue.order_rejected"
    PARTIAL_FILL = "venue.partial_fill"


@dataclass(frozen=True)
class SubmissionAck:
    """Adapter acknowledgement of a submitted order plan."""

    plan_id: str
    ack_id: str
    status: OrderStatus = OrderStatus.SUBMITTED
    venue_error: VenueError | None = None
