"""Bar-by-bar single-position research simulator (ADR-009 §2–§5).

Design constraints this module exists to enforce:

- **No look-ahead.** A strategy producing a signal on bar *i* uses only bars
  ``0..i``. The fill happens on bar *i+1* (``next_open``) or on bar *i*'s close
  (``signal_close``, labelled comparison mode).
- **One position per instrument**, no pyramiding, optional half exit at 1R.
- **Linked exits.** A stop and target are attached at entry; whichever executes
  closes the trade exactly once. There is never an orphan exit.
- **Gap before touch.** If a bar opens beyond the stop, the exit reference is the
  worse of the open and the stop. If both exits could have been touched inside
  the same bar, the stop wins and the trade is flagged ``ambiguous_exit``.
- **Explicit accounting.** The gross P&L uses the bar reference prices; the net
  P&L uses the executed prices, so each trade reconciles to its fills exactly:

  ``net = gross − spread_cost − slippage_cost − fees``

The simulator knows nothing about strategies; it consumes ``Signal`` objects and
hands finished trades to the caller. Strategy math stays pure.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from atos.domain.bar_validation import parse_timeframe
from atos.domain.sessions import DEFAULT_SESSIONS, SessionWindow, session_windows
from atos.errors import ValidationError
from atos.research.execution_costs import FillPrice, ResearchCosts, fill_price
from atos.research.pointintime import CompletedBars

EXECUTION_MODES = frozenset({"next_open", "signal_close"})
SIZING_MODES = frozenset({"fixed_units", "fixed_risk"})
SIDES = frozenset({"long", "short"})
EXIT_REASONS = frozenset({"stop", "target", "time", "end_of_data"})


@dataclass(frozen=True)
class SessionBar:
    """Minimal completed bar the simulator needs.

    Bars are session-agnostic: a bar in the London/New York overlap belongs to
    both sessions, and the strategy evaluates each window independently. The
    simulator only needs the timestamp to police fills and session cutoffs.
    """

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float

    def __post_init__(self) -> None:
        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise ValidationError("session bars must carry a timezone")
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            raise ValidationError("inconsistent session bar OHLC")
        if self.open <= 0 or self.high <= 0 or self.low <= 0 or self.close <= 0:
            raise ValidationError("session bar prices must be positive")


@dataclass(frozen=True)
class Signal:
    """A strategy's desire to trade a session bar, expressed before execution."""

    side: Literal["long", "short"]
    model: str
    session_name: str
    session_date: str
    signal_time: datetime
    signal_close: float
    stop_price: float
    target_price: float
    flags: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.side not in SIDES:
            raise ValidationError(f"unsupported side '{self.side}'")
        if self.target_price is None or self.stop_price is None:
            raise ValidationError("signals require both a stop and a target")
        if self.side == "long" and not (self.stop_price < self.target_price):
            raise ValidationError("long stop must be below the target")
        if self.side == "short" and not (self.stop_price > self.target_price):
            raise ValidationError("short stop must be above the target")


@dataclass(frozen=True)
class SizingPolicy:
    """How many units to trade and how much cash risk that implies."""

    mode: str = "fixed_units"
    units: float = 1.0
    risk_usd: float = 100.0
    max_exposure_units: float = 1000.0

    def __post_init__(self) -> None:
        if self.mode not in SIZING_MODES:
            raise ValidationError(f"sizing mode must be one of {sorted(SIZING_MODES)}")
        if self.units <= 0 or self.risk_usd <= 0 or self.max_exposure_units <= 0:
            raise ValidationError("sizing values must be positive")


