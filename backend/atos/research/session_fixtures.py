"""Deterministic M5 fixtures for the session workflow (explicitly labelled).

No free intraday feed is reachable from the build environment, so the demo and
tests use synthetic bars that are **marked as fixtures** in the dataset spec
(``source="fixture"``) and in every report. Fixtures prove software behaviour —
determinism, model triggering, accounting, session coverage — never an edge.

Design notes
------------
* A scenario day is written **forward**, one bar at a time, from the running
  history, so indicator values used to place the scenario bars are exactly the
  values the rules will see.
* After building, the scenario is replayed through the **real simulator** with
  only the intended model enabled. If that model does not trade, in the
  intended direction, on the intended session, the builder raises. A fixture can
  therefore never silently stop testing what it claims to test.
* Weekdays run continuously 07:00–21:00 UTC. That window is the union of both
  sessions in both daylight-saving regimes (London opens 07:00 UTC in summer and
  08:00 UTC in winter; New York closes 20:00 UTC in summer and 21:00 UTC in
  winter), so the session ledger stays well formed all year.
* Generation is a pure function of the arguments: no randomness, no wall clock.

Geometry is expressed in ATR multiples of the running history rather than fixed
price distances, so it survives an anchor change.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

from atos.domain.sessions import DEFAULT_SESSIONS, SessionWindow
from atos.errors import ValidationError
from atos.research.execution_costs import ResearchCosts
from atos.research.session_sim import (
    ExecutionPolicy,
    InstrumentEconomics,
    SessionBar,
    SessionSimulator,
    SizingPolicy,
)
from atos.strat.session.config import SessionConfig
from atos.strat.session.indicators import atr, ema, rolling_extreme
from atos.strat.session.rules import RULE_FUNCTIONS, BarView, ModelContext
from atos.strat.session.strategy import SessionStrategy

FIXTURE_SOURCE = "fixture"
BAR_INTERVAL = timedelta(minutes=5)
DAY_START_UTC_HOUR = 7
DAY_END_UTC_HOUR = 21
BARS_PER_DAY = (DAY_END_UTC_HOUR - DAY_START_UTC_HOUR) * 12  # 168 M5 bars

# A scenario slot names a session, never a bar index: the UTC open moves with
# daylight saving.
SEGMENTS = {"london": "London", "ny": "NewYork"}

FIXTURE_INSTRUMENT = InstrumentEconomics(
    instrument_id="XAUUSD",
    tick_size=0.01,
    quantity_step=0.01,
    minimum_quantity=0.01,
    multiplier=1.0,
)


@dataclass(frozen=True)
class FixtureBar:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


# ---------------------------------------------------------------------------
# Calendar helpers
# ---------------------------------------------------------------------------
def segment_start(day: datetime, segment: str) -> datetime:
    """UTC open of the named session on the calendar date of ``day``.

    ``day`` is the UTC midnight marker for a fixture day. The session window is
    resolved for that same calendar date in the exchange timezone, so DST is
    handled by ``zoneinfo`` and no offset is ever hardcoded.
    """
    window = next(window for window in DEFAULT_SESSIONS if window.name == SEGMENTS[segment])
    start, _end = window.bounds(day.date())
    return start


def weekday_starts(start: datetime, count: int) -> list[datetime]:
    """The next ``count`` weekday UTC midnight markers from ``start``."""
    out: list[datetime] = []
    cursor = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while len(out) < count:
        if cursor.weekday() <= 4:
            out.append(cursor)
        cursor += timedelta(days=1)
    return out


# ---------------------------------------------------------------------------
# Forward builder
# ---------------------------------------------------------------------------
@dataclass
class DayBuilder:
    """Appends bars while tracking the timestamp cursor for the current day."""

    history: list[FixtureBar] = field(default_factory=list)
    day_start: datetime | None = None

    @property
    def closes(self) -> list[float]:
        return [bar.close for bar in self.history]

    @property
    def highs(self) -> list[float]:
        return [bar.high for bar in self.history]

    @property
    def lows(self) -> list[float]:
        return [bar.low for bar in self.history]

    @property
    def last(self) -> FixtureBar:
        return self.history[-1]

    def atr(self, period: int = 14) -> float:
        value = atr(self.highs, self.lows, self.closes, period)
        if value is None:
            raise ValueError("not enough history for ATR")
        return value

    def ema(self, period: int = 20) -> float:
        value = ema(self.closes, period)
        if value is None:
            raise ValueError("not enough history for EMA")
        return value

    def extreme(self, lookback: int) -> tuple[float, float]:
        high = rolling_extreme(self.highs, lookback, kind="high")
        low = rolling_extreme(self.lows, lookback, kind="low")
        if high is None or low is None:
            raise ValueError("not enough history for the range")
        return high, low

    def next_timestamp(self) -> datetime:
        if self.day_start is not None:
            written = sum(1 for bar in self.history if bar.timestamp >= self.day_start)
            return self.day_start + written * BAR_INTERVAL
        return self.history[-1].timestamp + BAR_INTERVAL

    def push(self, open_: float, high: float, low: float, close: float) -> FixtureBar:
        ts = self.next_timestamp()
        high = max(high, open_, close)
        low = min(low, open_, close)
        if low <= 0:
            raise ValueError("fixture prices must be positive")
        bar = FixtureBar(ts, open_, high, low, close, 0.0)
        self.history.append(bar)
        return bar

    def quiet_until(self, until: datetime, *, level: float, step: float, span: float) -> None:
        """Alternating small bars at a fixed level until the timestamp cursor."""
        index = 0
        while self.next_timestamp() < until:
            direction = 1.0 if index % 2 == 0 else -1.0
            self.push(level, level + span / 2, level - span / 2, level + direction * step)
            index += 1


def _seed(days: int, base: datetime, *, anchor: float, step: float, span: float) -> DayBuilder:
    """A quiet multi-day prelude that warms every indicator."""
    builder = DayBuilder()
    for day in weekday_starts(base, days):
        builder.day_start = day + timedelta(hours=DAY_START_UTC_HOUR)
        builder.quiet_until(
            day + timedelta(hours=DAY_END_UTC_HOUR), level=anchor, step=step, span=span
        )
    builder.day_start = None
    return builder


# ---------------------------------------------------------------------------
# Scenario scripts
# ---------------------------------------------------------------------------
def _opening_break(
    builder: DayBuilder, side: str, session_start: datetime, params: dict[str, float]
) -> None:
    """Three openers inside the prior range, then one strong breakout bar."""
    builder.day_start = session_start
    anchor = builder.last.close
    range_high, range_low = builder.extreme(48)
    atr_value = builder.atr(14)
    buffer = params["buffer_atr"] * atr_value
    for offset in (0.00, 0.02, -0.02):
        builder.push(anchor, range_high - buffer, range_low + buffer, anchor + offset)
    body = params["body_atr"] * atr_value
    if side == "long":
        close = range_high + params["clearance_atr"] * atr_value
        open_ = close - body
        builder.push(
            open_,
            close + params["wick_atr"] * atr_value,
            open_ - params["wick_atr"] * atr_value,
            close,
        )
    else:
        close = range_low - params["clearance_atr"] * atr_value
        open_ = close + body
        builder.push(
            open_,
            open_ + params["wick_atr"] * atr_value,
            close - params["wick_atr"] * atr_value,
            close,
        )
    risk = body + params["clearance_atr"] * atr_value + 0.15 * atr_value
    target = close + (2.0 * risk if side == "long" else -2.0 * risk)
    builder.push(close, max(close, target) + 0.2, min(close, target) - 0.2, target)
    builder.day_start = None


def _trend_pullback(
    builder: DayBuilder, side: str, session_start: datetime, params: dict[str, float]
) -> None:
    """Slow drift with wide bars, an EMA20 touch, then a resume bar."""
    builder.day_start = session_start
    sign = 1.0 if side == "long" else -1.0
    atr0 = builder.atr(14)
    price = builder.last.close
    step = sign * params["drift_atr"] * atr0
    span = params["span_atr"] * atr0
    for _ in range(int(params["bars"])):
        close = price + step
        builder.push(price, max(price, close) + span / 2, min(price, close) - span / 2, close)
        price = close
    atr_value = builder.atr(14)
    fast = builder.ema(20)
    pull = price - sign * params["pull_atr"] * atr_value
    if side == "long":
        builder.push(price, price + 0.05 * atr_value, fast - 0.05 * atr_value, pull)
        prior_high = max(bar.high for bar in builder.history[-12:])
        close = max(prior_high, pull) + params["resume_atr"] * atr_value
        builder.push(pull, close + 0.05 * atr_value, fast - 0.02 * atr_value, close)
    else:
        builder.push(price, fast + 0.05 * atr_value, price - 0.05 * atr_value, pull)
        prior_low = min(bar.low for bar in builder.history[-12:])
        close = min(prior_low, pull) - params["resume_atr"] * atr_value
        builder.push(pull, fast + 0.02 * atr_value, close - 0.05 * atr_value, close)
    target = close + sign * 3.0 * atr_value
    builder.push(close, max(close, target) + 0.2, min(close, target) - 0.2, target)
    builder.day_start = None


def _sweep_reclaim(
    builder: DayBuilder, side: str, session_start: datetime, params: dict[str, float]
) -> None:
    """Chop, then one bar that pierces the prior extreme and closes back inside."""
    builder.day_start = session_start
    level = builder.last.close
    builder.quiet_until(
        session_start + 6 * BAR_INTERVAL,
        level=level,
        step=params["chop_step"],
        span=params["chop_span"],
    )
    atr_value = builder.atr(14)
    range_high, range_low = builder.extreme(48)
    mid = (range_high + range_low) / 2
    extreme_high, extreme_low = builder.extreme(12)
    pierce = params["pierce_atr"] * atr_value
    if side == "short":
        close = min(range_high - 0.05 * atr_value, mid + params["offset_atr"] * atr_value)
        close = max(close, mid + 0.02 * atr_value)
        builder.push(close, extreme_high + pierce, close - 0.1, close)
        target = close - 3.0 * atr_value
        builder.push(close, close + 0.15, target - 0.2, target)
    else:
        close = max(range_low + 0.05 * atr_value, mid - params["offset_atr"] * atr_value)
        close = min(close, mid - 0.02 * atr_value)
        builder.push(close, close + 0.1, extreme_low - pierce, close)
        target = close + 3.0 * atr_value
        builder.push(close, target + 0.2, close - 0.15, target)
    builder.day_start = None


SCRIPTS: dict[str, Callable[[DayBuilder, str, datetime, dict[str, float]], None]] = {
    "opening_break": _opening_break,
    "trend_pullback": _trend_pullback,
    "sweep_reclaim": _sweep_reclaim,
}

# Tuned geometries, all expressed as ATR multiples of the running history.
PARAMS: dict[str, dict[str, float]] = {
    "opening_break": {
        "buffer_atr": 0.05,
        "body_atr": 0.85,
        "clearance_atr": 0.20,
        "wick_atr": 0.10,
    },
    "trend_pullback": {
        "drift_atr": 0.14,
        "span_atr": 2.20,
        "bars": 16,
        "pull_atr": 0.40,
        "resume_atr": 0.50,
    },
    "sweep_reclaim": {
        "chop_step": 0.05,
        "chop_span": 0.60,
        "pierce_atr": 0.30,
        "offset_atr": 0.10,
    },
}


# ---------------------------------------------------------------------------
# Verification against the real rules and the real simulator
# ---------------------------------------------------------------------------
def _session_bars_ending_at(
    bars: Sequence[FixtureBar], index: int, window: SessionWindow
) -> list[BarView]:
    bar = bars[index]
    day = window.session_date(bar.timestamp)
    views: list[BarView] = []
    cursor = index
    while cursor >= 0:
        candidate = bars[cursor]
        if (
            not window.contains(candidate.timestamp)
            or window.session_date(candidate.timestamp) != day
        ):
            break
        views.append(BarView(candidate.open, candidate.high, candidate.low, candidate.close, 0))
        cursor -= 1
    views.reverse()
    return [
        BarView(view.open, view.high, view.low, view.close, position)
        for position, view in enumerate(views)
    ]


def fire_index(
    bars: Sequence[FixtureBar],
    model: str,
    *,
    session: str | None = None,
    config: SessionConfig | None = None,
    windows: Sequence[SessionWindow] = DEFAULT_SESSIONS,
    start_index: int = 0,
    end_index: int | None = None,
) -> tuple[int, str, str] | None:
    """First ``(index, side, session_name)`` where ``model`` fires in this history."""
    cfg = config or SessionConfig()
    function = RULE_FUNCTIONS[model]
    stop = len(bars) if end_index is None else min(end_index, len(bars))
    for index in range(max(start_index, cfg.warmup_bars), stop):
        bar = bars[index]
        for window in windows:
            if session is not None and window.name != session:
                continue
            if not window.contains(bar.timestamp):
                continue
            session_bars = _session_bars_ending_at(bars, index, window)
            if len(session_bars) < 2:
                continue
            prior = bars[:index]
            ctx = ModelContext(
                bars=tuple(session_bars),
                history_highs=tuple(item.high for item in prior),
                history_lows=tuple(item.low for item in prior),
                history_closes=tuple(item.close for item in prior),
                session_index=len(session_bars) - 1,
            )
            candidate = function(ctx, cfg)
            if candidate is not None:
                return index, candidate.side, window.name
    return None


def _index_of(bars: Sequence[FixtureBar], when: datetime) -> int:
    for index, bar in enumerate(bars):
        if bar.timestamp >= when:
            return index
    return len(bars)


def _run_simulator(bars: Sequence[FixtureBar], *, models: tuple[str, ...], auto: bool) -> Any:
    simulator = SessionSimulator(
        economics=FIXTURE_INSTRUMENT,
        costs=ResearchCosts(),
        sizing=SizingPolicy(mode="fixed_units", units=1.0),
        execution=ExecutionPolicy(),
        timeframe="5m",
    )
    session_bars = [
        SessionBar(bar.timestamp, bar.open, bar.high, bar.low, bar.close) for bar in bars
    ]
    return simulator.run(session_bars, SessionStrategy(SessionConfig(models=models, auto=auto)))


def _scenario_slice(
    bars: Sequence[FixtureBar], scenario_date: datetime, extra_bars: int = 168
) -> list[FixtureBar]:
    """The scenario day plus ``extra_bars`` of preceding bars (index-based).

    One day of history is enough: the scenario day itself carries the session
    bars the rule counts, and the prelude only has to satisfy the 60-bar
    warm-up and the 48-bar range. Keeping the slice small keeps verification
    cheap (it runs once per scenario).
    """
    start = max(0, _index_of(bars, scenario_date) - extra_bars)
    return list(bars[start:])


def _verify_with_simulator(
    bars: Sequence[FixtureBar],
    model: str,
    side: str,
    scenario_date: datetime,
    expected_session: str,
) -> tuple[bool, str]:
    """Replay through the real simulator and require the intended trade."""
    result = _run_simulator(bars, models=(model,), auto=False)
    day = scenario_date.date().isoformat()
    matched = [
        trade
        for trade in result.trades
        if trade.model == model
        and trade.side == side
        and trade.session_name == expected_session
        and trade.session_date == day
    ]
    if matched:
        return True, "ok"
    described = [
        (trade.model, trade.side, trade.session_name, trade.session_date) for trade in result.trades
    ]
    return False, f"no {model} {side} trade in {expected_session} on {day} ({described})"


def _build_scenario(
    builder: DayBuilder,
    model: str,
    side: str,
    scenario_date: datetime,
    segment: str,
    *,
    quiet_step: float = 0.05,
    quiet_span: float = 0.40,
) -> DayBuilder:
    """Extend ``builder`` through ``scenario_date`` and verify the trade happens."""
    session_start = segment_start(scenario_date, segment)
    builder.day_start = scenario_date + timedelta(hours=DAY_START_UTC_HOUR)
    builder.quiet_until(session_start, level=builder.last.close, step=quiet_step, span=quiet_span)
    SCRIPTS[model](builder, side, session_start, PARAMS[model])
    builder.day_start = scenario_date + timedelta(hours=DAY_START_UTC_HOUR)
    builder.quiet_until(
        scenario_date + timedelta(hours=DAY_END_UTC_HOUR),
        level=builder.last.close,
        step=0.05,
        span=0.40,
    )
    builder.day_start = None
    expected_session = SEGMENTS[segment]
    ok, why = _verify_with_simulator(
        _scenario_slice(builder.history, scenario_date),
        model,
        side,
        scenario_date,
        expected_session,
    )
    if not ok:
        raise ValidationError(
            f"fixture geometry failed for {model} {side} on {scenario_date.date()} "
            f"({expected_session}): {why}"
        )
    return builder


# ---------------------------------------------------------------------------
# Public builders
# ---------------------------------------------------------------------------
@lru_cache(maxsize=32)
def scenario_day(
    model: str,
    side: str,
    *,
    segment: str = "london",
    prelude_days: int = 2,
    start: datetime | None = None,
    anchor: float = 2400.0,
) -> list[FixtureBar]:
    """A labelled prelude plus one scenario day that verifiably trades ``model``."""
    if model not in SCRIPTS:
        raise ValidationError(f"unknown fixture model '{model}'")
    if side not in ("long", "short"):
        raise ValidationError("side must be 'long' or 'short'")
    if segment not in SEGMENTS:
        raise ValidationError(f"unknown fixture segment '{segment}'")
    base = _base_start(start)
    quiet_step = 0.08 if model == "trend_pullback" else 0.05
    quiet_span = 1.20 if model == "trend_pullback" else 0.40
    scenario_date = weekday_starts(base, prelude_days + 1)[-1]
    builder = _seed(prelude_days, base, anchor=anchor, step=quiet_step, span=quiet_span)
    _build_scenario(
        builder, model, side, scenario_date, segment, quiet_step=quiet_step, quiet_span=quiet_span
    )
    return list(builder.history)


def _base_start(start: datetime | None) -> datetime:
    return (start or datetime(2026, 1, 5, DAY_START_UTC_HOUR, tzinfo=UTC)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


def opening_break_day(side: str, **kwargs: Any) -> list[FixtureBar]:
    return scenario_day("opening_break", side, **kwargs)


def trend_pullback_day(side: str, **kwargs: Any) -> list[FixtureBar]:
    return scenario_day("trend_pullback", side, **kwargs)


def sweep_reclaim_day(side: str, **kwargs: Any) -> list[FixtureBar]:
    return scenario_day("sweep_reclaim", side, **kwargs)


SCENARIOS: tuple[tuple[str, str, str], ...] = (
    # (model, side, segment) — one scenario per weekday
    ("opening_break", "long", "london"),
    ("trend_pullback", "long", "london"),
    ("opening_break", "long", "ny"),
    ("sweep_reclaim", "short", "london"),
    ("opening_break", "short", "london"),
    ("trend_pullback", "short", "london"),
    ("sweep_reclaim", "short", "ny"),
    ("opening_break", "short", "ny"),
    ("sweep_reclaim", "long", "london"),
)

FIXTURE_SCENARIOS = ("opening_break", "trend_pullback", "sweep_reclaim")


def _translate_block(
    block: Sequence[FixtureBar], *, start: datetime, target_close: float
) -> list[FixtureBar]:
    """Shift a verified block onto new weekday dates and a new price level.

    Ratio-based rules (ATR, EMA separation, ranges, efficiency) are invariant
    under a price shift, so a block verified at the fixture anchor stays valid
    after rebasing onto the running timeline.
    """
    offset = target_close - block[0].close
    trading_days = weekday_starts(start, len(block) // BARS_PER_DAY + 2)
    out: list[FixtureBar] = []
    for index, bar in enumerate(block):
        day_index, slot = divmod(index, BARS_PER_DAY)
        stamp = trading_days[day_index] + timedelta(hours=DAY_START_UTC_HOUR) + slot * BAR_INTERVAL
        out.append(
            FixtureBar(
                stamp,
                round(bar.open + offset, 5),
                round(bar.high + offset, 5),
                round(bar.low + offset, 5),
                round(bar.close + offset, 5),
                bar.volume,
            )
        )
    return out


@lru_cache(maxsize=8)
def mixed_fixture(start: datetime | None = None, *, prelude_days: int = 2) -> list[FixtureBar]:
    """Nine verified scenarios, each with its own quiet prelude, on one timeline.

    Every scenario block is built and verified in isolation through the real
    simulator, then rebased onto a continuous weekday timeline. The fixture
    proves determinism, model coverage, session coverage and the accounting
    ledger. It never claims an edge.

    Because ``auto`` picks one model per session, comparing models is done by
    running each one **separately** over this same fixture.
    """
    base = _base_start(start)
    days = weekday_starts(base, prelude_days + len(SCENARIOS) * (prelude_days + 1))
    bars: list[FixtureBar] = []
    cursor = 0
    for model, side, segment in SCENARIOS:
        step = 0.08 if model == "trend_pullback" else 0.05
        span = 1.20 if model == "trend_pullback" else 0.40
        anchor = bars[-1].close if bars else 2400.0
        builder = _seed(prelude_days, days[cursor], anchor=anchor, step=step, span=span)
        _build_scenario(
            builder,
            model,
            side,
            days[cursor + prelude_days],
            segment,
            quiet_step=step,
            quiet_span=span,
        )
        block = builder.history
        translated = _translate_block(block, start=days[cursor], target_close=anchor)
        if len(translated) != len(block):
            raise ValidationError("fixture translation lost bars")
        bars.extend(translated)
        cursor += prelude_days + 1
    if [bar.timestamp for bar in bars] != sorted(bar.timestamp for bar in bars):
        raise ValidationError("fixture produced out-of-order timestamps")
    if len({bar.timestamp for bar in bars}) != len(bars):
        raise ValidationError("fixture produced duplicate timestamps")
    return list(bars)


__all__ = [
    "BAR_INTERVAL",
    "BARS_PER_DAY",
    "DAY_END_UTC_HOUR",
    "DAY_START_UTC_HOUR",
    "DayBuilder",
    "FIXTURE_INSTRUMENT",
    "FIXTURE_SCENARIOS",
    "FIXTURE_SOURCE",
    "FixtureBar",
    "PARAMS",
    "SCENARIOS",
    "SEGMENTS",
    "fire_index",
    "mixed_fixture",
    "opening_break_day",
    "scenario_day",
    "segment_start",
    "sweep_reclaim_day",
    "trend_pullback_day",
    "weekday_starts",
]
