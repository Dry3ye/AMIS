"""PairsConfig: deterministic module configuration."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PairsConfig:
    """StatArb pairs module configuration (all deterministic, pre-declared)."""

    pairs: list[tuple[str, str]] = field(default_factory=lambda: [("XAUUSD", "XAGUSD")])
    beta_mode: str = "fixed"  # "fixed" | "ols"
    lookback: int = 100
    z_entry: float = 2.0
    z_exit: float = 0.5
    z_kill: float = 6.0
    qty_rule: str = "fixed_100"
    notional_usd: float = 100.0
    hypothesis_id: str = "hyp.statarb.xau_xag.v1"