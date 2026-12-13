"""Explicit research cost model and per-fill pricing (ADR-009 §2, §5).

Costs are applied per fill and are attributed per category, so the report can
show a breakdown instead of one opaque number:

- ``spread``: half-spread crossing cost, always adverse, in price units.
- ``slippage``: additional adverse movement, in price units or basis points.
- ``fees``: absolute USD per fill.

``fill_price`` returns the executed price and the *per-unit* price costs that
produced it. The caller multiplies by quantity × multiplier for USD amounts, so
a fill's cost is never counted twice or in the wrong units.
"""

from __future__ import annotations

from dataclasses import dataclass

from atos.errors import ValidationError

SLIPPAGE_MODES = frozenset({"price", "bps"})


@dataclass(frozen=True)
class ResearchCosts:
    """Cost configuration for one run (all values non-negative)."""

    spread_price: float = 0.0
    slippage_price: float = 0.0
    slippage_bps: float = 0.0
    fee_per_fill_usd: float = 0.0

    def __post_init__(self) -> None:
        for name in ("spread_price", "slippage_price", "slippage_bps", "fee_per_fill_usd"):
            value = getattr(self, name)
            if value < 0:
                raise ValidationError(f"{name} must not be negative")
        if self.slippage_price and self.slippage_bps:
            raise ValidationError("configure slippage in price units or bps, not both")

    def half_spread(self) -> float:
        """Half the quoted spread, the adverse crossing cost per unit."""
        return self.spread_price / 2.0

    def slip_per_unit(self, price: float) -> float:
        """Adverse slippage in price units for a reference price."""
        return self.slippage_price + price * self.slippage_bps / 10_000.0

    def as_dict(self) -> dict[str, float]:
        return {
            "spread_price": self.spread_price,
            "slippage_price": self.slippage_price,
            "slippage_bps": self.slippage_bps,
            "fee_per_fill_usd": self.fee_per_fill_usd,
        }


@dataclass(frozen=True)
class FillPrice:
    """Executed price plus the per-unit price costs it contains."""

    price: float
    spread_per_unit: float
    slippage_per_unit: float
    fee_usd: float

    @property
    def adverse_per_unit(self) -> float:
        return self.spread_per_unit + self.slippage_per_unit


def fill_price(
    *,
    side: str,
    reference: float,
    costs: ResearchCosts,
    multiplier: float,
    quantity: float,
    reference_is_bid_ask_mid: bool = True,
) -> FillPrice:
    """Price one fill adversely for a buy or sell and attribute its costs.

    ``reference`` is the mid price the bar data represents. When the dataset is
    already a bid/ask/last series, the caller passes
    ``reference_is_bid_ask_mid=False`` and the spread is not applied again,
    which prevents double-charging a quote-basis dataset.

    ``multiplier`` and ``quantity`` are validated here so a misconfigured call
    fails loudly; the executed price itself is per-unit and the caller scales it.
    """
    if side not in ("buy", "sell"):
        raise ValidationError(f"unsupported side '{side}'")
    if quantity <= 0 or multiplier <= 0:
        raise ValidationError("quantity and multiplier must be positive")
    half_spread = costs.half_spread() if reference_is_bid_ask_mid else 0.0
    slippage = costs.slip_per_unit(reference)
    adverse = half_spread + slippage
    price = reference + adverse if side == "buy" else reference - adverse
    return FillPrice(
        price=price,
        spread_per_unit=half_spread,
        slippage_per_unit=slippage,
        # USD cost of this fill's spread and slippage, for reporting.
        fee_usd=costs.fee_per_fill_usd,
    )


__all__ = ["FillPrice", "ResearchCosts", "SLIPPAGE_MODES", "fill_price"]
