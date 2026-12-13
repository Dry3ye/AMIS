"""Cost and accounting tests for the session simulator.

The brief's acceptance hand-check lives here: long 100 -> 103, quantity 2,
multiplier 5, stop 98, $2 fees gives gross $30, net $28, price-only risk $20 and
net R 1.4. Its mirror short and the cost-reconciliation run pin the rest.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from atos.errors import ValidationError
from atos.research.execution_costs import ResearchCosts, fill_price
from atos.research.session_sim import (
    ExecutionPolicy,
    InstrumentEconomics,
    SessionBar,
    Signal,
    SizingPolicy,
    round_to_tick,
    size_quantity,
    snap_to_tick,
)

ECONOMICS = InstrumentEconomics(
    instrument_id="XAUUSD",
    tick_size=0.01,
    quantity_step=0.01,
    minimum_quantity=0.01,
    multiplier=5.0,
)


def _size(policy: SizingPolicy, entry: float, stop: float, costs: ResearchCosts = ResearchCosts()):
    return size_quantity(
        policy=policy,
        economics=ECONOMICS,
        entry_price=entry,
        stop_price=stop,
        costs=costs,
    )


# ---------------------------------------------------------------------------
# Costs
# ---------------------------------------------------------------------------


def test_costs_reject_negative_values() -> None:
    with pytest.raises(ValidationError, match="must not be negative"):
        ResearchCosts(spread_price=-0.1)
    with pytest.raises(ValidationError, match="must not be negative"):
        ResearchCosts(fee_per_fill_usd=-1.0)


def test_costs_reject_double_slippage_configuration() -> None:
    with pytest.raises(ValidationError, match="price units or bps"):
        ResearchCosts(slippage_price=0.1, slippage_bps=2.0)


def test_half_spread_and_slippage_helpers() -> None:
    costs = ResearchCosts(spread_price=0.30, slippage_price=0.05)
    assert costs.half_spread() == pytest.approx(0.15)
    assert costs.slip_per_unit(1000.0) == pytest.approx(0.05)
    bps = ResearchCosts(slippage_bps=10.0)
    assert bps.slip_per_unit(1000.0) == pytest.approx(1.0)
    assert costs.as_dict()["spread_price"] == pytest.approx(0.30)


def _fill(reference: float, side: str, costs: ResearchCosts, *, mid: bool = True):
    return fill_price(
        side=side,
        reference=reference,
        costs=costs,
        multiplier=1.0,
        quantity=1.0,
        reference_is_bid_ask_mid=mid,
    )


def test_fill_price_is_adverse_on_both_sides() -> None:
    costs = ResearchCosts(spread_price=0.30, slippage_price=0.05)
    buy = _fill(100.0, "buy", costs)
    sell = _fill(100.0, "sell", costs)
    # Buying pays up (half spread + slippage), selling receives less.
    assert buy.price == pytest.approx(100.20)
    assert sell.price == pytest.approx(99.80)
    assert buy.adverse_per_unit == pytest.approx(0.20)
    assert sell.adverse_per_unit == pytest.approx(0.20)
    assert buy.spread_per_unit == pytest.approx(0.15)
    assert buy.slippage_per_unit == pytest.approx(0.05)


def test_fill_price_does_not_double_charge_a_quote_dataset() -> None:
    costs = ResearchCosts(spread_price=0.30, slippage_price=0.05)
    buy = _fill(100.0, "buy", costs, mid=False)
    assert buy.price == pytest.approx(100.05)  # slippage only
    assert buy.spread_per_unit == 0.0


def test_fill_price_validates_its_inputs() -> None:
    with pytest.raises(ValidationError, match="side"):
        _fill(100.0, "long", ResearchCosts())
    with pytest.raises(ValidationError, match="positive"):
        fill_price(side="buy", reference=100.0, costs=ResearchCosts(), multiplier=1.0, quantity=0.0)


# ---------------------------------------------------------------------------
# Tick rounding and sizing
# ---------------------------------------------------------------------------


def test_snap_to_tick_rounds_to_nearest() -> None:
    assert snap_to_tick(2400.004, 0.01) == pytest.approx(2400.00)
    assert snap_to_tick(2400.006, 0.01) == pytest.approx(2400.01)
    assert snap_to_tick(1234.4, 1.0) == pytest.approx(1234.0)


def test_round_to_tick_snaps_without_an_entry() -> None:
    assert round_to_tick(99.999, 0.01, side="long_stop") == pytest.approx(100.00)
    assert round_to_tick(99.994, 0.01, side="long_stop") == pytest.approx(99.99)


def test_round_to_tick_keeps_protective_levels_behind_the_entry() -> None:
    # A long stop must stay below the entry even after snapping up to 100.00.
    assert round_to_tick(99.999, 0.01, side="long_stop", entry=100.0) == pytest.approx(99.99)
    # A long target must stay above the entry even after snapping down to 100.00.
    assert round_to_tick(100.001, 0.01, side="long_target", entry=100.0) == pytest.approx(100.01)
    # Mirrors for a short.
    assert round_to_tick(100.001, 0.01, side="short_stop", entry=100.0) == pytest.approx(100.01)
    assert round_to_tick(99.999, 0.01, side="short_target", entry=100.0) == pytest.approx(99.99)


@pytest.mark.parametrize("units", [1.0, 2.0])
def test_size_quantity_fixed_units_ignores_risk(units: float) -> None:
    quantity, planned_risk, with_costs, reason = _size(
        SizingPolicy(mode="fixed_units", units=units), entry=100.0, stop=98.0
    )
    assert reason is None
    assert quantity == pytest.approx(units)
    # Planned risk is |entry - stop| * multiplier * quantity.
    assert planned_risk == pytest.approx(2.0 * 5.0 * units)
    assert with_costs >= planned_risk


def test_size_quantity_risk_mode_rounds_down_to_step() -> None:
    # Risk budget 100, per-unit risk 2 * 5 = 10 -> 10 units exactly.
    quantity, planned_risk, _with_costs, reason = _size(
        SizingPolicy(mode="fixed_risk", risk_usd=100.0), entry=100.0, stop=98.0
    )
    assert reason is None
    # Step 0.01 over a 2.00 distance would give 10.00 units of a 10.00 loss.
    assert quantity == pytest.approx(10.0)
    assert planned_risk == pytest.approx(100.0)


def test_size_quantity_risk_mode_never_rounds_up() -> None:
    # 105 / 10 = 10.5 -> floored to the 0.01 step (10.50) then to 10.50 units,
    # whose planned risk is 105.00. Nothing rounds *up* past the budget.
    quantity, planned_risk, _with_costs, _reason = _size(
        SizingPolicy(mode="fixed_risk", risk_usd=105.0), entry=100.0, stop=98.0
    )
    assert quantity == pytest.approx(10.5)
    assert planned_risk == pytest.approx(105.0)


def test_size_quantity_includes_per_unit_costs_in_the_risk() -> None:
    # Price loss is still 10.00 per unit, but sizing budgets the round-trip
    # costs: 2 * (0.5 + 0.5) * 5 = 10.00 extra, so 100 / 20 = 5 units.
    quantity, planned_risk, _with_costs, _reason = _size(
        SizingPolicy(mode="fixed_risk", risk_usd=100.0),
        entry=100.0,
        stop=98.0,
        costs=ResearchCosts(spread_price=1.0, slippage_price=0.5),
    )
    assert quantity == pytest.approx(5.0)
    assert planned_risk == pytest.approx(50.0)


def test_size_quantity_rejects_below_minimum() -> None:
    tiny = InstrumentEconomics(
        instrument_id="XAUUSD",
        tick_size=0.01,
        quantity_step=1.0,
        minimum_quantity=1.0,
        multiplier=5.0,
    )
    quantity, planned_risk, _with_costs, reason = size_quantity(
        policy=SizingPolicy(mode="fixed_risk", risk_usd=0.01),
        economics=tiny,
        entry_price=100.0,
        stop_price=98.0,
        costs=ResearchCosts(),
    )
    assert quantity == 0.0
    assert planned_risk == 0.0
    assert reason == "below_minimum_quantity"


def test_size_quantity_caps_exposure() -> None:
    quantity, _planned, _with_costs, reason = _size(
        SizingPolicy(mode="fixed_risk", risk_usd=1_000_000.0, max_exposure_units=5.0),
        entry=100.0,
        stop=99.0,
    )
    assert reason is None
    assert quantity == pytest.approx(5.0)


def test_size_quantity_rejects_fixed_units_above_the_exposure_cap() -> None:
    quantity, _planned, _with_costs, reason = _size(
        SizingPolicy(mode="fixed_units", units=10.0, max_exposure_units=5.0),
        entry=100.0,
        stop=99.0,
    )
    assert quantity == 0.0
    assert reason == "exposure_cap"


def test_size_quantity_rejects_a_zero_distance_stop() -> None:
    quantity, _planned, _with_costs, reason = _size(
        SizingPolicy(mode="fixed_risk", risk_usd=100.0), entry=100.0, stop=100.0
    )
    assert quantity == 0.0
    assert reason == "invalid_stop_distance"


# ---------------------------------------------------------------------------
# Policy validation
# ---------------------------------------------------------------------------


def test_sizing_and_execution_policies_validate_their_modes() -> None:
    with pytest.raises(ValidationError, match="sizing mode"):
        SizingPolicy(mode="kelly")
    with pytest.raises(ValidationError, match="execution mode"):
        ExecutionPolicy(mode="next_close")
    with pytest.raises(ValidationError, match="stop-first"):
        ExecutionPolicy(ambiguous_exit="target_first")
    with pytest.raises(ValidationError, match="end_of_data"):
        ExecutionPolicy(end_of_data="ignore")


def test_instrument_economics_rejects_bad_units() -> None:
    with pytest.raises(ValidationError, match="tick_size"):
        InstrumentEconomics("XAUUSD", 0.0, 0.01, 0.01, 1.0)
    with pytest.raises(ValidationError, match="price basis"):
        InstrumentEconomics("XAUUSD", 0.01, 0.01, 0.01, 1.0, price_basis="vwap")


# ---------------------------------------------------------------------------
# Session bars / signals
# ---------------------------------------------------------------------------


def test_session_bar_rejects_inconsistent_ohlc() -> None:
    with pytest.raises(ValidationError, match="OHLC"):
        SessionBar(
            timestamp=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            open=100.0,
            high=99.0,
            low=98.0,
            close=100.0,
        )


def test_signal_rejects_an_inverted_stop_and_target() -> None:
    with pytest.raises(ValidationError, match="long stop"):
        Signal(
            side="long",
            model="opening_break",
            session_name="London",
            session_date="2026-01-05",
            signal_time=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
            signal_close=100.0,
            stop_price=104.0,
            target_price=102.0,
        )
