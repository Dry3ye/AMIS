"""Versioned dataset specification: the contract every bar of a dataset obeys.

A dataset is only usable for research once its instrument identity, quote
currency, economics, price basis, timezone and timestamp convention are
recorded. The spec is written atomically with the bars (see
``ImportService``) and is replayed into every run manifest (ADR-009).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from atos.domain.research_instruments import SUPPORTED_QUOTE_CURRENCY, research_instrument
from atos.errors import ValidationError

# Bumped whenever the meaning of a spec field changes; persisted with every
# dataset so an old run can be re-read with the rules it was created under.
DATASET_SPEC_VERSION = 1

TIMESTAMP_CONVENTIONS = frozenset({"naive_utc", "offset_required"})
PRICE_BASES = frozenset({"mid", "bid", "ask", "last"})


@dataclass(frozen=True)
class DatasetSpec:
    """Resolved identity + economics for one imported dataset."""

    dataset_id: str
    instrument_id: str
    provider_symbol: str
    venue: str
    product_type: str
    quote_currency: str
    multiplier: float
    tick_size: float
    quantity_step: float
    minimum_quantity: float
    price_basis: str
    timezone: str
    timestamp_convention: str
    timeframe: str
    source: str
    source_checksum: str
    source_name: str
    spec_version: int = DATASET_SPEC_VERSION
    # Provenance origin, mirrored from domain/provenance.py so a dataset's row
    # states its own trust level. '' (empty) means "not yet classified" for
    # legacy rows written before the field existed; every new import sets it.
    origin: str = ""

    def __post_init__(self) -> None:
        # The id is assigned at commit time; a preview resolves the rest of the
        # spec (instrument, economics, checksum) before it knows the id.
        if self.dataset_id.strip() and not self.dataset_id.strip() == self.dataset_id:
            raise ValidationError("dataset_id must not contain surrounding whitespace")
        if self.price_basis not in PRICE_BASES:
            raise ValidationError(f"price_basis must be one of {sorted(PRICE_BASES)}")
        if self.timestamp_convention not in TIMESTAMP_CONVENTIONS:
            raise ValidationError(
                f"timestamp_convention must be one of {sorted(TIMESTAMP_CONVENTIONS)}"
            )
        if self.origin and self.origin not in ("synthetic", "imported", "verified"):
            raise ValidationError(
                f"origin must be synthetic, imported or verified (got '{self.origin}')"
            )
        if self.quote_currency != SUPPORTED_QUOTE_CURRENCY:
            raise ValidationError(
                "v1 research supports USD-quoted instruments only; "
                f"'{self.quote_currency}' requires an explicit currency conversion"
            )
        for name in ("multiplier", "tick_size", "quantity_step", "minimum_quantity"):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or value <= 0:
                raise ValidationError(f"{name} must be a positive number")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_spec(
    *,
    dataset_id: str,
    instrument_id: str,
    provider_symbol: str | None,
    source: str,
    source_checksum: str,
    source_name: str,
    timeframe: str,
    price_basis: str = "mid",
    timezone: str = "UTC",
    timestamp_convention: str = "naive_utc",
    minimum_quantity: float | None = None,
    origin: str = "imported",
) -> DatasetSpec:
    """Build a spec from the canonical research instrument catalogue."""
    spec = research_instrument(instrument_id)
    return DatasetSpec(
        dataset_id=dataset_id,
        instrument_id=spec.canonical_id,
        provider_symbol=provider_symbol or spec.canonical_id,
        venue=spec.venue,
        product_type=spec.product_type,
        quote_currency=spec.quote_currency,
        multiplier=spec.multiplier,
        tick_size=spec.tick_size,
        quantity_step=spec.quantity_step,
        minimum_quantity=minimum_quantity if minimum_quantity is not None else spec.quantity_step,
        price_basis=price_basis,
        timezone=timezone,
        timestamp_convention=timestamp_convention,
        origin=origin,
        timeframe=timeframe,
        source=source,
        source_checksum=source_checksum,
        source_name=source_name,
    )


__all__ = ["DATASET_SPEC_VERSION", "DatasetSpec", "build_spec"]
