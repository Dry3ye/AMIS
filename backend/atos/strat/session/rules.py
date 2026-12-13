"""Baseline rules for the three session models (handoff brief §3).

Each rule is a pure function of the completed-bar context and returns a
``ModelCandidate`` or ``None``. Rules never size, price or submit anything; they
only say *which side* the baseline would take, *why*, and the stop anchor the
governance requires. Execution, costs and ambiguity handling live in
``atos.research.session_sim``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from atos.strat.session.config import SessionConfig
from atos.strat.session.indicators import (
    atr,
    efficiency_ratio,
    ema,
    ema_series,
    midpoint,
    rolling_extreme,
)

SESSION_MODELS = ("opening_break", "trend_pullback", "sweep_reclaim")


@dataclass(frozen=True)
class BarView:
    """One bar plus its session position, as the rules see it."""

    open: float
    high: float
    low: float
    close: float
    index_in_session: int

    @property
    def body(self) -> float:
        return abs(self.close - self.open)

    @property
    def span(self) -> float:
        return self.high - self.low

    @property
    def bullish(self) -> bool:
        return self.close > self.open

    @property
    def bearish(self) -> bool:
        return self.close < self.open


@dataclass(frozen=True)
class ModelContext:
    """Everything a model may read at the signal bar's close."""

    bars: tuple[BarView, ...]  # session bars up to and including the signal bar
    history_highs: tuple[float, ...]  # prior bars across sessions for 48/12 lookbacks
    history_lows: tuple[float, ...]
    history_closes: tuple[float, ...]
    session_index: int  # index of the signal bar within its session
    is_session_first_bar: bool = False