@dataclass(frozen=True)
class ExecutionPolicy:
    """Fill sequencing, ambiguity handling and end-of-run behaviour."""

    mode: str = "next_open"
    ambiguous_exit: str = "stop_first"
    time_exit_bars: int | None = None
    max_signal_hold_bars: int = 1
    end_of_data: str = "close_last"
    # Where the profit target is anchored. ``signal_close`` keeps the level the
    # strategy decided on; ``entry`` re-expresses the same R multiple from the
    # executed entry, which is what makes a 1.5R target actually 1.5R when the
    # next open gaps away from the decision close. ``entry`` is the default for
    # research because a target study is otherwise not measuring what it claims.
    target_anchor: str = "entry"

    def __post_init__(self) -> None:
        if self.mode not in EXECUTION_MODES:
            raise ValidationError(f"execution mode must be one of {sorted(EXECUTION_MODES)}")
        if self.ambiguous_exit != "stop_first":
            raise ValidationError("v1 supports only the stop-first ambiguity rule")
        if self.time_exit_bars is not None and self.time_exit_bars < 1:
            raise ValidationError("time_exit_bars must be a positive number of bars")
        if self.max_signal_hold_bars < 1:
            raise ValidationError("max_signal_hold_bars must be at least 1")
        if self.end_of_data not in ("close_last", "leave_open"):
            raise ValidationError("end_of_data must be 'close_last' or 'leave_open'")
        if self.target_anchor not in ("entry", "signal_close"):
            raise ValidationError("target_anchor must be 'entry' or 'signal_close'")


@dataclass(frozen=True)
class InstrumentEconomics:
    """Execution-relevant slice of the dataset spec."""

    instrument_id: str
    tick_size: float
    quantity_step: float
    minimum_quantity: float
    multiplier: float
    price_basis: str = "mid"

    def __post_init__(self) -> None:
        for name in ("tick_size", "quantity_step", "minimum_quantity", "multiplier"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValidationError(f"{name} must be a finite positive number")
        if self.price_basis not in ("mid", "bid", "ask", "last"):
            raise ValidationError(f"unsupported price basis '{self.price_basis}'")


@dataclass
class Trade:
    """One closed round trip with its full cost attribution."""

    trade_index: int
    instrument_id: str
    model: str
    side: str
    session_name: str
    session_date: str
    signal_time: datetime
    entry_time: datetime
    exit_time: datetime
    entry_reference: float
    exit_reference: float
    entry_price: float
    exit_price: float
    stop_price: float
    target_price: float
    quantity: float
    multiplier: float
    entry_spread: float
    entry_slippage: float
    exit_spread: float
    exit_slippage: float
    fees: float
    planned_risk: float
    planned_risk_with_costs: float
    realised_risk: float
    exit_reason: str
    flags: list[str] = field(default_factory=list)
    entry_flags: list[str] = field(default_factory=list)
    holding_bars: int = 0

    @property
    def gross_pnl(self) -> float:
        sign = 1.0 if self.side == "long" else -1.0
        return _round(
            (self.exit_reference - self.entry_reference) * sign * self.quantity * self.multiplier
        )

    @property
    def spread_cost(self) -> float:
        return self.entry_spread + self.exit_spread

    @property
    def slippage_cost(self) -> float:
        return self.entry_slippage + self.exit_slippage

    @property
    def net_pnl(self) -> float:
        sign = 1.0 if self.side == "long" else -1.0
        gross = (self.exit_price - self.entry_price) * sign * self.quantity * self.multiplier
        return _round(gross - self.fees)

    @property
    def net_r(self) -> float | None:
        """Net P&L over *price-only* planned risk (ADR-009 §5 hand-check)."""
        if self.planned_risk <= 0:
            return None
        return _round(self.net_pnl / self.planned_risk)

    @property
    def net_r_with_costs(self) -> float | None:
        if self.planned_risk_with_costs <= 0:
            return None
        return _round(self.net_pnl / self.planned_risk_with_costs)

    @property
    def realised_r(self) -> float | None:
        if self.realised_risk <= 0:
            return None
        return _round(self.net_pnl / self.realised_risk)

    @property
    def is_win(self) -> bool:
        return self.net_pnl > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "trade_index": self.trade_index,
            "instrument_id": self.instrument_id,
            "model": self.model,
            "side": self.side,
            "session_name": self.session_name,
            "session_date": self.session_date,
            "signal_time": self.signal_time.isoformat(),
            "entry_time": self.entry_time.isoformat(),
            "exit_time": self.exit_time.isoformat(),
            "entry_reference": _round(self.entry_reference),
            "exit_reference": _round(self.exit_reference),
            "entry_price": _round(self.entry_price),
            "exit_price": _round(self.exit_price),
            "stop_price": _round(self.stop_price),
            "target_price": _round(self.target_price),
            "quantity": _round(self.quantity),
            "multiplier": self.multiplier,
            "gross_pnl": _round(self.gross_pnl),
            "spread_cost": _round(self.spread_cost),
            "slippage_cost": _round(self.slippage_cost),
            "entry_spread": _round(self.entry_spread),
            "exit_spread": _round(self.exit_spread),
            "entry_slippage": _round(self.entry_slippage),
            "exit_slippage": _round(self.exit_slippage),
            "fees": _round(self.fees),
            "net_pnl": _round(self.net_pnl),
            "planned_risk": _round(self.planned_risk),
            "planned_risk_with_costs": _round(self.planned_risk_with_costs),
            "realised_risk": _round(self.realised_risk),
            "net_r": None if self.net_r is None else round(self.net_r, 6),
            "net_r_with_costs": None
            if self.net_r_with_costs is None
            else round(self.net_r_with_costs, 6),
            "realised_r": None if self.realised_r is None else round(self.realised_r, 6),
            "exit_reason": self.exit_reason,
            "flags": list(self.flags),
            "entry_flags": list(self.entry_flags),
            "holding_bars": self.holding_bars,
        }


