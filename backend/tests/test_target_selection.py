"""Target selection: training-only, boundary-safe, honest about thin samples."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from atos.research.target_selection import (
    CANDIDATES,
    FALLBACK_TARGET_R,
    select_targets,
    with_target,
)
from atos.strat.session import SessionConfig

START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)


def _trade(at: datetime, net: float, *, hold: int = 3, model: str = "opening_break"):
    """A synthetic long whose *exit price* produces ``net`` (net is derived)."""
    from atos.research.session_sim import Trade

    return Trade(
        trade_index=1,
        instrument_id="XAUUSD",
        model=model,
        side="long",
        session_name="London",
        session_date=at.date().isoformat(),
        signal_time=at,
        entry_time=at,
        exit_time=at + timedelta(minutes=5 * hold),
        entry_reference=100.0,
        exit_reference=101.0,
        entry_price=100.0,
        exit_price=100.0 + net,
        stop_price=99.0,
        target_price=101.5,
        quantity=1.0,
        multiplier=1.0,
        entry_spread=0.0,
        entry_slippage=0.0,
        exit_spread=0.0,
        exit_slippage=0.0,
        fees=0.0,
        planned_risk=1.0,
        planned_risk_with_costs=1.0,
        realised_risk=1.0,
        exit_reason="target" if net > 0 else "stop",
        flags=[],
        entry_flags=[],
        holding_bars=hold,
    )


def test_candidates_are_the_brief_multiples() -> None:
    assert CANDIDATES == (1.0, 1.5, 2.0, 2.5)


def test_below_the_minimum_the_fallback_is_kept_and_flagged() -> None:
    """Two trades is not evidence; the module must say so rather than pick."""
    selection = select_targets(
        "opening_break",
        simulate=lambda target: [_trade(START, 1.0), _trade(START + timedelta(days=1), -1.0)],
        training_end=None,
        min_training_trades=30,
    )
    assert selection.selected is False
    assert selection.reason == "insufficient_samples"
    assert selection.target_r == FALLBACK_TARGET_R
    assert len(selection.candidates) == 4


def test_ties_prefer_the_tighter_target() -> None:
    """Identical net across multiples: give back less and recycle faster."""

    def simulate(target: float):
        return [_trade(START + timedelta(days=day), 1.0) for day in range(35)]

    selection = select_targets(
        "opening_break", simulate=simulate, training_end=None, min_training_trades=30
    )
    assert selection.target_r == 1.0


def test_selection_requires_enough_training_trades() -> None:
    def simulate(target: float):
        # Net scales with the multiple, so 2.5R is genuinely the best choice.
        return [_trade(START + timedelta(days=offset), target * 0.1) for offset in range(35)]

    selection = select_targets(
        "opening_break", simulate=simulate, training_end=None, min_training_trades=30
    )
    assert selection.selected is True
    assert selection.reason == "best_training_net"
    assert selection.training_trades == 35
    # Net scales linearly with the multiple here, so 2.5R genuinely wins.
    assert selection.target_r == 2.5


@pytest.mark.parametrize("target", CANDIDATES)
def test_each_candidate_is_simulated(target: float) -> None:
    seen: list[float] = []

    def simulate(value: float):
        seen.append(value)
        return []

    select_targets("opening_break", simulate=simulate, training_end=None)
    assert seen == list(CANDIDATES)


def test_trades_straddling_the_cut_are_discarded() -> None:
    """A trade that exits on the holdout has seen it, so it cannot inform training."""
    cut = START + timedelta(days=10)

    def simulate(target: float):
        return [
            _trade(START, 1.0),  # entirely before the cut
            _trade(cut - timedelta(minutes=10), 1.0, hold=6),  # straddles the cut
            _trade(cut + timedelta(days=1), 1.0),  # entirely after
        ]

    selection = select_targets(
        "opening_break", simulate=simulate, training_end=cut, min_training_trades=1
    )
    # Only the first trade is usable. The straddler and the holdout trade are
    # both discarded, and the straddler is the one that matters: it has seen the
    # holdout through its exit.
    assert selection.training_trades == 1
    assert selection.discarded_boundary == 2


def test_a_trade_exiting_exactly_at_the_cut_is_discarded() -> None:
    cut = START + timedelta(minutes=15)

    def simulate(target: float):
        return [_trade(START, 1.0, hold=3)]  # exits exactly at the cut

    selection = select_targets(
        "opening_break", simulate=simulate, training_end=cut, min_training_trades=1
    )
    assert selection.training_trades == 0
    assert selection.discarded_boundary == 1


def test_selection_never_reads_the_holdout() -> None:
    """Changing outcomes after the cut must not change the choice."""

    cut = START + timedelta(days=20)

    def make(after_cut_value: float):
        def simulate(target: float):
            training = [_trade(START + timedelta(days=day), target * 0.1) for day in range(31)]
            holdout = [_trade(cut + timedelta(days=day), after_cut_value) for day in range(5)]
            return training + holdout

        return simulate

    first = select_targets(
        "opening_break", simulate=make(999.0), training_end=cut, min_training_trades=30
    )
    second = select_targets(
        "opening_break", simulate=make(-999.0), training_end=cut, min_training_trades=30
    )
    assert first.target_r == second.target_r
    assert first.candidates == second.candidates


def test_scores_are_reported_per_candidate() -> None:
    selection = select_targets(
        "opening_break",
        simulate=lambda target: [_trade(START, 2.0), _trade(START + timedelta(days=1), -1.0)],
        training_end=None,
        min_training_trades=2,
    )
    payload = selection.to_dict()
    assert [row["target_r"] for row in payload["candidates"]] == list(CANDIDATES)
    best = max(payload["candidates"], key=lambda row: row["net_pnl"])
    assert best["trades"] == 2
    assert best["win_rate"] == 0.5
    assert "in-sample" in payload["note"]


def test_a_loss_only_model_never_looks_profitable() -> None:
    selection = select_targets(
        "sweep_reclaim",
        simulate=lambda target: [_trade(START + timedelta(days=day), -1.0) for day in range(40)],
        training_end=None,
        min_training_trades=30,
    )
    assert all(row.net_pnl < 0 for row in selection.candidates)


def test_with_target_copies_rather_than_mutates() -> None:
    config = SessionConfig(instrument_id="US30", target_r=1.5)
    updated = with_target(2.5, config)
    assert updated.target_r == 2.5
    assert config.target_r == 1.5
    assert updated.instrument_id == "US30"
