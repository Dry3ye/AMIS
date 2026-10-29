"""Intent domain entity — strategy desire before risk admission."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any
from uuid import uuid4


class IntentSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class IntentStatus(str, Enum):
    CREATED = "created"
    ADMITTED = "admitted"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Intent:
    """A strategy module's desired trade action.

    Carries explainability metadata for journals and AI trade review.
    Risk admission and execution planning convert the Intent into an
    Order (venue-facing artifact) — the Intent itself never reaches a broker.
    """

    side: IntentSide
    instrument_symbol: str
    hypothesis_id: str
    strategy: str
    qty_rule: str = "risk_1pct"
    notional_usd: float = 1.0
    stop: float | None = None
    target: float | None = None
    rationale: str = ""
    intent_id: str = field(default_factory=lambda: f"int.{uuid4().hex[:8]}")
    status: IntentStatus = IntentStatus.CREATED
    metadata: dict[str, Any] = field(default_factory=dict)

    def with_id(self, intent_id: str) -> Intent:
        """Return a copy carrying a caller-assigned identity (run-scoped)."""
        return replace(self, intent_id=intent_id)