@dataclass
class _OpenPosition:
    side: str
    model: str
    session_name: str
    session_date: str
    signal_time: datetime
    entry_time: datetime
    entry_reference: float
    entry_price: float
    stop_price: float
    target_price: float
    quantity: float
    planned_risk: float
    planned_risk_with_costs: float
    entry_spread: float = 0.0
    entry_slippage: float = 0.0
    entry_fee: float = 0.0
    original_stop: float = 0.0
    management: str = "fixed"
    milestone: float | None = None
    partial: tuple[datetime, float, FillPrice] | None = None
    entry_bar: int = 0
    entry_flags: list[str] = field(default_factory=list)


@dataclass
class SimulationResult:
    """Everything the reporter needs from one simulated run."""

    trades: list[Trade] = field(default_factory=list)
    expiries: list[dict[str, Any]] = field(default_factory=list)
    rejections: list[dict[str, Any]] = field(default_factory=list)
    ambiguous_bars: int = 0
    bars: int = 0
    open_position: dict[str, Any] | None = None
    closed_equity: list[dict[str, Any]] = field(default_factory=list)
    max_closed_drawdown: float = 0.0
    max_intrabar_drawdown: float = 0.0


def snap_to_tick(price: float, tick: float) -> float:
    """Snap a price to the nearest tick without changing its side of the market."""
    if tick <= 0:
        raise ValidationError("tick size must be positive")
    return round(round(price / tick) * tick, 10)


def round_to_tick(price: float, tick: float, *, side: str, entry: float | None = None) -> float:
    """Snap a protective level to a tick, keeping it on the protective side of entry.

    ``side`` is one of ``long_stop``, ``long_target``, ``short_stop``,
    ``short_target``. When the snapped level would sit at or beyond the entry
    (an invalid protective price) it is moved one tick further away.
    """
    rounded = snap_to_tick(price, tick)
    if entry is None:
        return rounded
    if side == "long_stop" and rounded >= entry:
        rounded = round(rounded - tick, 10)
    elif side == "long_target" and rounded <= entry or side == "short_stop" and rounded <= entry:
        rounded = round(rounded + tick, 10)
    elif side == "short_target" and rounded >= entry:
        rounded = round(rounded - tick, 10)
    return rounded