@dataclass(frozen=True)
class ModelCandidate:
    """A rule match, before any stop sizing or execution decision."""

    model: str
    side: str  # "long" | "short"
    stop_anchor: float
    reason: str
    flags: tuple[str, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------
def _atr(ctx: ModelContext, config: SessionConfig) -> float | None:
    if len(ctx.history_closes) < config.atr_period:
        return None
    return atr(
        ctx.history_highs,
        ctx.history_lows,
        ctx.history_closes,
        config.atr_period,
        smoothing=config.atr_smoothing,
    )


def _range_ctx(ctx: ModelContext, config: SessionConfig) -> tuple[float, float, float] | None:
    look = config.range_lookback
    if len(ctx.history_highs) < look or len(ctx.history_lows) < look:
        return None
    high = rolling_extreme(ctx.history_highs, look, kind="high")
    low = rolling_extreme(ctx.history_lows, look, kind="low")
    if high is None or low is None or high <= low:
        return None
    return high, low, midpoint(high, low)


def _history_ready(ctx: ModelContext, config: SessionConfig) -> bool:
    return len(ctx.history_closes) >= max(config.atr_period, config.range_lookback, config.ema_slow)


def opening_break(ctx: ModelContext, config: SessionConfig) -> ModelCandidate | None:
    """Bars 4–15: close clears the prior 48-bar range by 0.05 ATR with a strong body.

    Requires the previous close to sit inside the boundary, the current body to be
    at least 0.65 ATR and the bar span no wider than 2.5 ATR.
    """
    start, end = config.opening_break_window
    index = ctx.session_index
    if index < start - 1 or index > end - 1 or len(ctx.bars) < 2:
        return None
    if not _history_ready(ctx, config):
        return None
    atr_value = _atr(ctx, config)
    rng = _range_ctx(ctx, config)
    if atr_value is None or atr_value <= 0 or rng is None:
        return None
    boundary_high, boundary_low, _mid = rng
    bar = ctx.bars[-1]
    prior = ctx.bars[-2]
    buffer = config.opening_break_buffer_atr * atr_value

    if bar.close > boundary_high + buffer and prior.close <= boundary_high:
        side, anchor = "long", boundary_high
    elif bar.close < boundary_low - buffer and prior.close >= boundary_low:
        side, anchor = "short", boundary_low
    else:
        return None
    if bar.span > config.opening_break_max_span_atr * atr_value:
        return None
    aligned_body = bar.bullish if side == "long" else bar.bearish
    if not aligned_body or bar.body < config.opening_break_body_atr * atr_value:
        return None
    return ModelCandidate(
        model="opening_break",
        side=side,
        stop_anchor=anchor,
        reason=f"close {bar.close:.5f} cleared prior range {'high' if side == 'long' else 'low'}",
        details={
            "atr": atr_value,
            "range_high": boundary_high,
            "range_low": boundary_low,
            "boundary_buffer": buffer,
            "span_atr": bar.span / atr_value,
            "body_atr": bar.body / atr_value,
            "session_index": index,
        },
    )


def trend_pullback(ctx: ModelContext, config: SessionConfig) -> ModelCandidate | None:
    """Efficiency ≥ 0.30, aligned EMA20/50 separation, EMA20 touch and a break.

    ``ctx.history_*`` exclude the signal bar itself (completed prior information).
    The touch test uses the signal bar's own range against the EMA computed from
    completed prior closes, so no future value enters the filter.
    """
    if not _history_ready(ctx, config) or len(ctx.bars) < 2:
        return None
    atr_value = _atr(ctx, config)
    if atr_value is None or atr_value <= 0:
        return None
    efficiency = efficiency_ratio(ctx.history_closes, config.efficiency_lookback)
    fast = ema(ctx.history_closes, config.ema_fast)
    slow = ema(ctx.history_closes, config.ema_slow)
    if efficiency is None or fast is None or slow is None:
        return None
    if efficiency < config.trend_efficiency_min:
        return None
    separation = abs(fast - slow)
    if separation < config.trend_ema_separation_atr * atr_value:
        return None
    slope_series = ema_series(ctx.history_closes, config.ema_fast)
    if len(slope_series) < 2 or slope_series[-2] is None:
        return None
    slope = fast - slope_series[-2]
    if (fast > slow and slope <= 0) or (fast < slow and slope >= 0):
        return None
    bar = ctx.bars[-1]
    tolerance = config.trend_touch_tolerance_atr * atr_value
    prior_extreme_high = rolling_extreme(ctx.history_highs, config.extreme_lookback, kind="high")
    prior_extreme_low = rolling_extreme(ctx.history_lows, config.extreme_lookback, kind="low")

    if fast > slow:
        if not (bar.low <= fast + tolerance):
            return None
        if prior_extreme_high is None or bar.close <= prior_extreme_high:
            return None
        if not bar.bullish or bar.body < config.trend_body_atr * atr_value:
            return None
        three_bar_low = min(item.low for item in ctx.bars[-3:])
        return ModelCandidate(
            model="trend_pullback",
            side="long",
            stop_anchor=three_bar_low,
            reason="uptrend pullback touched EMA20 and broke the prior 12-bar high",
            details={
                "efficiency": efficiency,
                "ema_fast": fast,
                "ema_slow": slow,
                "separation_atr": separation / atr_value,
                "atr": atr_value,
            },
        )
    if fast < slow:
        if not (bar.high >= fast - tolerance):
            return None
        if prior_extreme_low is None or bar.close >= prior_extreme_low:
            return None
        if not bar.bearish or bar.body < config.trend_body_atr * atr_value:
            return None
        three_bar_high = max(item.high for item in ctx.bars[-3:])
        return ModelCandidate(
            model="trend_pullback",
            side="short",
            stop_anchor=three_bar_high,
            reason="downtrend pullback touched EMA20 and broke the prior 12-bar low",
            details={
                "efficiency": efficiency,
                "ema_fast": fast,
                "ema_slow": slow,
                "separation_atr": separation / atr_value,
                "atr": atr_value,
            },
        )
    return None


def sweep_reclaim(ctx: ModelContext, config: SessionConfig) -> ModelCandidate | None:
    """Low efficiency, a sweep beyond the prior extreme and a reclaim close."""
    if not _history_ready(ctx, config):
        return None
    atr_value = _atr(ctx, config)
    if atr_value is None or atr_value <= 0:
        return None
    efficiency = efficiency_ratio(ctx.history_closes, config.efficiency_lookback)
    if efficiency is None or efficiency >= config.sweep_efficiency_max:
        return None
    rng = _range_ctx(ctx, config)
    if rng is None:
        return None
    _range_high, _range_low, range_mid = rng
    bar = ctx.bars[-1]
    if bar.span > config.sweep_max_span_atr * atr_value:
        return None
    prior_high = rolling_extreme(ctx.history_highs, config.extreme_lookback, kind="high")
    prior_low = rolling_extreme(ctx.history_lows, config.extreme_lookback, kind="low")
    pierce = config.sweep_pierce_atr * atr_value

    if prior_high is not None and bar.high > prior_high + pierce and bar.close < prior_high:
        if bar.close < range_mid:
            return None  # a short reclaim must close in the premium half
        return ModelCandidate(
            model="sweep_reclaim",
            side="short",
            stop_anchor=bar.high,
            reason="swept the prior 12-bar high and closed back below it",
            details={
                "efficiency": efficiency,
                "prior_high": prior_high,
                "pierce": bar.high - prior_high,
                "range_mid": range_mid,
                "atr": atr_value,
            },
        )
    if prior_low is not None and bar.low < prior_low - pierce and bar.close > prior_low:
        if bar.close > range_mid:
            return None  # a long reclaim must close in the discount half
        return ModelCandidate(
            model="sweep_reclaim",
            side="long",
            stop_anchor=bar.low,
            reason="swept the prior 12-bar low and closed back above it",
            details={
                "efficiency": efficiency,
                "prior_low": prior_low,
                "pierce": prior_low - bar.low,
                "range_mid": range_mid,
                "atr": atr_value,
            },
        )
    return None


RULE_FUNCTIONS = {
    "opening_break": opening_break,
    "trend_pullback": trend_pullback,
    "sweep_reclaim": sweep_reclaim,
}


__all__ = [
    "BarView",
    "ModelCandidate",
    "ModelContext",
    "RULE_FUNCTIONS",
    "SESSION_MODELS",
    "opening_break",
    "sweep_reclaim",
    "trend_pullback",
]
