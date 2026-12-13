"""Canonical research instruments for the five-minute session workflow.

Every instrument carries the contract economics the simulator needs: quote
currency, multiplier, tick size, quantity step/minimum and a price basis. Index
CFDs are modelled as *cash* products quoted in USD with a 1.0 multiplier; index
futures (ES/NQ/YM) are a separate product and must not be merged into the same
canonical id (see the handoff brief, "After first use" item 1).
"""

from __future__ import annotations

from dataclasses import replace

from atos.connectivity.models import InstrumentMapping, InstrumentSpec
from atos.errors import ValidationError

# The single quote currency the v1 research workflow supports. Rejecting other
# currencies up front avoids silently mixing units in P&L and risk.
SUPPORTED_QUOTE_CURRENCY = "USD"

_RESEARCH_INSTRUMENTS: dict[str, InstrumentSpec] = {
    "XAUUSD": InstrumentSpec(
        canonical_id="XAUUSD",
        product_type="metal_spot_cfd",
        venue="OTC",
        base_currency="XAU",
        quote_currency="USD",
        tick_size=0.01,
        quantity_step=0.01,
        multiplier=1.0,
        session="24x5",
    ),
    "US30": InstrumentSpec(
        canonical_id="US30",
        product_type="index_cfd_cash",
        venue="OTC",
        base_currency="USD",
        quote_currency="USD",
        tick_size=1.0,
        quantity_step=0.01,
        multiplier=1.0,
        session="24x5",
    ),
    "US100": InstrumentSpec(
        canonical_id="US100",
        product_type="index_cfd_cash",
        venue="OTC",
        base_currency="USD",
        quote_currency="USD",
        tick_size=0.25,
        quantity_step=0.01,
        multiplier=1.0,
        session="24x5",
    ),
}

MINIMUM_QUANTITY: dict[str, float] = {"XAUUSD": 0.01, "US30": 0.01, "US100": 0.01}


def research_instrument(instrument_id: str) -> InstrumentSpec:
    """Return the canonical spec for a research instrument id (case-sensitive)."""
    try:
        return _RESEARCH_INSTRUMENTS[instrument_id]
    except KeyError as exc:
        raise ValidationError(
            f"unsupported research instrument '{instrument_id}'; "
            f"expected one of {', '.join(sorted(_RESEARCH_INSTRUMENTS))}"
        ) from exc


def research_instruments() -> dict[str, InstrumentSpec]:
    """All instruments supported by the session workflow (defensive copy)."""
    return {key: replace(spec) for key, spec in _RESEARCH_INSTRUMENTS.items()}


def research_mapping(
    instrument_id: str, *, provider: str = "csv", provider_symbol: str | None = None
) -> InstrumentMapping:
    """Exact provider mapping for a research instrument."""
    spec = research_instrument(instrument_id)
    return InstrumentMapping(
        instrument=spec, provider=provider, provider_symbol=provider_symbol or instrument_id
    )


def minimum_quantity(instrument_id: str) -> float:
    """Minimum tradable quantity for a research instrument."""
    research_instrument(instrument_id)
    return MINIMUM_QUANTITY[instrument_id]


__all__ = [
    "SUPPORTED_QUOTE_CURRENCY",
    "minimum_quantity",
    "research_instrument",
    "research_instruments",
    "research_mapping",
]