def size_quantity(
    *,
    policy: SizingPolicy,
    economics: InstrumentEconomics,
    entry_price: float,
    stop_price: float,
    costs: ResearchCosts,
) -> tuple[float, float, float, str | None]:
    """Return ``(quantity, planned_risk, planned_risk_with_costs, rejection_reason)``.

    Quantity is always rounded **down** to the instrument step; a quantity below
    the minimum is rejected rather than rounded up, because rounding up would
    breach the declared risk.

    The primary planned risk is price-only (entry−stop distance × quantity ×
    multiplier); a cost-inclusive denominator is recorded separately, matching
    the hand-check in the handoff brief (net R 1.4 on a $20 price-only risk).
    Fixed-risk sizing nevertheless budgets costs into its per-unit loss estimate.
    """
    step = economics.quantity_step
    if policy.mode == "fixed_units":
        quantity = policy.units
        if quantity > policy.max_exposure_units:
            return 0.0, 0.0, 0.0, "exposure_cap"
    else:
        per_unit_loss = abs(entry_price - stop_price) * economics.multiplier
        per_unit_costs = (
            2 * (costs.half_spread() + costs.slip_per_unit(entry_price)) * economics.multiplier
        )
        denominator = per_unit_loss + per_unit_costs
        if denominator <= 0:
            return 0.0, 0.0, 0.0, "invalid_stop_distance"
        # Fees are fixed per fill, independent of the number of units.
        available = policy.risk_usd - 2 * costs.fee_per_fill_usd
        if available <= 0:
            return 0.0, 0.0, 0.0, "below_minimum_quantity"
        raw = available / denominator
        quantity = round(math.floor(raw / step + 1e-9) * step, 10)
        capped = round(math.floor(policy.max_exposure_units / step + 1e-9) * step, 10)
        if quantity > capped:
            quantity = capped
    if quantity < economics.minimum_quantity or quantity <= 0:
        return 0.0, 0.0, 0.0, "below_minimum_quantity"

    price_risk = abs(entry_price - stop_price) * quantity * economics.multiplier
    round_trip_costs = (
        2
        * (costs.half_spread() + costs.slip_per_unit(entry_price))
        * economics.multiplier
        * quantity
        + 2 * costs.fee_per_fill_usd
    )
    return quantity, price_risk, price_risk + round_trip_costs, None


