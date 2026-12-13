"""``strat.session.m5`` signal producer: pure, single instrument, M5 only.

The strategy evaluates **completed bars** and emits signals per session window.
Sessions overlap (London 08:00–16:30 London time runs into the New York open),
so a bar in the overlap belongs to both sessions: each session is tracked
independently and at most one signal is emitted per session-day. The executor
enforces the single-position rule across sessions (Auto/one-position mode), so a
second session's signal while a position is open is recorded as suppressed with
reason ``already_in_position`` rather than silently dropped.

Auto mode applies the declared fixed priority: opening break → trend pullback →
sweep reclaim, with New York ahead of London on overlap days only when both are
evaluated for the same bar (see ``AUTO_PRIORITY`` and the report's
``suppressed`` audit). It never sees execution, sizing or costs.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from atos.domain.bar_validation import parse_timeframe
from atos.domain.sessions import DEFAULT_SESSIONS, SessionWindow, session_windows
from atos.errors import ValidationError
from atos.research.session_sim import SessionBar, Signal
from atos.strat.session.config import AUTO_PRIORITY, MODELS, SessionConfig
from atos.strat.session.rules import RULE_FUNCTIONS, BarView, ModelCandidate, ModelContext


@dataclass
class StrategyAudit:
    """Everything the strategy decided, including what it suppressed."""

    suppressed: list[dict[str, Any]] = field(default_factory=list)
    warmup_skips: int = 0
    first_valid_index: int | None = None


class SessionStrategy:
    """Deterministic signal generator for one instrument and a session set."""

    def __init__(
        self,
        config: SessionConfig,
        sessions: tuple[SessionWindow, ...] | list[dict[str, object]] | None = None,
    ) -> None:
        self.config = config
        self.sessions = (
            DEFAULT_SESSIONS
            if sessions is None
            else (sessions if isinstance(sessions, tuple) else session_windows(list(sessions)))
        )
        self.audit = StrategyAudit()
        self._emitted_sessions: set[tuple[str, str]] = set()
        # Rolling copies of completed prior history. ``rules`` only ever read the
        # tail of ``history_*`` (48-bar range, 12-bar extremes, EMA/ATR over the
        # lookback), so a bounded window is sufficient and avoids rebuilding
        # O(n) tuples on every bar (which made a 4.5k-bar run quadratic).
        self._history_limit = (
            max(
                config.warmup_bars,
                config.range_lookback,
                config.ema_slow,
                config.extreme_lookback,
                config.efficiency_lookback,
                config.atr_period,
            )
            + 2
        )
        self._history_highs: deque[float] = deque(maxlen=self._history_limit)
        self._history_lows: deque[float] = deque(maxlen=self._history_limit)
        self._history_closes: deque[float] = deque(maxlen=self._history_limit)
        self._last_index = -1

    # ---- public ---------------------------------------------------------
    def __call__(self, index: int, bars: Sequence[SessionBar]) -> list[Signal]:
        """Return the signals triggered by the close of bar ``index``.

        Only ``bars[: index + 1]`` is visible. At most one signal per session and
        session-date is emitted; the executor decides which one can fill.
        """
        bar = bars[index]
        # Advance the bounded prior-history window exactly once per bar, in order.
        # ``bars[:index]`` (completed bars only) is what the rules may see; the
        # signal bar itself is never in history_*, which is what prevents any
        # future information from leaking into a decision.
        while self._last_index < index - 1:
            self._last_index += 1
            completed = bars[self._last_index]
            self._history_highs.append(completed.high)
            self._history_lows.append(completed.low)
            self._history_closes.append(completed.close)
        if index < self.config.warmup_bars:
            self.audit.warmup_skips += 1
            return []
        if self.audit.first_valid_index is None:
            self.audit.first_valid_index = index
        out: list[Signal] = []
        for window in self._active_windows(bar.timestamp):
            key = (window.name, window.session_date(bar.timestamp).isoformat())
            if key in self._emitted_sessions:
                continue
            session_bars = self._session_bars(bars, index, window)
            if len(session_bars) < 2:
                continue
            ctx = ModelContext(
                bars=tuple(_view(item, position) for position, item in enumerate(session_bars)),
                history_highs=tuple(self._history_highs),
                history_lows=tuple(self._history_lows),
                history_closes=tuple(self._history_closes),
                session_index=len(session_bars) - 1,
            )
            candidates = self._window_candidates(ctx, key, bar.timestamp)
            if not candidates:
                continue
            chosen, suppressed = self._choose(candidates)
            for item in suppressed:
                self.audit.suppressed.append(
                    {
                        "model": item.model,
                        "side": item.side,
                        "reason": item.reason,
                        "signal_time": bar.timestamp.isoformat(),
                        "session_name": window.name,
                        "session_date": key[1],
                        "chosen_model": chosen.model,
                        "disposition": "suppressed_by_priority",
                    }
                )
            signal = self._signal(bar, chosen, ctx, window, key[1])
            if signal is None:
                continue
            self._emitted_sessions.add(key)
            out.append(signal)
        return out

    # ---- internals ------------------------------------------------------
    def _active_windows(self, when: datetime) -> list[SessionWindow]:
        return [window for window in self.sessions if window.contains(when)]

    def _session_bars(
        self, bars: Sequence[SessionBar], index: int, window: SessionWindow
    ) -> list[SessionBar]:
        """Bars of one session window, ending at ``index`` (inclusive)."""
        bar = bars[index]
        run: list[SessionBar] = [bar]
        cursor = index - 1
        day = window.session_date(bar.timestamp)
        while cursor >= 0:
            previous = bars[cursor]
            if not window.contains(previous.timestamp):
                break
            if window.session_date(previous.timestamp) != day:
                break
            run.append(previous)
            cursor -= 1
        run.reverse()
        return run

    def _window_candidates(
        self, ctx: ModelContext, key: tuple[str, str], when: datetime
    ) -> list[ModelCandidate]:
        return self._candidates(ctx)

    def _candidates(self, ctx: ModelContext) -> list[ModelCandidate]:
        found: list[ModelCandidate] = []
        for model in self.config.models:
            if model not in MODELS:
                raise ValidationError(f"unknown session model '{model}'")
            candidate = RULE_FUNCTIONS[model](ctx, self.config)
            if candidate is not None:
                found.append(candidate)
        return found

    def _choose(
        self, candidates: list[ModelCandidate]
    ) -> tuple[ModelCandidate, list[ModelCandidate]]:
        priority = (
            {name: order for order, name in enumerate(AUTO_PRIORITY)}
            if self.config.auto
            else {name: order for order, name in enumerate(self.config.models)}
        )
        ranked = sorted(candidates, key=lambda item: priority[item.model])
        return ranked[0], ranked[1:]

    def _signal(
        self,
        bar: SessionBar,
        candidate: ModelCandidate,
        ctx: ModelContext,
        window: SessionWindow,
        session_date: str,
    ) -> Signal | None:
        atr_value = float(candidate.details.get("atr", 0.0))
        if atr_value <= 0:
            return None
        sign = 1.0 if candidate.side == "long" else -1.0
        stop_distance = (
            abs(bar.close - candidate.stop_anchor) + self.config.stop_buffer_atr * atr_value
        )
        stop_distance = max(stop_distance, self.config.stop_floor_atr * atr_value)
        if stop_distance > self.config.stop_max_atr * atr_value:
            return None
        stop = bar.close - sign * stop_distance
        target = bar.close + sign * self.config.target_r * stop_distance
        if (candidate.side == "long" and not (stop < bar.close < target)) or (
            candidate.side == "short" and not (stop > bar.close > target)
        ):
            return None
        return Signal(
            side=candidate.side,  # type: ignore[arg-type]
            model=candidate.model,
            session_name=window.name,
            session_date=session_date,
            signal_time=bar.timestamp,
            signal_close=bar.close,
            stop_price=stop,
            target_price=target,
            flags=candidate.flags,
            metadata={
                "reason": candidate.reason,
                "stop_distance_atr": round(stop_distance / atr_value, 6),
                "target_r": self.config.target_r,
                "anchor": candidate.stop_anchor,
                "session_bar": len(ctx.bars),
                "exchange_timezone": window.timezone,
                **{key: _round_value(value) for key, value in candidate.details.items()},
            },
        )


def _view(bar: SessionBar, position: int) -> BarView:
    return BarView(
        open=bar.open,
        high=bar.high,
        low=bar.low,
        close=bar.close,
        index_in_session=position,
    )


def _round_value(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 8)
    return value


def validate_session_bar_spacing(bars: Sequence[SessionBar], timeframe: str) -> None:
    """Bars must be strictly increasing and on the timeframe grid."""
    seconds = parse_timeframe(timeframe)
    previous: datetime | None = None
    for bar in bars:
        if previous is not None and bar.timestamp <= previous:
            raise ValidationError("session bars must be strictly increasing")
        if bar.timestamp.timestamp() % seconds != 0:
            raise ValidationError("session bar timestamp is not aligned to the timeframe")
        previous = bar.timestamp


__all__ = ["SessionStrategy", "StrategyAudit", "validate_session_bar_spacing"]
