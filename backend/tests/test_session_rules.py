"""Configuration and rule tests for ``strat.session.m5``.

The rules are pure functions over :class:`ModelContext`; these tests build the
smallest context that exercises each documented threshold and assert both the
accept and the reject side, so a changed default shows up here.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from atos.domain.sessions import DEFAULT_SESSIONS
from atos.errors import ValidationError
from atos.strat.session.config import (
    AUTO_PRIORITY,
    MODELS,
    SessionConfig,
    default_config,
)
from atos.strat.session.indicators import ema
from atos.strat.session.rules import (
    RULE_FUNCTIONS,
    BarView,
    ModelContext,
    opening_break,
    sweep_reclaim,
    trend_pullback,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def test_default_config_matches_the_documented_baseline() -> None:
    config = default_config()
    assert config.timeframe == "5m"
    assert config.warmup_bars == 60
    assert config.atr_period == 14
    assert config.range_lookback == 48
    assert config.extreme_lookback == 12
    assert config.efficiency_lookback == 12
    assert (config.ema_fast, config.ema_slow) == (20, 50)
    assert config.opening_break_window == (4, 15)
    assert config.opening_break_buffer_atr == pytest.approx(0.05)
    assert config.opening_break_body_atr == pytest.approx(0.65)
    assert config.opening_break_max_span_atr == pytest.approx(2.5)
    assert config.trend_efficiency_min == pytest.approx(0.30)
    assert config.trend_ema_separation_atr == pytest.approx(0.25)
    assert config.trend_body_atr == pytest.approx(0.25)
    assert config.sweep_efficiency_max == pytest.approx(0.30)
    assert config.sweep_pierce_atr == pytest.approx(0.05)
    assert config.sweep_max_span_atr == pytest.approx(2.5)
    assert config.stop_buffer_atr == pytest.approx(0.15)
    assert config.stop_floor_atr == pytest.approx(0.70)
    assert config.stop_max_atr == pytest.approx(2.5)
    assert config.target_r == pytest.approx(1.5)
    assert config.default_target_r == pytest.approx(1.5)


def test_auto_priority_is_breakout_then_pullback_then_sweep() -> None:
    assert AUTO_PRIORITY == ("opening_break", "trend_pullback", "sweep_reclaim")
    assert set(AUTO_PRIORITY) == set(MODELS)


def test_manifest_describes_the_strategy_and_configuration() -> None:
    manifest = default_config().manifest()
    assert manifest["strategy"] == "strat.session.m5"
    assert manifest["version"] == "1.0.0"
    assert manifest["timeframe"] == "5m"
    assert manifest["config"]["stop_floor_atr"] == pytest.approx(0.70)
    assert manifest["sessions"] == ["London", "NewYork"]
    assert manifest["auto_priority"] == list(AUTO_PRIORITY)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"instrument_id": "  "}, "instrument_id"),
        ({"timeframe": "15m"}, "5m dataset"),
        ({"warmup_bars": 10}, "warmup_bars"),
        ({"models": ()}, "non-empty subset"),
        ({"models": ("nope",)}, "non-empty subset"),
        ({"opening_break_window": (15, 4)}, "opening_break_window"),
        ({"atr_smoothing": "kalman"}, "atr_smoothing"),
        ({"target_r": 0.0}, "target_r must be positive"),
        ({"default_target_r": -1.0}, "default_target_r"),
        ({"stop_buffer_atr": -0.1}, "must not be negative"),
        ({"stop_floor_atr": 3.0, "stop_max_atr": 2.5}, "must not exceed"),
        ({"trend_efficiency_min": 1.5}, "within \\[0, 1\\]"),
        ({"sweep_efficiency_max": -0.2}, "within \\[0, 1\\]"),
    ],
)
def test_config_rejects_invalid_overrides(overrides: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        SessionConfig(**overrides)


def test_config_round_trips_through_to_dict() -> None:
    config = default_config(models=("sweep_reclaim",), auto=False)
    data = config.to_dict()
    assert data["models"] == ["sweep_reclaim"]
    assert data["opening_break_window"] == [4, 15]
    assert SessionConfig(**data) == config


# ---------------------------------------------------------------------------
# Context helpers
# ---------------------------------------------------------------------------


def _context(
    bars: list[tuple[float, float, float, float]],
    *,
    history_closes: list[float] | None = None,
    history_highs: list[float] | None = None,
    history_lows: list[float] | None = None,
    session_index: int | None = None,
) -> ModelContext:
    views = tuple(
        BarView(open_, high, low, close, position)
        for position, (open_, high, low, close) in enumerate(bars)
    )
    closes = history_closes or [bar[3] for bar in bars]
    highs = history_highs or [bar[1] for bar in bars]
    lows = history_lows or [bar[2] for bar in bars]
    return ModelContext(
        bars=views,
        history_closes=tuple(closes),
        history_highs=tuple(highs),
        history_lows=tuple(lows),
        session_index=len(views) - 1 if session_index is None else session_index,
    )


def _flat_history(count: int, level: float = 100.0, spread: float = 1.0) -> list[float]:
    return [level + (spread / 2 if index % 2 else -spread / 2) for index in range(count)]


# ---------------------------------------------------------------------------
# BarView
# ---------------------------------------------------------------------------


def test_bar_view_derived_measures() -> None:
    bar = BarView(open=100.0, high=103.0, low=99.0, close=102.0, index_in_session=3)
    assert bar.body == pytest.approx(2.0)
    assert bar.span == pytest.approx(4.0)
    assert bar.bullish
    assert not bar.bearish

    bearish = BarView(open=102.0, high=103.0, low=99.0, close=100.0, index_in_session=3)
    assert bearish.bearish
    assert not bearish.bullish


# ---------------------------------------------------------------------------
# Opening break
# ---------------------------------------------------------------------------


def _opening_break_context(
    *, close: float, prior_close: float, body: float, span: float
) -> tuple[ModelContext, float]:
    """Session bars 1–3 inside the range, then a breakout bar at index 4."""
    open_ = close - body
    high = max(close, open_) + (span - body) / 2
    low = min(close, open_) - (span - body) / 2
    bars = [(100.0, 100.2, 99.8, 100.0)] * 3 + [(open_, high, low, close)]
    if prior_close != 100.0:
        bars[2] = (prior_close, prior_close + 0.2, prior_close - 0.2, prior_close)
    # 80 completed bars so warm-up (60) and the 48-bar range are satisfied. The
    # 48-bar window is 99..101, so the breakout bar clears 101 by `close`.
    return _context(
        bars,
        history_closes=[100.0] * 80,
        history_highs=[101.0] * 80,
        history_lows=[99.0] * 80,
        session_index=3,
    ), prior_close


def test_opening_break_accepts_a_strong_breakout() -> None:
    ctx, _ = _opening_break_context(close=103.0, prior_close=100.0, body=3.0, span=4.0)
    candidate = opening_break(ctx, default_config())
    assert candidate is not None
    assert candidate.model == "opening_break"
    assert candidate.side == "long"
    assert candidate.stop_anchor == pytest.approx(101.0)


def test_opening_break_rejects_a_weak_body() -> None:
    ctx, _ = _opening_break_context(close=101.4, prior_close=100.0, body=0.2, span=1.0)
    assert opening_break(ctx, default_config()) is None


def test_opening_break_rejects_a_bar_outside_the_window() -> None:
    ctx, _ = _opening_break_context(close=103.0, prior_close=100.0, body=3.0, span=4.0)
    late = ModelContext(
        bars=ctx.bars,
        history_closes=ctx.history_closes,
        history_highs=ctx.history_highs,
        history_lows=ctx.history_lows,
        session_index=20,
    )
    assert opening_break(late, default_config()) is None


def test_opening_break_rejects_a_prior_close_outside_the_boundary() -> None:
    # Prior bar already above the range: the "first close outside" condition fails.
    bars = [(100.0, 100.2, 99.8, 100.0)] * 3 + [(102.0, 104.0, 101.8, 103.5)]
    bars[2] = (102.0, 102.4, 101.6, 102.2)
    ctx = _context(
        bars,
        history_closes=[100.0] * 80,
        history_highs=[101.0] * 80,
        history_lows=[99.0] * 80,
        session_index=3,
    )
    assert opening_break(ctx, default_config()) is None


# ---------------------------------------------------------------------------
# Sweep reclaim
# ---------------------------------------------------------------------------


def _sweep_context(*, sweep_side: str, pierce: float, close: float, span: float):
    """Choppy history so the efficiency ratio stays under 0.30."""
    pattern = [100.0, 100.5, 100.0, 100.5]
    history_closes = [pattern[index % 4] for index in range(80)]
    history_highs = [100.6 + (0.05 if index % 2 else 0.0) for index in range(80)]
    history_lows = [99.4 - (0.05 if index % 2 else 0.0) for index in range(80)]
    if sweep_side == "short":
        high = history_highs[-1] + pierce
        low = close - span / 2
        bar = (close + 0.05, high, low, close)
    else:
        low = history_lows[-1] - pierce
        high = close + span / 2
        bar = (close - 0.05, high, low, close)
    bars = [(100.0, 100.3, 99.7, 100.0)] * 2 + [bar]
    return _context(
        bars,
        history_closes=history_closes,
        history_highs=history_highs,
        history_lows=history_lows,
        session_index=2,
    )


def test_sweep_reclaim_short_requires_a_premium_reclaim_close() -> None:
    # Wick pierces the 12-bar high (100.65) and closes back below it, still
    # above the 48-bar midpoint (100.0).
    ctx = _sweep_context(sweep_side="short", pierce=0.5, close=100.3, span=0.8)
    candidate = sweep_reclaim(ctx, default_config())
    assert candidate is not None
    assert candidate.side == "short"
    assert candidate.model == "sweep_reclaim"


def test_sweep_reclaim_short_rejects_a_discount_close() -> None:
    # Reclaim close below the 48-bar midpoint: the premium filter rejects it.
    ctx = _sweep_context(sweep_side="short", pierce=0.5, close=99.6, span=0.8)
    assert sweep_reclaim(ctx, default_config()) is None


def test_sweep_reclaim_long_requires_a_discount_reclaim_close() -> None:
    # Wick pierces the 12-bar low (99.35) and closes back above it, still below
    # the 48-bar midpoint (100.0).
    ctx = _sweep_context(sweep_side="long", pierce=0.5, close=99.7, span=0.8)
    candidate = sweep_reclaim(ctx, default_config())
    assert candidate is not None
    assert candidate.side == "long"


def test_sweep_reclaim_rejects_a_too_wide_bar() -> None:
    ctx = _sweep_context(sweep_side="short", pierce=0.5, close=100.3, span=40.0)
    assert sweep_reclaim(ctx, default_config()) is None


def test_sweep_reclaim_rejects_when_efficiency_is_trending() -> None:
    # A clean upward path has efficiency 1.0, which is above the 0.30 ceiling.
    rising = [100.0 + index for index in range(12)]
    bars = [
        (111.0, 112.0, 110.0, 111.5),
        (111.5, 112.5, 111.0, 112.0),
        (112.0, 113.0, 111.8, 112.2),
    ]
    ctx = _context(
        bars,
        history_closes=rising,
        history_highs=[value + 0.2 for value in rising],
        history_lows=[value - 0.2 for value in rising],
        session_index=2,
    )
    assert sweep_reclaim(ctx, default_config()) is None


# ---------------------------------------------------------------------------
# Trend pullback
# ---------------------------------------------------------------------------


def _trend_context(*, direction: str, close: float, wick: float, body: float, break_extreme: bool):
    """A drifting trend with an EMA-aligned, wide-range pullback resume bar."""
    if direction == "long":
        history_closes = [100.0 + 0.4 * index for index in range(90)]
        history_highs = [value + 2.0 for value in history_closes]
        history_lows = [value - 2.0 for value in history_closes]
    else:
        history_closes = [140.0 - 0.4 * index for index in range(90)]
        history_highs = [value + 2.0 for value in history_closes]
        history_lows = [value - 2.0 for value in history_closes]
    prior_high = max(history_highs[-12:])
    prior_low = min(history_lows[-12:])
    fast = ema(history_closes, 20)
    assert fast is not None
    if direction == "long":
        # Resume bar: wick to EMA20, close above the prior 12-bar high.
        close = prior_high + 0.5 if break_extreme else prior_high - 0.5
        open_ = fast + 0.2
        high = close + 0.1
        low = fast - abs(wick)
    else:
        close = prior_low - 0.5 if break_extreme else prior_low + 0.5
        open_ = fast - 0.2
        low = close - 0.1
        high = fast + abs(wick)
    bars = [
        (history_closes[-1], history_closes[-1] + 0.2, history_closes[-1] - 0.2, history_closes[-1])
    ] * 2
    bars.append((open_, high, low, close))
    return _context(
        bars,
        history_closes=history_closes,
        history_highs=history_highs,
        history_lows=history_lows,
        session_index=2,
    )


def test_trend_pullback_long_accepts_an_aligned_resume() -> None:
    ctx = _trend_context(direction="long", close=138.0, wick=1.0, body=1.0, break_extreme=True)
    candidate = trend_pullback(ctx, default_config())
    assert candidate is not None
    assert candidate.side == "long"
    assert candidate.details["separation_atr"] >= 0.25


def test_trend_pullback_long_rejects_a_failed_break() -> None:
    ctx = _trend_context(direction="long", close=138.0, wick=1.0, body=1.0, break_extreme=False)
    assert trend_pullback(ctx, default_config()) is None


def test_trend_pullback_short_accepts_an_aligned_resume() -> None:
    ctx = _trend_context(direction="short", close=103.0, wick=1.0, body=1.0, break_extreme=True)
    candidate = trend_pullback(ctx, default_config())
    assert candidate is not None
    assert candidate.side == "short"


def test_trend_pullback_returns_none_when_history_is_short() -> None:
    ctx = _context([(100.0, 101.0, 99.0, 100.5)] * 3, session_index=2)
    assert trend_pullback(ctx, default_config()) is None


# ---------------------------------------------------------------------------
# Rule registry
# ---------------------------------------------------------------------------


def test_rule_registry_covers_every_model() -> None:
    assert set(RULE_FUNCTIONS) == set(MODELS)


# ---------------------------------------------------------------------------
# Session windows (rules are session-agnostic; the strategy supplies windows)
# ---------------------------------------------------------------------------


def test_default_sessions_are_london_and_new_york_on_weekdays() -> None:
    names = [window.name for window in DEFAULT_SESSIONS]
    assert names == ["London", "NewYork"]
    monday = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
    assert DEFAULT_SESSIONS[0].contains(monday)
    assert not DEFAULT_SESSIONS[1].contains(monday)  # NY opens 14:30 UTC in January
    assert DEFAULT_SESSIONS[1].contains(monday + timedelta(hours=6))
    saturday = datetime(2026, 1, 10, 10, 0, tzinfo=UTC)
    assert not any(window.contains(saturday) for window in DEFAULT_SESSIONS)
