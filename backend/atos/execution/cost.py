"""P0 cost model for the simulated exchange.

Per Engine-Research-Replay-Backtest §4:
conservative IOC with spread + slippage + commission.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CostModel:
    """Deterministic cost model for simulated fills.

    All values in bps (basis points) or per-unit absolute.
    """

    spread_bps: float = 5.0
    slippage_bps: float = 2.0
    commission_per_unit: float = 0.0

    def apply(self, price: float, quantity: float, is_buy: bool) -> float:
        """Return the effective fill price after costs."""
        spread_impact = price * self.spread_bps / 10_000 / 2
        slippage_impact = price * self.slippage_bps / 10_000
        if is_buy:
            return price + spread_impact + slippage_impact
        return price - spread_impact - slippage_impact

    def total_cost_per_unit(self, price: float) -> float:
        """Total transaction cost per unit (for metrics)."""
        spread_impact = price * self.spread_bps / 10_000
        slippage_impact = price * self.slippage_bps / 10_000
        return spread_impact + slippage_impact + self.commission_per_unit
