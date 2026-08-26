"""Canonical event base model per ADR-006."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from pydantic import BaseModel, Field


class DomainEvent(BaseModel):
    """Base for all canonical domain events.

    Every event is immutable, typed, versioned, and self-describing.
    """

    event_id: str = Field(default_factory=lambda: f"evt.{uuid4().hex[:12]}")
    event_type: str
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    aggregate_id: str
    version: int = 1
    payload: dict = Field(default_factory=dict)