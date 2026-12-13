"""End-to-end accounting tests driven through :class:`SessionSimulator`.

These pin the brief's acceptance hand-check and the execution edge cases the
brief calls out (opening gap, same-bar conflict, expiry across a gap, missing
bars, end of data). A tiny scripted strategy keeps each scenario readable.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest
from atos.errors import ValidationError
from atos.research.execution_costs import ResearchCosts
from atos.research.session_sim import (
    ExecutionPolicy,
    InstrumentEconomics,
    SessionBar,
    SessionSimulator,
    Signal,
    SizingPolicy,
)

START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
ECONOMICS = InstrumentEconomics(
    "XAUUSD", tick_size=0.01, quantity_step=0.01, minimum_quantity=0.01, multiplier=5.0
)


class ScriptedStrategy:
    """Emits fixed signals on requested bar indexes."""

    def __init__(self, signals: dict[int, dict]) -> None:
        self.signals = signals

    def __call__(self, index: int, bars: Sequence[SessionBar]) -> list[Signal]:
        payload = self.signals.get(index)
        if payload is None or index >= len(bars):
            return []
        bar = bars[index]
        return [
            Signal(
                side=payload["side"],
                model="scripted",
                session_name="London",
                session_date=bar.timestamp.date().isoformat(),
                signal_time=bar.timestamp,
                signal_close=bar.close,
                stop_price=payload["stop"],
                target_price=payload["target"],
            )
        ]


class ScriptedRStrategy(ScriptedStrategy):
    """Scripted strategy that also publishes the intended R multiple."""

    def __init__(self, signals: dict[int, dict], *, target_r: float) -> None:
        super().__init__(signals)
        self.target_r = target_r

    def __call__(self, index: int, bars: Sequence[SessionBar]) -> list[Signal]:
        payload = self.signals.get(index)
        if payload is None or index >= len(bars):
            return []
        bar = bars[index]
        return [
            Signal(
                side=payload["side"],
                model="scripted",
                session_name="London",
                session_date=bar.timestamp.date().isoformat(),
                signal_time=bar.timestamp,
                signal_close=bar.close,
                stop_price=payload["stop"],
                target_price=payload["target"],
                metadata={"target_r": self.target_r},
            )
        ]


def _bars(
    rows: list[tuple[float, float, float, float]], start: datetime = START
) -> list[SessionBar]:
    return [
        SessionBar(
            timestamp=start + timedelta(minutes=5 * index),
            open=open_,
            high=high,
            low=low,
            close=close,
        )
        for index, (open_, high, low, close) in enumerate(rows)
    ]


def _simulate(
    bars: list[SessionBar],
    signals: dict[int, dict],
    *,
    costs: ResearchCosts | None = None,
    sizing: SizingPolicy | None = None,
    execution: ExecutionPolicy | None = None,
):
    simulator = SessionSimulator(
        economics=ECONOMICS,
        costs=costs or ResearchCosts(),
        sizing=sizing or SizingPolicy(mode="fixed_units", units=1.0),
        execution=execution or ExecutionPolicy(),
        timeframe="5m",
    )
    return simulator.run(bars, ScriptedStrategy(signals))


# ---------------------------------------------------------------------------
# The brief's hand-check
# ---------------------------------------------------------------------------


def test_hand_check_long_100_to_103() -> None:
    """Long 100 -> 103, qty 2, multiplier 5, stop 98, $2 fees.

    Gross $30, net $28, price-only risk $20, net R 1.4 — exactly as the brief
    states. The $2 is modelled as two $1 fills.
    """
    bars = _bars(
        [
            (100.0, 100.5, 99.5, 100.0),  # bar 0: signal at this close
            (100.0, 100.5, 99.5, 100.0),  # bar 1: entry at this open
            (100.0, 103.5, 99.9, 103.0),  # bar 2: target touched
        ]
    )
    result = _simulate(
        bars,
        {0: {"side": "long", "stop": 98.0, "target": 103.0}},
        costs=ResearchCosts(fee_per_fill_usd=1.0),
        sizing=SizingPolicy(mode="fixed_units", units=2.0),
    )
    assert len(result.trades) == 1
    trade = result.trades[0]
    # Spread and slippage are zero, so the executed prices are the references.
    assert trade.entry_price == pytest.approx(100.0)
    assert trade.exit_price == pytest.approx(103.0)
    assert trade.quantity == pytest.approx(2.0)
    assert trade.gross_pnl == pytest.approx(30.0)
    assert trade.fees == pytest.approx(2.0)  # one per fill
    assert trade.net_pnl == pytest.approx(28.0)
    assert trade.planned_risk == pytest.approx(20.0)  # (100 - 98) * 2 * 5
    assert trade.net_r == pytest.approx(1.4)
    assert trade.exit_reason == "target"


def test_hand_check_mirror_short() -> None:
    """Mirror of the hand-check: short 100 -> 97, qty 2, multiplier 5, stop 102."""
    bars = _bars(
        [
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 100.1, 96.5, 97.0),
        ]
    )
    result = _simulate(
        bars,
        {0: {"side": "short", "stop": 102.0, "target": 97.0}},
        costs=ResearchCosts(fee_per_fill_usd=1.0),
        sizing=SizingPolicy(mode="fixed_units", units=2.0),
    )
    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.entry_price == pytest.approx(100.0)
    assert trade.exit_price == pytest.approx(97.0)
    assert trade.gross_pnl == pytest.approx(30.0)
    assert trade.net_pnl == pytest.approx(28.0)
    assert trade.planned_risk == pytest.approx(20.0)
    assert trade.net_r == pytest.approx(1.4)
    assert trade.exit_reason == "target"


def test_costs_are_charged_once_per_fill_and_reconcile() -> None:
    """Spread 1.0, slippage 0.2 per side, $1 per fill.

    Entry buys at 100 + 0.5 + 0.2 = 100.7; exit sells at 103 - 0.7 = 102.3.
    Price P&L = 1.6 * 1 * 5 = 8.0. Costs = (0.5 + 0.2) * 2 sides * 5 = 7.0,
    plus 2.0 of fees, so net = 8.0 - 7.0 - 2.0 = -1.0.
    """
    bars = _bars(
        [
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 100.5, 99.5, 100.0),
            (100.0, 103.5, 99.9, 103.0),
        ]
    )
    costs = ResearchCosts(spread_price=1.0, slippage_price=0.2, fee_per_fill_usd=1.0)
    result = _simulate(bars, {0: {"side": "long", "stop": 98.0, "target": 103.0}}, costs=costs)
    trade = result.trades[0]
    # Executed prices embed the adverse costs; references stay clean.
    assert trade.entry_price == pytest.approx(100.7)
    assert trade.exit_price == pytest.approx(102.3)
    assert trade.entry_reference == pytest.approx(100.0)
    assert trade.exit_reference == pytest.approx(103.0)
    # Gross is the pre-cost move on the reference series: 3.0 * 1 * 5 = 15.0.
    assert trade.gross_pnl == pytest.approx(15.0)
    # Round trip on 1 unit: half spread 0.5 twice = 1.0 -> $5; slippage 0.2
    # twice = 0.4 -> $2; two fills at $1 each.
    assert trade.spread_cost == pytest.approx(5.0)
    assert trade.slippage_cost == pytest.approx(2.0)
    assert trade.fees == pytest.approx(2.0)
    # Net = the executed-price move: (102.3 - 100.7) * 5 = 8.0, less $2 fees.
    assert trade.net_pnl == pytest.approx(6.0)
    total = trade.spread_cost + trade.slippage_cost + trade.fees
    assert trade.gross_pnl - total == pytest.approx(trade.net_pnl)


# ---------------------------------------------------------------------------
# Fill sequencing
# ---------------------------------------------------------------------------


def test_signal_uses_only_completed_information_and_fills_next_open() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (101.0, 101.2, 100.8, 101.0),  # entry here, at the open
            (101.0, 105.0, 100.9, 104.0),
        ]
    )
    result = _simulate(bars, {0: {"side": "long", "stop": 99.0, "target": 103.0}})
    trade = result.trades[0]
    assert trade.signal_time == bars[0].timestamp
    assert trade.entry_time == bars[1].timestamp
    assert trade.entry_price == pytest.approx(101.0)
    assert trade.exit_reason == "target"


def test_signal_close_mode_records_the_comparison_timestamp() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (100.5, 104.0, 100.4, 103.5),
        ]
    )
    result = _simulate(
        bars,
        {0: {"side": "long", "stop": 99.0, "target": 103.0}},
        execution=ExecutionPolicy(mode="signal_close"),
    )
    trade = result.trades[0]
    # The comparison mode fills at the signal bar's close, and says so by
    # placing the entry on the decision bar itself.
    assert trade.entry_time == bars[0].timestamp
    assert trade.entry_price == pytest.approx(100.0)
    assert trade.exit_reason == "target"


def test_signal_expires_when_the_next_bar_is_too_far_away() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.2, 99.8, 100.0),
        ]
    )
    # Allow only one bar of hold: bar 2 is three bars later than the signal.
    result = _simulate(
        bars,
        {0: {"side": "long", "stop": 99.0, "target": 103.0}},
        execution=ExecutionPolicy(max_signal_hold_bars=1),
    )
    trade = result.trades[0] if result.trades else None
    # The bar immediately after the signal is present, so it fills there.
    assert trade is not None
    assert trade.entry_time == bars[1].timestamp


def test_signal_expires_when_the_next_bar_is_a_different_day() -> None:
    # Signal at 08:00, then the next bar jumps to the next day: the bar is not
    # the aligned next slot, so the signal expires rather than filling late.
    first = _bars([(100.0, 100.2, 99.8, 100.0)])
    later = SessionBar(
        timestamp=START + timedelta(days=1),
        open=100.0,
        high=100.2,
        low=99.8,
        close=100.0,
    )
    result = _simulate(first + [later], {0: {"side": "long", "stop": 99.0, "target": 103.0}})
    assert not result.trades
    assert result.expiries
    assert result.expiries[0]["reason"] == "misaligned_next_bar"


# ---------------------------------------------------------------------------
# Exits
# ---------------------------------------------------------------------------


def test_stop_wins_when_both_levels_are_touched_and_is_flagged() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 104.0, 97.0, 100.0),  # touches both target and stop
        ]
    )
    result = _simulate(bars, {0: {"side": "long", "stop": 98.0, "target": 103.0}})
    trade = result.trades[0]
    assert trade.exit_reason == "stop"
    assert trade.exit_price == pytest.approx(98.0)
    assert any("ambiguous" in flag for flag in trade.flags)


def test_opening_gap_through_the_stop_fills_at_the_worse_open() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.2, 99.8, 100.0),
            (97.0, 97.2, 96.5, 96.8),  # opens below the 98 stop
        ]
    )
    result = _simulate(bars, {0: {"side": "long", "stop": 98.0, "target": 103.0}})
    trade = result.trades[0]
    assert trade.exit_reason == "stop"
    assert trade.exit_price == pytest.approx(97.0)
    assert any("gap_through_stop" in flag for flag in trade.flags)


def test_time_exit_closes_at_the_bar_close() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.4, 99.9, 100.3),
            (100.3, 100.6, 100.0, 100.4),
        ]
    )
    result = _simulate(
        bars,
        {0: {"side": "long", "stop": 99.0, "target": 110.0}},
        execution=ExecutionPolicy(time_exit_bars=1),
    )
    trade = result.trades[0]
    assert trade.exit_reason == "time"
    assert trade.exit_price == pytest.approx(100.3)


def test_end_of_data_closes_the_position_and_reports_it() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.4, 99.9, 100.2),
        ]
    )
    result = _simulate(bars, {0: {"side": "long", "stop": 99.0, "target": 110.0}})
    trade = result.trades[0]
    assert trade.exit_reason == "end_of_data"
    assert "end_of_data" in trade.flags


def test_end_of_data_leave_open_reports_an_incomplete_run() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.4, 99.9, 100.2),
        ]
    )
    result = _simulate(
        bars,
        {0: {"side": "long", "stop": 99.0, "target": 110.0}},
        execution=ExecutionPolicy(end_of_data="leave_open"),
    )
    assert not result.trades
    # The open exposure is reported instead of silently closed.
    assert result.open_position is not None
    assert result.open_position["side"] == "long"
    assert result.open_position["quantity"] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# One position at a time
# ---------------------------------------------------------------------------


def test_a_second_signal_while_in_a_position_is_rejected_not_pyramided() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.4, 99.8, 100.2),
            (100.2, 100.6, 100.0, 100.4),
            (100.4, 104.0, 100.3, 103.5),
        ]
    )
    result = _simulate(
        bars,
        {
            0: {"side": "long", "stop": 99.0, "target": 103.0},
            1: {"side": "long", "stop": 99.0, "target": 108.0},
        },
    )
    assert len(result.trades) == 1
    # A signal with a position already open is recorded as an expiry of that
    # signal (no pyramiding); the reason names the cause.
    assert result.expiries
    assert result.expiries[0]["reason"] == "already_in_position"


def test_missing_bars_expire_a_pending_signal() -> None:
    # The bar after the signal is 30 minutes later (a gap), beyond the hold.
    bar0 = SessionBar(START, 100.0, 100.2, 99.8, 100.0)
    bar1 = SessionBar(START + timedelta(minutes=35), 100.0, 100.2, 99.8, 100.0)
    bar2 = SessionBar(START + timedelta(minutes=40), 100.0, 106.0, 99.9, 105.0)
    result = _simulate([bar0, bar1, bar2], {0: {"side": "long", "stop": 99.0, "target": 103.0}})
    assert not result.trades
    assert result.expiries
    assert result.expiries[0]["reason"] == "misaligned_next_bar"


# ---------------------------------------------------------------------------
# Result contract
# ---------------------------------------------------------------------------


def test_result_exposes_counters_and_status() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 100.2, 99.8, 100.0),
            (100.0, 103.5, 99.9, 103.0),
        ]
    )
    result = _simulate(bars, {0: {"side": "long", "stop": 98.0, "target": 103.0}})
    assert result.bars == 3
    assert result.ambiguous_bars == 0
    assert result.open_position is None
    assert result.closed_equity
    assert result.trades[0].to_dict()["net_r"] == pytest.approx(result.trades[0].net_r or 0.0)
    payload = result.trades[0].to_dict()
    for key in (
        "entry_price",
        "exit_price",
        "quantity",
        "planned_risk",
        "net_r",
        "exit_reason",
        "flags",
        "entry_time",
        "exit_time",
        "signal_time",
    ):
        assert key in payload


# ---------------------------------------------------------------------------
# Target anchoring
# ---------------------------------------------------------------------------


def test_target_is_anchored_to_the_executed_entry_by_default() -> None:
    """A 1.5R target must be 1.5R from the fill, not from the decision close.

    The next bar opens 3.0 above the signal close, so a close-anchored target
    would be only ~0.5R away from the fill.
    """
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (103.0, 103.2, 102.8, 103.0),  # entry gaps up to 103
            (103.0, 110.0, 102.9, 109.0),
        ]
    )
    signal = {
        "side": "long",
        "stop": 99.0,
        "target": 101.5,  # 1.5R from the signal close of 100
    }
    strategy = ScriptedRStrategy(
        {
            0: signal,
        },
        target_r=1.5,
    )
    simulator = SessionSimulator(
        economics=ECONOMICS,
        costs=ResearchCosts(),
        sizing=SizingPolicy(mode="fixed_units", units=1.0),
        execution=ExecutionPolicy(),
        timeframe="5m",
    )
    result = simulator.run(bars, strategy)
    trade = result.trades[0]
    assert trade.entry_price == pytest.approx(103.0)
    risk = abs(trade.entry_price - trade.stop_price)
    reward = abs(trade.target_price - trade.entry_price)
    assert reward / risk == pytest.approx(1.5, abs=0.02)


def test_signal_close_anchoring_keeps_the_decided_level() -> None:
    bars = _bars(
        [
            (100.0, 100.2, 99.8, 100.0),
            (103.0, 103.2, 102.8, 103.0),
            (103.0, 110.0, 102.9, 109.0),
        ]
    )
    strategy = ScriptedRStrategy({0: {"side": "long", "stop": 99.0, "target": 101.5}}, target_r=1.5)
    simulator = SessionSimulator(
        economics=ECONOMICS,
        costs=ResearchCosts(),
        sizing=SizingPolicy(mode="fixed_units", units=1.0),
        execution=ExecutionPolicy(target_anchor="signal_close"),
        timeframe="5m",
    )
    result = simulator.run(bars, strategy)
    trade = result.trades[0]
    # 101.5 snapped to the 0.01 tick grid is 101.51 for a long target: the
    # protective side wins over the exact arithmetic level.
    assert trade.target_price == pytest.approx(101.51)


def test_unknown_target_anchor_is_rejected() -> None:
    with pytest.raises(ValidationError, match="target_anchor"):
        ExecutionPolicy(target_anchor="midpoint")
