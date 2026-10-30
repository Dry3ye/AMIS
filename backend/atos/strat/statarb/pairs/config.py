"""PairsConfig: deterministic module configuration."""

from __future__ import annotations

from dataclasses import dataclass, field

from atos.errors import ValidationError

BETA_MODES = ("fixed", "ols")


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

    def __post_init__(self) -> None:
        """Reject configurations that would silently produce nonsense."""
        if not self.pairs:
            raise ValidationError("pairs must not be empty")
        if self.beta_mode not in BETA_MODES:
            raise ValidationError(f"beta_mode must be one of {BETA_MODES}")
        if self.lookback < 2:
            raise ValidationError("lookback must be >= 2")
        if self.z_entry <= 0:
            raise ValidationError("z_entry must be > 0")
        if self.z_exit < 0:
            raise ValidationError("z_exit must be >= 0")
        if self.z_kill <= self.z_entry:
            raise ValidationError("z_kill must be greater than z_entry")
        if self.notional_usd <= 0:
            raise ValidationError("notional_usd must be > 0")
