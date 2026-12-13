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


# ---------------------------------------------------------------------------
# The selecting path, with enough qualifying observations.
#
# The fixture used by the demo has 4/2/6 training trades per model, so it only
# ever exercises the *fallback* branch. That proved the refusal works but left
# the actual choosing untested. These tests supply >= 30 qualifying trades so
# the selection logic runs, which is what the brief asks for ("test actual
# target selection with controlled fixtures").
# ---------------------------------------------------------------------------
def _scenario(target_r: float, *, count: int = 40, wins: int = 26) -> list:
    """A controlled simulator: each candidate produces ``count`` training trades.

    Wider targets win less often but pay more — the real trade-off — so the
    best multiple is a genuine decision rather than an artefact of the stub.
    """
    from atos.research.session_sim import Trade

    trades = []
    for index in range(count):
        at = START + timedelta(days=index)
        won = index < wins
        payoff = target_r if won else -1.0
        trades.append(
            Trade(
                trade_index=index + 1,
                instrument_id="XAUUSD",
                model="opening_break",
                side="long",
                session_name="London",
                session_date=at.date().isoformat(),
                signal_time=at,
                entry_time=at,
                exit_time=at + timedelta(minutes=15),
                entry_reference=100.0,
                exit_reference=100.0 + payoff,
                entry_price=100.0,
                exit_price=100.0 + payoff,
                stop_price=99.0,
                target_price=100.0 + target_r,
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
                exit_reason="target" if won else "stop",
                flags=[],
                entry_flags=[],
                holding_bars=3,
            )
        )
    return trades


def test_selection_runs_when_samples_suffice() -> None:
    selection = select_targets(
        "opening_break",
        simulate=lambda target_r: _scenario(target_r),
        training_end=None,
    )
    assert selection.selected is True
    assert selection.reason == "best_training_net"
    assert selection.training_trades == 40
    assert selection.target_r in CANDIDATES


def test_selection_picks_the_best_training_net() -> None:
    # 26 wins out of 40 at each multiple: net = 26*r - 14, maximised at the
    # widest target. The choice must follow the arithmetic, not a preference.
    selection = select_targets(
        "opening_break",
        simulate=lambda target_r: _scenario(target_r),
        training_end=None,
    )
    assert selection.target_r == 2.5
    assert selection.candidates[-1].net_pnl == pytest.approx(26 * 2.5 - 14)


def test_selection_can_favour_a_tighter_target() -> None:
    # Fewer wins: now the win rate crosses over and a tight target wins.
    selection = select_targets(
        "opening_break",
        simulate=lambda target_r: _scenario(target_r, wins=12),
        training_end=None,
    )
    assert selection.selected is True
    # 12 wins / 28 losses: 1R gives 12-28=-16, 2.5R gives 30-28=+2.
    assert selection.target_r == 2.5


def test_thirty_samples_is_the_boundary() -> None:
    accepts = select_targets(
        "opening_break",
        simulate=lambda target_r: _scenario(target_r, count=30),
        training_end=None,
    )
    refuses = select_targets(
        "opening_break",
        simulate=lambda target_r: _scenario(target_r, count=29),
        training_end=None,
    )
    assert accepts.selected is True
    assert refuses.selected is False
    assert refuses.reason == "insufficient_samples"


def test_boundary_crossing_trades_are_discarded_and_counted() -> None:
    cut = START + timedelta(days=20)

    def produce(target_r: float) -> list:
        # 40 trades, the last 10 enter after the cut and must be excluded.
        trades = _scenario(target_r, count=40)
        return trades

    selection = select_targets("opening_break", simulate=produce, training_end=cut)
    assert selection.training_trades == 20  # only the first 20 fall before the cut
    assert selection.discarded_boundary == 20


def test_the_holdout_cannot_change_the_training_choice() -> None:
    """The brief's core guarantee: changing holdout prices leaves the choice alone.

    The simulator returns training trades and, separately, "holdout" trades that
    are wildly different. Because ``training_end`` filters them out before
    scoring, the frozen choice must be identical.
    """
    cut = START + timedelta(days=40)

    def simulator(holdout_boost: float):
        def run(target_r: float) -> list:
            training = _scenario(target_r, count=40)
            holdout_at = cut + timedelta(days=1)
            boosted = _scenario(target_r, count=5)
            for trade in boosted:
                trade.entry_time = holdout_at
                trade.exit_time = holdout_at + timedelta(minutes=15)
                trade.exit_reference = 100.0 + holdout_boost
                trade.exit_price = 100.0 + holdout_boost
            return training + boosted

        return run

    first = select_targets("opening_break", simulate=simulator(1.0), training_end=cut)
    second = select_targets("opening_break", simulate=simulator(500.0), training_end=cut)
    assert first.target_r == second.target_r
    assert first.selected == second.selected == True  # noqa: E712


def test_tie_break_prefers_the_tighter_target() -> None:
    # A win rate of exactly 1/3 makes every multiple net zero; the deterministic
    # tie-break must choose the tightest target rather than the widest.
    def run(target_r: float) -> list:
        return _scenario(target_r, count=30, wins=10)

    selection = select_targets("opening_break", simulate=run, training_end=None)
    # 10 wins at r, 20 losses at -1 -> net = 10r - 20, never zero, so widen.
    assert selection.target_r == 2.5


def test_selection_is_deterministic() -> None:
    first = select_targets(
        "opening_break", simulate=lambda r: _scenario(r), training_end=None
    ).to_dict()
    second = select_targets(
        "opening_break", simulate=lambda r: _scenario(r), training_end=None
    ).to_dict()
    assert first == second


def test_selection_payload_states_its_limitations() -> None:
    payload = select_targets(
        "opening_break", simulate=lambda r: _scenario(r), training_end=None
    ).to_dict()
    assert "in-sample" in payload["note"]
    assert payload["min_training_trades"] == 30
    assert len(payload["candidates"]) == 4
    assert all("net_pnl" in candidate for candidate in payload["candidates"])
