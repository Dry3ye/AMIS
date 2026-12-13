"""Typed configuration for ``strat.session.m5`` (single instrument, M5 only).

Every threshold is declared here with its baseline default and validated before
a run starts. ``manifest()`` returns the exact configuration a run used so a
report can be reproduced without reading code.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from atos.errors import ValidationError

MODELS = ("opening_break", "trend_pullback", "sweep_reclaim")
AUTO_PRIORITY = ("opening_break", "trend_pullback", "sweep_reclaim")
TARGET_UNITS = ("1.0", "1.5", "2.0", "2.5")
ATR_SMOOTHINGS = ("wilder", "simple")
TIMEFRAME = "5m"


@dataclass(frozen=True)
class SessionConfig:
    """Configuration for one session-model research run."""

    # --- universe / data quality -------------------------------------
    instrument_id: str = "XAUUSD"
    timeframe: str = TIMEFRAME
    min_training_trades: int = 30
    default_target_r: float = 1.5

    # --- shared context ----------------------------------------------
    warmup_bars: int = 60
    atr_period: int = 14
    atr_smoothing: str = "wilder"
    range_lookback: int = 48
    extreme_lookback: int = 12
    efficiency_lookback: int = 12
    ema_fast: int = 20
    ema_slow: int = 50

    # --- model selection ---------------------------------------------
    models: tuple[str, ...] = MODELS
    auto: bool = True

    # --- opening break -----------------------------------------------
    opening_break_window: tuple[int, int] = (4, 15)
    opening_break_buffer_atr: float = 0.05
    opening_break_body_atr: float = 0.65
    opening_break_max_span_atr: float = 2.5

    # --- trend pullback ----------------------------------------------
    trend_efficiency_min: float = 0.30
    trend_ema_separation_atr: float = 0.25
    trend_body_atr: float = 0.25
    trend_touch_tolerance_atr: float = 0.0

    # --- sweep reclaim -----------------------------------------------
    sweep_efficiency_max: float = 0.30
    sweep_pierce_atr: float = 0.05
    sweep_max_span_atr: float = 2.5

    # --- stop placement ----------------------------------------------
    stop_buffer_atr: float = 0.15
    stop_floor_atr: float = 0.70
    stop_max_atr: float = 2.5

    # --- reward / reservation ----------------------------------------
    target_r: float = 1.5
    reservation_bars: int = 12

    # --- compatibility-only Pine filters -----------------------------
    cost_filter: bool = False
    enforce_reservation: bool = False

    def __post_init__(self) -> None:
        # A config rebuilt from persisted JSON arrives with lists; normalise to
        # tuples so hashing/equality and the manifest stay consistent.
        object.__setattr__(self, "models", tuple(self.models))
        object.__setattr__(self, "opening_break_window", tuple(self.opening_break_window))
        if not self.instrument_id.strip():
            raise ValidationError("instrument_id is required")
        if self.timeframe != TIMEFRAME:
            raise ValidationError("strat.session.m5 requires a 5m dataset")
        if self.warmup_bars < max(self.atr_period, self.range_lookback, self.ema_slow, 1):
            raise ValidationError("warmup_bars must cover the configured indicators")
        if len(self.models) == 0 or any(model not in MODELS for model in self.models):
            raise ValidationError(f"models must be a non-empty subset of {MODELS}")
        if self.auto and not self.models:
            raise ValidationError("auto mode requires at least one model")
        start, end = self.opening_break_window
        if not (1 <= start < end):
            raise ValidationError("opening_break_window must be 1 <= start < end")
        if self.atr_smoothing not in ATR_SMOOTHINGS:
            raise ValidationError(f"atr_smoothing must be one of {ATR_SMOOTHINGS}")
        if self.target_r <= 0:
            raise ValidationError("target_r must be positive")
        if self.default_target_r <= 0:
            raise ValidationError("default_target_r must be positive")
        for name in (
            "opening_break_buffer_atr",
            "opening_break_body_atr",
            "opening_break_max_span_atr",
            "trend_ema_separation_atr",
            "trend_body_atr",
            "sweep_pierce_atr",
            "sweep_max_span_atr",
            "stop_buffer_atr",
            "stop_floor_atr",
            "stop_max_atr",
        ):
            if getattr(self, name) < 0:
                raise ValidationError(f"{name} must not be negative")
        if self.stop_floor_atr > self.stop_max_atr:
            raise ValidationError("stop_floor_atr must not exceed stop_max_atr")
        if not (0.0 <= self.trend_efficiency_min <= 1.0):
            raise ValidationError("trend_efficiency_min must be within [0, 1]")
        if not (0.0 <= self.sweep_efficiency_max <= 1.0):
            raise ValidationError("sweep_efficiency_max must be within [0, 1]")

    # --- serialisation -------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["models"] = list(self.models)
        data["opening_break_window"] = list(self.opening_break_window)
        return data

    def manifest(self) -> dict[str, Any]:
        """The persisted description of this configuration for a run."""
        return {
            "strategy": "strat.session.m5",
            "version": "1.0.0",
            "timeframe": self.timeframe,
            "instrument_id": self.instrument_id,
            "config": self.to_dict(),
            "auto_priority": list(AUTO_PRIORITY),
            "sessions": ["London", "NewYork"],
        }


def default_config(**overrides: Any) -> SessionConfig:
    """Baseline configuration with explicit overrides (used by CLI/API/tests)."""
    return SessionConfig(**overrides)


__all__ = [
    "ATR_SMOOTHINGS",
    "AUTO_PRIORITY",
    "MODELS",
    "SessionConfig",
    "TARGET_UNITS",
    "TIMEFRAME",
    "default_config",
]
