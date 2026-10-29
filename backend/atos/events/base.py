"""Canonical event base model per ADR-006."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class DomainEvent(BaseModel):
    """Base for all canonical domain events.

    Every event is immutable, typed, versioned, and self-describing.

    ``event_id`` and ``occurred_at`` default to wall-clock/UUID values for
    ad-hoc events. A ``Runtime`` overrides both when persisting, using the
    injected ``Clock`` and the run-scoped sequence, so a recorded run is
    reproducible byte-for-byte.
    """

    event_id: str = Field(default_factory=lambda: f"evt.{uuid4().hex[:12]}")
    event_type: str
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    aggregate_id: str
    version: int = 1
    payload: dict[str, Any] = Field(default_factory=dict)

    def stamped(self, *, event_id: str, occurred_at: datetime) -> DomainEvent:
        """Return a copy carrying deterministic identity and time."""
        return self.model_copy(update={"event_id": event_id, "occurred_at": occurred_at})
