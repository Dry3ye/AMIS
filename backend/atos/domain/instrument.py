"""Instrument domain entity with lifecycle."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4


class InstrumentStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    DELISTED = "delisted"


@dataclass(frozen=True)
class Instrument:
    """A tradable instrument.

    Immutable: lifecycle transitions produce a new version.
    """

    symbol: str
    asset_class: str
    quote_ccy: str
    base_ccy: str
    venue: str
    status: InstrumentStatus = InstrumentStatus.ACTIVE
    version: int = 1
    instrument_id: str = field(default_factory=lambda: str(uuid4()))
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.symbol or not self.venue:
            raise ValueError("symbol and venue are required")

    def transition(self, status: InstrumentStatus) -> "Instrument":
        """Produce a new version of the instrument with a new status."""
        return Instrument(
            symbol=self.symbol,
            asset_class=self.asset_class,
            quote_ccy=self.quote_ccy,
            base_ccy=self.base_ccy,
            venue=self.venue,
            status=status,
            version=self.version + 1,
            instrument_id=self.instrument_id,
            metadata={**self.metadata, "previous_status": self.status.value},
        )