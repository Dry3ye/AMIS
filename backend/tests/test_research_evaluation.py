"""Evaluation, optimisation, walk-forward, Monte Carlo and cost sensitivity."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from atos.errors import ValidationError
from atos.research.evaluate import (
    TradeOutcome,
    bootstrap,
    daily_pnl,
    evaluate,
    outcomes_from_dicts,
    probability_of_profit,
)
from atos.research.montecarlo import compare_schemes, simulate
from atos.research.optimize import (
    ABSOLUTE_MAX_TRIALS,
    ParameterRange,
    grid_size,
    overfitting_ratio,
    search,
    superseded_indices,
)
from atos.research.pointintime import DataSplit, LookAheadError, PointInTimeView
from atos.research.sensitivity import rescore, resimulate
from atos.research.walkforward import (
    SealedHoldout,
    rolling_folds,
    split_by_time,
    walk_forward,
)


def _trades(values=(-2.0, 5.0, -1.0, 3.0, -4.0), *, risk: float = 10.0) -> list[TradeOutcome]:
    return [
        TradeOutcome(net_pnl=value, risk=risk, session_date=f"2026-01-{5 + index:02d}")
        for index, value in enumerate(values)
    ]


class TestEvaluate:
    def test_basic_arithmetic(self) -> None:
        result = evaluate(_trades((-2.0, 5.0, -1.0, 3.0, -4.0)))
        assert result.trades == 5
        assert result.wins == 2
        assert result.losses == 3
        assert result.net_pnl == pytest.approx(1.0)
        assert result.gross_profit == pytest.approx(8.0)
        assert result.gross_loss == pytest.approx(-7.0)
        assert result.profit_factor == pytest.approx(8 / 7)
        assert result.win_rate == pytest.approx(0.4)

    def test_expectancy_in_cash_and_r(self) -> None:
        result = evaluate(_trades((10.0, -5.0), risk=10.0))
        assert result.expectancy_cash == pytest.approx(2.5)
        assert result.expectancy_r == pytest.approx(0.25)

    def test_scratch_trades_are_not_wins(self) -> None:
        result = evaluate(_trades((0.0, 5.0, -1.0)))
        assert result.scratches == 1
        assert result.wins == 1
        assert result.win_rate == pytest.approx(1 / 3)

    def test_empty_scores_as_undefined_not_zero(self) -> None:
        result = evaluate([])
        assert result.trades == 0
        assert result.profit_factor is None
        assert result.expectancy_cash is None
        assert result.win_rate is None

    def test_no_losses_makes_profit_factor_undefined(self) -> None:
        # An infinite PF is not a result; substituting a big number would rank
        # it above a genuinely good strategy.
        assert evaluate(_trades((1.0, 2.0))).profit_factor is None

    def test_max_drawdown_is_peak_to_trough(self) -> None:
        # Cumulative: 5, 2, 7 -> peak 7. Give a deeper path:
        result = evaluate(_trades((10.0, -6.0, -6.0, 4.0)))
        assert result.max_closed_drawdown == pytest.approx(12.0)

    def test_longest_losing_streak(self) -> None:
        result = evaluate(_trades((-1.0, -1.0, -1.0, 2.0, -1.0)))
        assert result.longest_losing_streak == 3

    def test_breakeven_win_rate_matches_the_payoff(self) -> None:
        result = evaluate(_trades((20.0, -10.0)))
        # average win 20, average loss 10 -> payoff 2 -> breakeven 1/3
        assert result.breakeven_win_rate == pytest.approx(1 / 3)

    def test_t_less_than_two_r_is_undefined(self) -> None:
        assert evaluate(_trades((5.0,))).stdev_r is None

    def test_serialises_undefined_values_as_null(self) -> None:
        payload = evaluate([]).to_dict()
        assert payload["profit_factor"] is None
        assert payload["win_rate"] is None

    def test_outcomes_from_report_rows(self) -> None:
        rows = [
            {"net_pnl": 4.0, "planned_risk": 2.0, "session_date": "2026-01-05"},
            {"net_pnl": -1.0, "planned_risk": 2.0, "signal_time": "2026-01-06T10:00:00+00:00"},
        ]
        outcomes = outcomes_from_dicts(rows)
        assert outcomes[0].r == pytest.approx(2.0)
        assert outcomes[1].session_date == "2026-01-06"

    def test_daily_pnl_groups_by_session(self) -> None:
        totals = daily_pnl(
            [
                TradeOutcome(net_pnl=2.0, session_date="2026-01-05"),
                TradeOutcome(net_pnl=-1.0, session_date="2026-01-05"),
            ]
        )
        assert list(totals.values()) == [pytest.approx(1.0)]


class TestBootstrap:
    def test_interval_brackets_the_point_estimate(self) -> None:
        result = bootstrap(_trades(tuple(range(-5, 6))), resamples=400, seed=1)
        interval = result.intervals[0]
        assert interval.low is not None and interval.high is not None
        assert interval.low <= interval.point <= interval.high

    def test_reproducible_for_a_fixed_seed(self) -> None:
        first = bootstrap(_trades(), resamples=200, seed=42).to_dict()
        second = bootstrap(_trades(), resamples=200, seed=42).to_dict()
        assert first == second

    def test_a_different_seed_moves_the_interval(self) -> None:
        first = bootstrap(_trades(tuple(range(-9, 10))), resamples=200, seed=1)
        second = bootstrap(_trades(tuple(range(-9, 10))), resamples=200, seed=2)
        assert first.intervals[0].low != second.intervals[0].low

    def test_empty_input_yields_undefined_intervals(self) -> None:
        result = bootstrap([])
        assert all(interval.point is None for interval in result.intervals)
        assert result.usable_samples == 0

    def test_day_scheme_resamples_sessions_not_trades(self) -> None:
        repeated = [
            TradeOutcome(net_pnl=2.0, session_date="2026-01-05"),
            TradeOutcome(net_pnl=-1.0, session_date="2026-01-05"),
            TradeOutcome(net_pnl=3.0, session_date="2026-01-06"),
        ]
        trade = bootstrap(repeated, scheme="trade", resamples=100)
        day = bootstrap(repeated, scheme="day", resamples=100)
        assert trade.usable_samples == 3
        assert day.usable_samples == 2

    def test_unknown_metric_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="unknown bootstrap metric"):
            bootstrap(_trades(), metrics=("sharpe",))

    def test_unknown_scheme_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="scheme must be"):
            bootstrap(_trades(), scheme="jackknife")

    def test_probability_of_profit_is_bounded(self) -> None:
        value = probability_of_profit(_trades(tuple(range(-5, 6))), resamples=200)
        assert value is not None and 0.0 <= value <= 1.0

    def test_probability_of_profit_empty(self) -> None:
        assert probability_of_profit([]) is None


class TestPointInTime:
    def test_reads_only_the_visible_prefix(self) -> None:
        view: PointInTimeView[int] = PointInTimeView([1, 2, 3, 4])
        view.advance_to(1)
        assert view.at(0) == 1
        assert view.at(1) == 2
        assert len(view) == 2

    def test_reading_the_future_raises(self) -> None:
        view: PointInTimeView[int] = PointInTimeView([1, 2, 3])
        view.advance_to(0)
        with pytest.raises(LookAheadError, match="in the future"):
            view.at(1)

    def test_the_cursor_cannot_rewind(self) -> None:
        view: PointInTimeView[int] = PointInTimeView([1, 2, 3])
        view.advance_to(2)
        with pytest.raises(LookAheadError, match="cannot move backwards"):
            view.advance_to(1)

    def test_cursor_past_the_end_raises(self) -> None:
        view: PointInTimeView[int] = PointInTimeView([1, 2])
        with pytest.raises(LookAheadError, match="past the end"):
            view.advance_to(5)

    def test_negative_reads_are_refused(self) -> None:
        view: PointInTimeView[int] = PointInTimeView([1, 2])
        view.advance_to(1)
        with pytest.raises(LookAheadError, match="negative"):
            view.at(-1)

    def test_latest_requires_a_visible_bar(self) -> None:
        view: PointInTimeView[int] = PointInTimeView([1])
        with pytest.raises(LookAheadError, match="no bar"):
            view.latest()

    def test_history_is_a_prefix_copy(self) -> None:
        view: PointInTimeView[int] = PointInTimeView([1, 2, 3])
        view.advance_to(2)
        assert list(view.history()) == [1, 2, 3]
        assert list(view) == [1, 2, 3]

    def test_accepts_a_generator_source(self) -> None:
        view: PointInTimeView[int] = PointInTimeView(iter([1, 2, 3]))  # type: ignore[arg-type]
        view.advance_to(2)
        assert view.at(2) == 3


class TestDataSplit:
    def test_rejects_overlapping_windows(self) -> None:
        with pytest.raises(ValidationError, match="at or after"):
            DataSplit(
                train_start=datetime(2026, 1, 1, tzinfo=UTC),
                train_end=datetime(2026, 1, 5, tzinfo=UTC),
                test_start=datetime(2026, 1, 4, tzinfo=UTC),
                test_end=datetime(2026, 1, 9, tzinfo=UTC),
            )

    def test_rejects_negative_embargo(self) -> None:
        with pytest.raises(ValidationError, match="embargo"):
            DataSplit(
                train_start=datetime(2026, 1, 1, tzinfo=UTC),
                train_end=datetime(2026, 1, 5, tzinfo=UTC),
                test_start=datetime(2026, 1, 6, tzinfo=UTC),
                test_end=datetime(2026, 1, 9, tzinfo=UTC),
                embargo=-1,
            )


class TestOptimiser:
    def _ranges(self) -> list[ParameterRange]:
        return [
            ParameterRange("body", 0.5, 0.7, 0.1),
            ParameterRange("buffer", 0.0, 0.2, 0.1),
        ]

    def test_grid_size_multiplies(self) -> None:
        assert grid_size(self._ranges()) == 3 * 3

    def test_searches_every_point(self) -> None:
        result = search(self._ranges(), lambda p: (p["body"] + p["buffer"], 10))
        assert result.attempted == 9
        assert result.complete
        assert result.best is not None

    def test_best_is_the_maximum(self) -> None:
        result = search(self._ranges(), lambda p: (p["body"] + p["buffer"], 1))
        assert result.best is not None
        assert result.best.parameters == {"body": 0.7, "buffer": 0.2}

    def test_minimising_objective(self) -> None:
        result = search(self._ranges(), lambda p: (p["body"] + p["buffer"], 1), objective="min")
        assert result.best is not None
        assert result.best.parameters == {"body": 0.5, "buffer": 0.0}

    def test_every_trial_is_kept(self) -> None:
        result = search(self._ranges(), lambda p: (p["body"], 1))
        assert len(result.trials) == 9
        assert [trial.trial_index for trial in result.trials] == list(range(9))

    def test_budget_stops_early_and_says_so(self) -> None:
        result = search(self._ranges(), lambda p: (p["body"], 1), max_trials=4)
        assert result.attempted == 4
        assert not result.complete
        assert result.stopped_reason == "trial_budget"
        assert result.combinations == 9

    def test_cancellation_is_reported(self) -> None:
        calls = {"n": 0}

        def should_stop() -> bool:
            calls["n"] += 1
            return calls["n"] > 2

        result = search(self._ranges(), lambda p: (p["body"], 1), should_stop=should_stop)
        assert not result.complete
        assert result.stopped_reason == "cancelled"
        assert result.attempted == 2

    def test_absolute_ceiling_protects_against_data_mining(self) -> None:
        with pytest.raises(ValidationError, match="exceeds the absolute ceiling"):
            search(self._ranges(), lambda p: (0.0, 0), max_trials=ABSOLUTE_MAX_TRIALS + 1)

    def test_oversized_grid_is_refused(self) -> None:
        wide = [ParameterRange("a", 0, 500, 1), ParameterRange("b", 0, 500, 1)]
        with pytest.raises(ValidationError, match="above the absolute ceiling"):
            search(wide, lambda p: (0.0, 0))

    def test_undefined_scores_are_recorded_not_dropped(self) -> None:
        result = search(self._ranges(), lambda p: (None, 0))
        assert len(result.trials) == 9
        assert all(trial.score is None for trial in result.trials)
        assert result.best is None
        assert not result.complete

    def test_invalid_objective(self) -> None:
        with pytest.raises(ValidationError, match="objective"):
            search(self._ranges(), lambda p: (0.0, 0), objective="best")

    def test_deterministic_ordering(self) -> None:
        first = search(self._ranges(), lambda p: (p["body"], 1)).to_dict()
        second = search(self._ranges(), lambda p: (p["body"], 1)).to_dict()
        assert first == second

    def test_superseded_excludes_the_winner(self) -> None:
        result = search(self._ranges(), lambda p: (p["body"], 1))
        superseded = superseded_indices(result)
        assert len(superseded) == 8
        assert result.best is not None
        assert result.best.trial_index not in superseded

    def test_overfitting_ratio_flags_a_spike(self) -> None:
        # One point far above the rest: exactly the shape of a lucky fit.
        values = iter([0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 50.0])
        result = search(self._ranges(), lambda p: (next(values), 1))
        ratio = overfitting_ratio(result)
        assert ratio is not None and ratio > 100

    def test_range_validation(self) -> None:
        with pytest.raises(ValidationError, match="step must be positive"):
            ParameterRange("x", 0, 1, 0)
        with pytest.raises(ValidationError, match="minimum exceeds maximum"):
            ParameterRange("x", 2, 1, 0.1)

    def test_duplicate_names_are_refused(self) -> None:
        with pytest.raises(ValidationError, match="unique"):
            search(
                [ParameterRange("x", 0, 1, 1), ParameterRange("x", 0, 1, 1)],
                lambda p: (0.0, 0),
            )

    def test_no_ranges_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="at least one parameter range"):
            search([], lambda p: (0.0, 0))


class TestWalkForward:
    def test_rolling_folds_respect_the_embargo(self) -> None:
        folds = rolling_folds(1000, train_bars=300, test_bars=100, embargo=5)
        assert len(folds) == 6
        for fold in folds:
            assert fold.test_start == fold.train_end + 5

    def test_anchored_folds_expand_training(self) -> None:
        folds = rolling_folds(600, train_bars=200, test_bars=100, anchored=True)
        # Anchored: every train window starts at bar 0 and grows by test_bars.
        assert all(fold.train_start == 0 for fold in folds)
        assert [fold.train_bars for fold in folds] == [200, 300, 400, 500]
        # A fold whose training window cannot grow any further must terminate the
        # loop rather than emitting an identical fold forever.
        assert len(folds) == 4

    def test_folds_never_overlap_train_and_test(self) -> None:
        for fold in rolling_folds(900, train_bars=300, test_bars=100, embargo=2):
            assert fold.test_start >= fold.train_end + 2

    def test_invalid_geometry_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="total_bars"):
            rolling_folds(0, train_bars=10, test_bars=10)
        with pytest.raises(ValidationError, match="positive"):
            rolling_folds(100, train_bars=0, test_bars=10)

    def test_walk_forward_scores_each_fold_out_of_sample(self) -> None:
        folds = rolling_folds(600, train_bars=200, test_bars=100)
        calls: list[dict[str, float]] = []

        def train(ranges):
            return search(ranges, lambda p: (p["x"] * 10, 5))

        def test(parameters):
            calls.append(parameters)
            return (parameters["x"], 3)

        result = walk_forward([ParameterRange("x", 0, 2, 1)], train=train, test=test, folds=folds)
        assert len(result.folds) == len(folds)
        assert result.total_test_trades == 3 * len(folds)
        assert len(calls) == len(folds)
        assert all(parameters == {"x": 2.0} for parameters in calls)

    def test_parameter_stability_detects_disagreement(self) -> None:
        folds = rolling_folds(600, train_bars=200, test_bars=100)
        counter = {"n": 0}

        def train(ranges):
            counter["n"] += 1
            target = 2.0 if counter["n"] % 2 else 0.0
            return search(ranges, lambda p: (1.0 if p["x"] == target else 0.0, 1))

        result = walk_forward(
            [ParameterRange("x", 0, 2, 1)],
            train=train,
            test=lambda p: (p["x"], 1),
            folds=folds,
        )
        assert result.parameter_stability["x"] == pytest.approx(0.5)

    def test_walk_forward_requires_folds(self) -> None:
        with pytest.raises(ValidationError, match="at least one fold"):
            walk_forward(
                [], train=lambda r: search(r, lambda p: (0.0, 0)), test=lambda p: (0.0, 0), folds=[]
            )

    def test_split_by_time_is_half_open_on_indices(self) -> None:
        series = [datetime(2026, 1, 5, tzinfo=UTC) + timedelta(minutes=i) for i in range(100)]
        train, test = split_by_time(series, fraction=0.7, embargo_bars=3)
        assert (train.start, train.stop) == (0, 70)
        assert (test.start, test.stop) == (73, 100)

    def test_split_requires_sorted_input(self) -> None:
        series = [datetime(2026, 1, 6, tzinfo=UTC), datetime(2026, 1, 5, tzinfo=UTC)]
        with pytest.raises(ValidationError, match="sorted"):
            split_by_time(series)

    def test_sealed_holdout_refuses_a_second_confirmation(self) -> None:
        holdout = SealedHoldout("H-2026-001-v1")
        holdout.open()
        assert holdout.consumed
        with pytest.raises(ValidationError, match="one-shot"):
            holdout.open()


class TestMonteCarlo:
    def test_reproducible(self) -> None:
        first = simulate(_trades(), runs=200, seed=9).to_dict()
        second = simulate(_trades(), runs=200, seed=9).to_dict()
        assert first == second

    def test_shuffle_preserves_the_total(self) -> None:
        # A permutation cannot change the sum, so every final equity is identical.
        result = simulate(_trades(), runs=100, seed=1, scheme="shuffle")
        assert result.p05_final == result.p95_final == pytest.approx(1.0)

    def test_bootstrap_widens_the_range(self) -> None:
        shuffled = simulate(_trades(tuple(range(-9, 10))), runs=500, seed=1, scheme="shuffle")
        sampled = simulate(_trades(tuple(range(-9, 10))), runs=500, seed=1, scheme="bootstrap")
        spread_shuffle = shuffled.p95_final - shuffled.p05_final
        spread_bootstrap = sampled.p95_final - sampled.p05_final
        assert spread_bootstrap is not None and spread_shuffle is not None
        assert spread_bootstrap >= spread_shuffle

    def test_drawdown_is_never_negative(self) -> None:
        result = simulate(_trades(), runs=100)
        assert result.worst_max_drawdown is not None
        assert result.worst_max_drawdown >= 0

    def test_probability_of_loss_is_bounded(self) -> None:
        result = simulate(_trades(tuple(range(-9, 1))), runs=300)
        assert result.probability_of_loss is not None
        assert 0.0 <= result.probability_of_loss <= 1.0

    def test_empty_input(self) -> None:
        result = simulate([])
        assert result.median_final is None
        assert result.trades == 0

    def test_invalid_scheme(self) -> None:
        with pytest.raises(ValidationError, match="scheme"):
            simulate(_trades(), scheme="jackknife")

    def test_compare_schemes_returns_both(self) -> None:
        payload = compare_schemes(_trades(), runs=50)
        assert set(payload) == {"shuffle", "bootstrap"}


def _cost_rows() -> list[dict[str, object]]:
    return [
        {
            "net_pnl": net,
            "gross_pnl": net + 2.0,
            "planned_risk": 10.0,
            "spread_cost": 0.8,
            "slippage_cost": 0.4,
            "fees": 0.8,
            "session_date": "2026-01-05",
            "side": "long",
            "model": "opening_break",
        }
        for net in (5.0, -3.0, -4.0, 8.0)
    ]


class TestCostSensitivity:
    def test_scaling_costs_reduces_net_pnl(self) -> None:
        result = rescore(_cost_rows(), multipliers=(1.0, 2.0))
        base = result.base.evaluation.net_pnl
        doubled = result.scenarios[-1].evaluation.net_pnl
        # total cost per trade is 2.0; doubling removes 2.0 each
        assert doubled == pytest.approx(base - 2.0 * 4)

    def test_breakeven_multiplier_is_reported(self) -> None:
        result = rescore(_cost_rows())
        assert result.breakeven_multiplier is not None
        assert result.breakeven_multiplier > 1.0

    def test_a_trade_can_flip_from_win_to_loss(self) -> None:
        rows = [
            {
                "net_pnl": 1.0,
                "spread_cost": 1.0,
                "slippage_cost": 0.0,
                "fees": 0.0,
                "planned_risk": 10.0,
            }
        ]
        result = rescore(rows, multipliers=(1.0, 2.0))
        assert result.scenarios[-1].flipped_trades == 1

    def test_missing_cost_components_are_refused(self) -> None:
        # Silently treating unknown costs as zero would make any strategy look
        # robust to costs, which is the exact failure this test prevents.
        with pytest.raises(ValidationError, match="per-trade cost components"):
            rescore([{"net_pnl": 1.0}])

    def test_zero_costs_have_no_breakeven_point(self) -> None:
        rows = [{"net_pnl": 1.0, "spread_cost": 0.0, "slippage_cost": 0.0, "fees": 0.0}]
        assert rescore(rows).breakeven_multiplier is None

    def test_multipliers_must_be_positive(self) -> None:
        with pytest.raises(ValidationError, match="positive"):
            rescore(_cost_rows(), multipliers=(0.0,))

    def test_resimulation_is_labelled_differently(self) -> None:
        result = resimulate(_cost_rows(), lambda multiplier: _cost_rows(), multipliers=(1.0, 2.0))
        assert result.method == "resimulated"
        assert rescore(_cost_rows()).method == "rescored"

    def test_empty_trades_still_evaluate(self) -> None:
        result = rescore([], multipliers=(1.0, 2.0))
        assert result.base.evaluation.trades == 0