class SessionSimulator:
    """Deterministic single-position simulator over session bars."""

    def __init__(
        self,
        *,
        economics: InstrumentEconomics,
        costs: ResearchCosts,
        sizing: SizingPolicy,
        execution: ExecutionPolicy,
        timeframe: str,
        sessions: tuple[SessionWindow, ...] | list[dict[str, object]] | None = None,
    ) -> None:
        self.economics = economics
        self.costs = costs
        self.sizing = sizing
        self.execution = execution
        self.timeframe = timeframe
        if sessions is None:
            self.sessions = DEFAULT_SESSIONS
        elif isinstance(sessions, tuple):
            self.sessions = sessions
        else:
            self.sessions = session_windows(list(sessions))
        self.interval_seconds = parse_timeframe(timeframe)
        self._result = SimulationResult()
        self._position: _OpenPosition | None = None
        self._pending_signal: tuple[Signal, int, SessionBar] | None = None
        self._equity = 0.0
        self._peak = 0.0
        self._max_drawdown = 0.0
        self._mark_peak = 0.0
        self._max_mark_drawdown = 0.0

    # ---- public -----------------------------------------------------------
    def run(
        self,
        bars: Sequence[SessionBar],
        decide: Callable[[int, Sequence[SessionBar]], list[Signal]],
    ) -> SimulationResult:
        """Process every bar once, in order.

        ``decide(index, bars)`` must only read ``bars[: index + 1]``; it is called
        after the open of bar *index* has had a chance to fill a pending order
        and after that bar's exits were evaluated, so a signal on bar *index* can
        never be filled by bar *index* under ``next_open``.
        """
        visible: CompletedBars[SessionBar] = CompletedBars()
        for index, bar in enumerate(bars):
            self._result.bars = index + 1
            self._process_pending(index, bar)
            self._maybe_exit(index, bar)
            self._mark(index, bar)
            visible = visible.append_bar(bar)
            signals = decide(index, visible)
            if signals:
                self._accept_signals(index, bar, signals)
        self._finish(bars)
        self._result.max_closed_drawdown = self._max_drawdown
        self._result.max_intrabar_drawdown = self._max_mark_drawdown
        return self._result

    # ---- pending entry ----------------------------------------------------
    def _process_pending(self, index: int, bar: SessionBar) -> None:
        if self._pending_signal is None or self._position is not None:
            return
        signal, signal_index, signal_bar = self._pending_signal
        if self.execution.mode == "signal_close":
            return  # already filled in _accept_signals on the signal bar
        if index <= signal_index:
            return
        if not self._signal_session_contains(signal, bar.timestamp):
            self._result.expiries.append(_skipped(signal, "session_cutoff"))
            self._pending_signal = None
            return
        expired_reason = self._expiry_reason(signal_bar, bar, index - signal_index)
        if expired_reason:
            self._result.expiries.append(_skipped(signal, expired_reason))
            self._pending_signal = None
            return
        self._open(signal, entry_time=bar.timestamp, reference=bar.open, entry_bar=index)
        self._pending_signal = None

    def _expiry_reason(self, signal_bar: SessionBar, bar: SessionBar, gap_bars: int) -> str | None:
        if gap_bars > self.execution.max_signal_hold_bars:
            return "gap_expired"
        expected = self.interval_seconds
        actual = (bar.timestamp - signal_bar.timestamp).total_seconds()
        if actual != expected:
            return "misaligned_next_bar"
        return None

    def _signal_session_contains(self, signal: Signal, when: datetime) -> bool:
        for window in self.sessions:
            if window.name != signal.session_name:
                continue
            return window.contains(when)
        return False

    # ---- exits ------------------------------------------------------------
    def _maybe_exit(self, index: int, bar: SessionBar) -> None:
        position = self._position
        if position is None:
            return
        if index == position.entry_bar and self.execution.mode == "signal_close":
            # The position was created at this bar's close; its range predates it.
            return
        if index == position.entry_bar:
            # next_open entry happened at this bar's open: touches after the open
            # are legitimate, but a gap can no longer be "opening" for this bar.
            self._touch_exit(position, bar)
            return
        gap = self._gap_exit(position, bar)
        if gap is not None:
            reference, reason, flags = gap
            self._close(position, bar, reference, reason, flags)
            return
        target_gap = self._target_gap(position, bar)
        if target_gap is not None and _touch_zone(position, bar):
            # The stop was also inside this bar's range: ordering is unknown, so
            # the stop-first rule wins instead of the more favourable gap.
            self._result.ambiguous_bars += 1
            self._close(
                position, bar, position.stop_price, "stop", ["ambiguous_exit", "target_gap"]
            )
            return
        if target_gap is not None:
            self._manage(position, bar)
            self._close(position, bar, target_gap, "target", ["gap_through_target"])
            return
        self._touch_exit(position, bar)
        if self._position is None:
            return
        if (
            self.execution.time_exit_bars is not None
            and index - position.entry_bar >= self.execution.time_exit_bars
        ):
            self._close(self._position, bar, bar.close, "time", [])

    def _touch_exit(self, position: _OpenPosition, bar: SessionBar) -> None:
        stop_touched = (
            bar.low <= position.stop_price
            if position.side == "long"
            else bar.high >= position.stop_price
        )
        target_touched = (
            bar.high >= position.target_price
            if position.side == "long"
            else bar.low <= position.target_price
        )
        level = position.milestone
        hit = level is not None and (
            bar.high >= level if position.side == "long" else bar.low <= level
        )
        if hit and not stop_touched:
            self._manage(position, bar)
        if stop_touched and (target_touched or hit):
            self._result.ambiguous_bars += 1
            self._close(position, bar, position.stop_price, "stop", ["ambiguous_exit"])
        elif stop_touched:
            self._close(position, bar, position.stop_price, "stop", [])
        elif target_touched:
            self._close(position, bar, position.target_price, "target", [])

    def _manage(self, p: _OpenPosition, bar: SessionBar) -> None:
        # Only after testing the original protective stop for this candle.
        level = p.milestone
        if level is None:
            return
        p.milestone = None
        if p.management in ("half", "half_be"):
            fill = self._fill_for(p.side, level, is_exit=True, quantity=p.quantity / 2)
            p.partial = (bar.timestamp, level, fill)
        if p.management in ("breakeven", "half_be"):
            p.stop_price = snap_to_tick(p.entry_price, self.economics.tick_size)

    def _gap_exit(
        self, position: _OpenPosition, bar: SessionBar
    ) -> tuple[float, str, list[str]] | None:
        """Opening gap through the stop fills at the worse of open and stop."""
        if position.side == "long" and bar.open <= position.stop_price:
            return min(bar.open, position.stop_price), "stop", ["gap_through_stop"]
        if position.side == "short" and bar.open >= position.stop_price:
            return max(bar.open, position.stop_price), "stop", ["gap_through_stop"]
        return None

    def _close(
        self,
        position: _OpenPosition,
        bar: SessionBar,
        reference: float,
        reason: str,
        flags: list[str],
    ) -> None:
        if position.management in ("breakeven", "half_be") and position.milestone is None:
            flags = [*flags, "breakeven_armed"]
        qty = position.quantity / 2 if position.partial else position.quantity
        fill = self._fill_for(position.side, reference, is_exit=True, quantity=qty)
        exit_spread, exit_slippage = self._usd(fill, qty)
        price, fees = fill.price, fill.fee_usd
        if position.partial:
            time, first_ref, first = position.partial
            spread, slip = self._usd(first, qty)
            exit_spread += spread
            exit_slippage += slip
            fees += first.fee_usd
            flags = [
                *flags,
                "half_exit",
                f"half_at={time.isoformat()}",
                f"half_price={first.price}",
                f"final_price={price}",
            ]
            reference = (reference + first_ref) / 2
            price = (price + first.price) / 2
        stop_fill = self._fill_for(
            position.side, position.original_stop, is_exit=True, quantity=position.quantity
        )
        realised = (
            abs(position.entry_price - stop_fill.price)
            * position.quantity
            * self.economics.multiplier
        )
        realised += position.entry_spread + position.entry_slippage + exit_spread + exit_slippage
        realised += position.entry_fee + fees
        trade = Trade(
            trade_index=len(self._result.trades) + 1,
            instrument_id=self.economics.instrument_id,
            model=position.model,
            side=position.side,
            session_name=position.session_name,
            session_date=position.session_date,
            signal_time=position.signal_time,
            entry_time=position.entry_time,
            exit_time=bar.timestamp,
            entry_reference=position.entry_reference,
            exit_reference=reference,
            entry_price=position.entry_price,
            exit_price=price,
            stop_price=position.original_stop,
            target_price=position.target_price,
            quantity=position.quantity,
            multiplier=self.economics.multiplier,
            entry_spread=position.entry_spread,
            entry_slippage=position.entry_slippage,
            exit_spread=exit_spread,
            exit_slippage=exit_slippage,
            fees=position.entry_fee + fees,
            planned_risk=position.planned_risk,
            planned_risk_with_costs=position.planned_risk_with_costs,
            realised_risk=max(realised, 0.0),
            exit_reason=reason,
            flags=flags,
            holding_bars=max(
                0, _bars_between(position.entry_time, bar.timestamp, self.interval_seconds)
            ),
            entry_flags=list(position.entry_flags),
        )
        self._result.trades.append(trade)
        self._equity += trade.net_pnl
        self._peak = max(self._peak, self._equity)
        self._max_drawdown = max(self._max_drawdown, self._peak - self._equity)
        self._result.closed_equity.append(
            {"time": bar.timestamp.isoformat(), "equity": round(self._equity, 8)}
        )
        self._position = None

    # ---- entries ----------------------------------------------------------
    def _accept_signals(self, index: int, bar: SessionBar, signals: list[Signal]) -> None:
        if self._position is not None or self._pending_signal is not None:
            for signal in signals:
                self._result.expiries.append(_skipped(signal, "already_in_position"))
            return
        signal = signals[0]
        if self.execution.mode == "signal_close":
            self._open(signal, entry_time=bar.timestamp, reference=bar.close, entry_bar=index)
            return
        self._pending_signal = (signal, index, bar)

    def _open(
        self, signal: Signal, *, entry_time: datetime, reference: float, entry_bar: int
    ) -> None:
        fill = self._fill_for(signal.side, reference, is_exit=False, quantity=1.0)
        stop = round_to_tick(
            signal.stop_price,
            self.economics.tick_size,
            side="long_stop" if signal.side == "long" else "short_stop",
            entry=fill.price,
        )
        target_reference = signal.target_price
        if self.execution.target_anchor == "entry":
            # Preserve the intended R multiple from the executed entry instead of
            # the decision close. The stop is untouched: it is a structural level.
            r_multiple = signal.metadata.get("target_r")
            if r_multiple:
                sign = 1.0 if signal.side == "long" else -1.0
                target_reference = fill.price + sign * float(r_multiple) * abs(fill.price - stop)
        target = round_to_tick(
            target_reference,
            self.economics.tick_size,
            side="long_target" if signal.side == "long" else "short_target",
            entry=fill.price,
        )
        if (signal.side == "long" and stop >= fill.price) or (
            signal.side == "short" and stop <= fill.price
        ):
            self._result.rejections.append(
                _rejected(signal, "entry_beyond_stop", signal_time=signal.signal_time)
            )
            return
        quantity, planned, planned_with_costs, reason = size_quantity(
            policy=self.sizing,
            economics=self.economics,
            entry_price=fill.price,
            stop_price=stop,
            costs=self.costs,
        )
        if reason is not None or quantity <= 0:
            self._result.rejections.append(
                _rejected(signal, reason or "zero_quantity", signal.signal_time)
            )
            return
        mode = signal.metadata.get("management", "fixed")
        level = None
        if mode != "fixed":
            long = signal.side == "long"
            level = snap_to_tick(
                fill.price + (1 if long else -1) * abs(fill.price - stop), self.economics.tick_size
            )
            if not (fill.price < level < target if long else target < level < fill.price):
                self._result.rejections.append(
                    _rejected(signal, "invalid_1r_level", signal.signal_time)
                )
                return
            if mode in ("half", "half_be"):
                steps = quantity / 2 / self.economics.quantity_step
                if (
                    quantity / 2 < self.economics.minimum_quantity
                    or abs(steps - round(steps)) > 1e-8
                ):
                    self._result.rejections.append(
                        _rejected(signal, "unsplittable_quantity", signal.signal_time)
                    )
                    return
                planned_with_costs += self.costs.fee_per_fill_usd
        self._position = _OpenPosition(
            original_stop=stop,
            management=mode,
            milestone=level,
            side=signal.side,
            model=signal.model,
            session_name=signal.session_name,
            session_date=signal.session_date,
            signal_time=signal.signal_time,
            entry_time=entry_time,
            entry_reference=reference,
            entry_price=fill.price,
            stop_price=stop,
            target_price=target,
            quantity=quantity,
            planned_risk=planned,
            planned_risk_with_costs=planned_with_costs,
            entry_spread=0.0,  # set below once quantity is known
            entry_slippage=0.0,
            entry_fee=fill.fee_usd,
            entry_bar=entry_bar,
            entry_flags=list(signal.flags),
        )
        entry_spread, entry_slippage = self._usd(
            self._fill_for(signal.side, reference, is_exit=False, quantity=quantity), quantity
        )
        self._position.entry_spread = entry_spread
        self._position.entry_slippage = entry_slippage

    # ---- pricing ----------------------------------------------------------
    def _fill_for(
        self, side: str, reference: float, *, is_exit: bool, quantity: float
    ) -> FillPrice:
        """Price one fill for the given position side (per-unit costs, USD fees)."""
        trade_side = (
            ("sell" if is_exit else "buy") if side == "long" else ("buy" if is_exit else "sell")
        )
        return fill_price(
            side=trade_side,
            reference=reference,
            costs=self.costs,
            multiplier=self.economics.multiplier,
            quantity=quantity,
            reference_is_bid_ask_mid=self.economics.price_basis not in ("bid", "ask"),
        )

    def _usd(self, fill: FillPrice, quantity: float) -> tuple[float, float]:
        """Convert a fill's per-unit price costs to USD for the trade ledger."""
        usd = self.economics.multiplier * quantity
        return fill.spread_per_unit * usd, fill.slippage_per_unit * usd

    def _target_gap(self, position: _OpenPosition, bar: SessionBar) -> float | None:
        """A bar that opens beyond the target fills at the open (better for us)."""
        if position.side == "long" and bar.open >= position.target_price:
            return max(bar.open, position.target_price)
        if position.side == "short" and bar.open <= position.target_price:
            return min(bar.open, position.target_price)
        return None

    # ---- mark-to-market ---------------------------------------------------
    def _mark(self, index: int, bar: SessionBar) -> None:
        """Track intrabar (mark-to-market) drawdown separately from closed equity."""
        position = self._position
        if position is None:
            mark = self._equity
            self._mark_peak = max(self._mark_peak, mark)
            return
        worst = bar.low if position.side == "long" else bar.high
        sign = 1.0 if position.side == "long" else -1.0
        unrealised = (
            (worst - position.entry_price) * sign * position.quantity * self.economics.multiplier
        )
        if position.partial:
            first = position.partial[2]
            unrealised += (
                first.price - worst
            ) * sign * position.quantity / 2 * self.economics.multiplier - first.fee_usd
        unrealised -= position.entry_spread + position.entry_slippage + position.entry_fee
        mark = self._equity + unrealised
        self._mark_peak = max(self._mark_peak, mark)
        self._max_mark_drawdown = max(self._max_mark_drawdown, self._mark_peak - mark)

    # ---- end of run -------------------------------------------------------
    def _finish(self, bars: Sequence[SessionBar]) -> None:
        if self._pending_signal is not None:
            signal, _index, _bar = self._pending_signal
            self._result.expiries.append(_skipped(signal, "end_of_data"))
            self._pending_signal = None
        if self._position is None or not bars:
            return
        if self.execution.end_of_data == "leave_open":
            self._result.open_position = {
                "side": self._position.side,
                "model": self._position.model,
                "entry_time": self._position.entry_time.isoformat(),
                "entry_price": self._position.entry_price,
                "quantity": self._position.quantity / (2 if self._position.partial else 1),
                "stop_price": self._position.stop_price,
                "target_price": self._position.target_price,
            }
            return
        last = bars[-1]
        self._close(self._position, last, last.close, "end_of_data", ["end_of_data"])


