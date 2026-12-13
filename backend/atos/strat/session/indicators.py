"""Pure indicator math for the five-minute session models.

Every function reads only its inputs and returns a value or ``None`` while the
indicator is still warming up. There is no hidden state, no wall clock and no
rounding to any price tick: the Strategy layer decides what a valid value is.

Differences from the Pine reference are documented in
``Research/Quant-Process/Session-Model-Pine-Differences.md``; this module never
claims parity it has not verified.
"""

from __future__ import annotations

import math
from collections.abc import Sequence


def true_range(high: float, low: float, previous_close: float | None) -> float:
    """Wilder true range for one bar."""
    if previous_close is None:
        return high - low
    return max(high - low, abs(high - previous_close), abs(low - previous_close))


def atr(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 14,
    *,
    smoothing: str = "wilder",
) -> float | None:
    """Average true range over the last ``period`` completed bars.

    ``smoothing="wilder"`` applies Wilder's recursive average to the first
    ``period`` true ranges (seeded with the simple mean); ``"simple"`` returns the
    plain mean so a comparison run can quantify the difference. Returns ``None``
    until ``period`` bars are available.
    """
    if period < 1:
        raise ValueError("ATR period must be at least 1")
    count = len(closes)
    if count != len(highs) or count != len(lows):
        raise ValueError("highs, lows and closes must be the same length")
    if count < period:
        return None
    ranges = [true_range(highs[i], lows[i], closes[i - 1] if i else None) for i in range(count)]
    window = ranges[:period]
    seed = sum(window) / period
    if smoothing == "simple":
        return sum(ranges[count - period :]) / period
    if smoothing != "wilder":
        raise ValueError(f"unsupported ATR smoothing '{smoothing}'")
    value = seed
    for rng in ranges[period:]:
        value = (value * (period - 1) + rng) / period
    return value


def ema(values: Sequence[float], period: int) -> float | None:
    """Exponential moving average seeded with the simple mean of the first period."""
    if period < 1:
        raise ValueError("EMA period must be at least 1")
    if len(values) < period:
        return None
    multiplier = 2.0 / (period + 1.0)
    value = sum(values[:period]) / period
    for price in values[period:]:
        value = (price - value) * multiplier + value
    return value


def ema_series(values: Sequence[float], period: int) -> list[float | None]:
    """EMA for every index (``None`` until the warm-up completes)."""
    out: list[float | None] = [None] * len(values)
    if period < 1:
        raise ValueError("EMA period must be at least 1")
    if len(values) < period:
        return out
    multiplier = 2.0 / (period + 1.0)
    value = sum(values[:period]) / period
    out[period - 1] = value
    for index in range(period, len(values)):
        value = (values[index] - value) * multiplier + value
        out[index] = value
    return out


def efficiency_ratio(closes: Sequence[float], period: int = 12) -> float | None:
    """Kaufman efficiency ratio: |net displacement| ÷ summed absolute movement.

    Returns ``None`` until ``period + 1`` closes exist. A perfectly flat window
    has zero movement and therefore no defined ratio (``None``, not 1.0).
    """
    if period < 1:
        raise ValueError("efficiency period must be at least 1")
    if len(closes) < period + 1:
        return None
    window = list(closes[-(period + 1) :])
    displacement = abs(window[-1] - window[0])
    movement = sum(abs(window[i] - window[i - 1]) for i in range(1, len(window)))
    if movement == 0:
        return None
    return displacement / movement


def rolling_extreme(values: Sequence[float], period: int, *, kind: str) -> float | None:
    """Highest high or lowest low over the last ``period`` values."""
    if period < 1:
        raise ValueError("period must be at least 1")
    if kind not in ("high", "low"):
        raise ValueError(f"unsupported extreme kind '{kind}'")
    if len(values) < period:
        return None
    window = values[-period:]
    return max(window) if kind == "high" else min(window)


def midpoint(high: float, low: float) -> float:
    """Arithmetic midpoint of a range."""
    return (high + low) / 2.0


def is_finite(value: float | None) -> bool:
    return value is not None and math.isfinite(value)


__all__ = [
    "atr",
    "efficiency_ratio",
    "ema",
    "ema_series",
    "is_finite",
    "midpoint",
    "rolling_extreme",
    "true_range",
]
