"""Unit tests for the shared M5 indicator helpers used by every session model.

Each helper is a pure function of the values passed in; these tests pin the
hand-computed values so a refactor cannot quietly change a threshold basis.
"""

from __future__ import annotations

import math

import pytest
from atos.strat.session.indicators import (
    atr,
    efficiency_ratio,
    ema,
    ema_series,
    is_finite,
    midpoint,
    rolling_extreme,
    true_range,
)

# ---------------------------------------------------------------------------
# true range / ATR
# ---------------------------------------------------------------------------


def test_true_range_uses_previous_close_when_it_dominates() -> None:
    # high-low = 2, but gap from 100 to 103 means the true range is 5.
    assert true_range(high=105, low=103, previous_close=100) == pytest.approx(5.0)
    # No gap: high-low wins.
    assert true_range(high=105, low=103, previous_close=104) == pytest.approx(2.0)
    # No previous close (first bar): high-low.
    assert true_range(high=105, low=103, previous_close=None) == pytest.approx(2.0)


def test_atr_wilder_matches_hand_computation() -> None:
    # Fifteen bars so the first ATR(14) is exactly the simple mean of the first
    # fourteen true ranges, then one Wilder step.
    highs = [10.0 + index for index in range(15)]
    lows = [8.0 + index for index in range(15)]
    closes = [9.0 + index for index in range(15)]
    value = atr(highs, lows, closes, period=14)
    assert value is not None
    # true ranges: first bar 2.0, then 2.0 each (no gaps) -> mean 2.0; Wilder
    # smoothing of a constant series stays constant.
    assert value == pytest.approx(2.0)


def test_atr_simple_smoothing_matches_rolling_mean() -> None:
    highs = [10.0, 12.0, 14.0, 16.0, 18.0]
    lows = [8.0, 10.0, 12.0, 14.0, 16.0]
    closes = [9.0, 11.0, 13.0, 15.0, 17.0]
    # True ranges: 2.0 (first bar), then 3.0 each (the prior close always sits a
    # point below the new low). The last three are all 3.0.
    value = atr(highs, lows, closes, period=3, smoothing="simple")
    assert value == pytest.approx(3.0)


def test_atr_returns_none_when_history_is_short() -> None:
    assert atr([1.0, 2.0], [0.5, 1.0], [0.8, 1.5], period=14) is None


def test_atr_rejects_unknown_smoothing() -> None:
    with pytest.raises(ValueError):
        atr([1.0] * 20, [0.5] * 20, [0.8] * 20, period=14, smoothing="exponential")


# ---------------------------------------------------------------------------
# EMA
# ---------------------------------------------------------------------------


def test_ema_series_is_none_before_the_period_is_full() -> None:
    series = ema_series([1.0, 2.0, 3.0, 4.0, 5.0], period=3)
    assert series[:2] == [None, None]
    assert series[2] == pytest.approx(2.0)  # simple seed of the first three
    alpha = 2 / (3 + 1)
    assert series[3] == pytest.approx(2.0 + alpha * (4.0 - 2.0))
    assert series[4] == pytest.approx(series[3] + alpha * (5.0 - series[3]))


def test_ema_matches_last_value_of_the_series() -> None:
    values = [float(index) for index in range(10)]
    assert ema(values, 5) == ema_series(values, 5)[-1]


def test_ema_returns_none_with_too_little_history() -> None:
    assert ema([1.0, 2.0], 20) is None


# ---------------------------------------------------------------------------
# efficiency ratio / rolling extremes
# ---------------------------------------------------------------------------


def test_efficiency_ratio_is_one_for_a_perfect_trend() -> None:
    closes = [100.0 + index for index in range(13)]
    # net move 12, path length 12 -> 1.0
    assert efficiency_ratio(closes, 12) == pytest.approx(1.0)


def test_efficiency_ratio_rejects_a_flat_market() -> None:
    assert efficiency_ratio([100.0] * 13, 12) is None


def test_efficiency_ratio_measures_path_length() -> None:
    # Net move of 1 but a zig-zag path length of 12.
    closes = [
        100.0,
        101.0,
        100.0,
        101.0,
        100.0,
        101.0,
        100.0,
        101.0,
        100.0,
        101.0,
        100.0,
        101.0,
        101.0,
    ]
    value = efficiency_ratio(closes, 12)
    assert value is not None
    assert 0.0 < value < 1.0


def test_rolling_extreme_respects_kind() -> None:
    values = [1.0, 5.0, 3.0, 9.0, 2.0]
    assert rolling_extreme(values, 3, kind="high") == 9.0
    # The window is the last three values: 3, 9, 2.
    assert rolling_extreme(values, 3, kind="low") == 2.0
    with pytest.raises(ValueError):
        rolling_extreme(values, 3, kind="median")


def test_rolling_extreme_returns_none_for_short_history() -> None:
    assert rolling_extreme([1.0, 2.0], 5, kind="high") is None


def test_midpoint_and_is_finite_helpers() -> None:
    assert midpoint(10.0, 20.0) == pytest.approx(15.0)
    assert is_finite(1.0)
    assert not is_finite(None)
    assert not is_finite(math.inf)
    assert not is_finite(math.nan)