def _touch_zone(position: _OpenPosition, bar: SessionBar) -> bool:
    """True when the stop price lies within this bar's traded range."""
    return bar.low <= position.stop_price <= bar.high


def _skipped(signal: Signal, reason: str) -> dict[str, Any]:
    return {
        "model": signal.model,
        "side": signal.side,
        "signal_time": signal.signal_time.isoformat(),
        "session_name": signal.session_name,
        "session_date": signal.session_date,
        "reason": reason,
    }


def _rejected(signal: Signal, reason: str, signal_time: datetime) -> dict[str, Any]:
    return {
        "model": signal.model,
        "side": signal.side,
        "signal_time": signal_time.isoformat(),
        "session_name": signal.session_name,
        "session_date": signal.session_date,
        "reason": reason,
    }


def _bars_between(start: datetime, end: datetime, interval_seconds: int) -> int:
    delta = (end.astimezone(UTC) - start.astimezone(UTC)).total_seconds()
    return int(delta // interval_seconds)


def _round(value: float) -> float:
    return round(value, 8)


__all__ = [
    "EXECUTION_MODES",
    "EXIT_REASONS",
    "ExecutionPolicy",
    "InstrumentEconomics",
    "SIDES",
    "SIZING_MODES",
    "SessionBar",
    "SessionSimulator",
    "Signal",
    "SimulationResult",
    "SizingPolicy",
    "Trade",
    "round_to_tick",
    "size_quantity",
]
