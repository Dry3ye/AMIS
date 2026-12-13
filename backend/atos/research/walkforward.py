"""Rolling walk-forward validation with an embargo (brief §2, ADR-005 §2).

A single train/test split answers one question once. Walk-forward asks it
repeatedly on moving windows, which is the only way to see whether a parameter
choice survives a change of regime rather than fitting the first window.

Two rules are structural here:

* **The optimiser never receives test bars.** Each fold hands the optimiser a
  scorer closed over the training slice only. There is no argument by which a
  fold could pass the whole series.
* **An embargo separates train from test.** If the strategy looks back N bars,
  the first N test bars are contaminated by training data. They are dropped from
  the *test* window (not from training), and the count is recorded.

The result keeps every fold's chosen parameters, so instability is visible: a
parameter that jumps between folds is fitting noise even if the aggregate score
looks fine.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from atos.errors import ValidationError
from atos.research.optimize import ParameterRange, SearchResult


@dataclass(frozen=True)
class Fold:
    """One train/test pair, expressed as bar index ranges (half-open)."""

    fold_index: int
    train_start: int
    train_end: int
    test_start: int
    test_end: int
    embargo: int = 0

    def __post_init__(self) -> None:
        if self.train_start >= self.train_end:
            raise ValidationError("fold train range is empty")
        if self.test_start >= self.test_end:
            raise ValidationError("fold test range is empty")
        if self.test_start < self.train_end:
            raise ValidationError("fold test range starts before training ends")
        if self.test_start < self.train_end + self.embargo:
            raise ValidationError("fold test range starts inside the embargo")

    @property
    def train_bars(self) -> int:
        return self.train_end - self.train_start

    @property
    def test_bars(self) -> int:
        return self.test_end - self.test_start

    def to_dict(self) -> dict[str, Any]:
        return {
            "fold_index": self.fold_index,
            "train": [self.train_start, self.train_end],
            "test": [self.test_start, self.test_end],
            "train_bars": self.train_bars,
            "test_bars": self.test_bars,
            "embargo": self.embargo,
        }


def rolling_folds(
    total_bars: int,
    *,
    train_bars: int,
    test_bars: int,
    step_bars: int | None = None,
    embargo: int = 0,
    anchored: bool = False,
) -> list[Fold]:
    """Build rolling folds over ``total_bars``.

    ``anchored=True`` keeps every train window starting at bar 0 (expanding);
    the default rolls a fixed-length window. ``step_bars`` defaults to
    ``test_bars``, i.e. folds that tile the tail without overlap.
    """
    if total_bars <= 0:
        raise ValidationError("total_bars must be positive")
    if train_bars <= 0 or test_bars <= 0:
        raise ValidationError("train_bars and test_bars must be positive")
    if embargo < 0:
        raise ValidationError("embargo cannot be negative")
    step = test_bars if step_bars is None else step_bars
    if step <= 0:
        raise ValidationError("step_bars must be positive")

    folds: list[Fold] = []
    train_start = 0
    index = 0
    while True:
        current_train_start = 0 if anchored else train_start
        # Anchored (expanding) folds grow the training window by ``step`` each
        # time; otherwise the window length is fixed and the start rolls.
        train_end = current_train_start + train_bars + (train_start if anchored else 0)
        test_start = train_end + embargo
        test_end = test_start + test_bars
        if test_end > total_bars:
            break
        folds.append(
            Fold(
                fold_index=index,
                train_start=current_train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
                embargo=embargo,
            )
        )
        train_start += step
        index += 1
    return folds


@dataclass(frozen=True)
class FoldResult:
    """One fold: what was searched, what won, and how it scored out of sample."""

    fold: Fold
    search: SearchResult
    test_score: float | None
    test_trades: int
    applied_parameters: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "fold": self.fold.to_dict(),
            "train_best_score": None
            if self.search.best is None or self.search.best.score is None
            else round(self.search.best.score, 8),
            "train_trials": self.search.attempted,
            "parameters": dict(self.applied_parameters),
            "test_score": None if self.test_score is None else round(self.test_score, 8),
            "test_trades": self.test_trades,
        }


@dataclass(frozen=True)
class WalkForwardResult:
    """Aggregate of every fold, with instability made explicit."""

    folds: tuple[FoldResult, ...]
    metric: str
    total_test_trades: int
    mean_test_score: float | None
    positive_folds: int
    parameter_stability: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "folds": [fold.to_dict() for fold in self.folds],
            "total_test_trades": self.total_test_trades,
            "mean_test_score": None
            if self.mean_test_score is None
            else round(self.mean_test_score, 8),
            "positive_folds": self.positive_folds,
            "parameter_stability": {
                name: round(value, 4) for name, value in self.parameter_stability.items()
            },
        }


# ``train_scorer(ranges) -> SearchResult``; ``test_score(params) -> (score, trades)``.
TrainSearcher = Callable[[Sequence[ParameterRange]], SearchResult]
TestScorer = Callable[[dict[str, float]], tuple[float | None, int]]


def walk_forward(
    ranges: Sequence[ParameterRange],
    *,
    train: TrainSearcher,
    test: TestScorer,
    folds: Sequence[Fold],
    metric: str = "expectancy_cash",
) -> WalkForwardResult:
    """Run the search on each fold and score the winner on that fold's test bars."""
    if not folds:
        raise ValidationError("walk-forward requires at least one fold")

    results: list[FoldResult] = []
    for fold in folds:
        search_result = train(ranges)
        best = search_result.best
        if best is None:
            results.append(
                FoldResult(fold=fold, search=search_result, test_score=None, test_trades=0)
            )
            continue
        parameters = dict(best.parameters)
        score, trades = test(parameters)
        results.append(
            FoldResult(
                fold=fold,
                search=search_result,
                test_score=score,
                test_trades=trades,
                applied_parameters=parameters,
            )
        )

    scores = [item.test_score for item in results if item.test_score is not None]
    stability = _parameter_stability(results)
    return WalkForwardResult(
        folds=tuple(results),
        metric=metric,
        total_test_trades=sum(item.test_trades for item in results),
        mean_test_score=(sum(scores) / len(scores)) if scores else None,
        positive_folds=sum(1 for value in scores if value > 0),
        parameter_stability=stability,
    )


def _parameter_stability(results: Sequence[FoldResult]) -> dict[str, float]:
    """Share of folds that chose the modal value, per parameter.

    1.0 means every fold agreed on that parameter; 0.5 means the search is
    effectively flipping a coin, and the aggregate score cannot be trusted even
    if it is positive.
    """
    by_parameter: dict[str, list[float]] = {}
    for item in results:
        for name, value in item.applied_parameters.items():
            by_parameter.setdefault(name, []).append(value)
    stability: dict[str, float] = {}
    for name, values in by_parameter.items():
        if not values:
            continue
        counts: dict[float, int] = {}
        for value in values:
            counts[value] = counts.get(value, 0) + 1
        stability[name] = max(counts.values()) / len(values)
    return stability


@dataclass(frozen=True)
class SealedHoldout:
    """A holdout that may be simulated once, and only once.

    ADR-005 §2 requires a "sealed, pre-registered, one-shot out-of-sample test".
    The seal is mechanical: the first ``open()`` records the attempt, and a
    second attempt raises. Two confirmations of the same hypothesis are not two
    confirmations — they are one confirmation after the first was seen, which is
    exploration wearing a confirmation's clothes.
    """

    label: str
    _attempts: int = 0
    _consumed: bool = False

    def open(self) -> None:
        if self._consumed:
            raise ValidationError(
                f"holdout '{self.label}' has already been evaluated; a confirmation is "
                "one-shot (ADR-005 §2). Register a new hypothesis version instead."
            )
        object.__setattr__(self, "_consumed", True)
        object.__setattr__(self, "_attempts", self._attempts + 1)

    @property
    def consumed(self) -> bool:
        return self._consumed

    def to_dict(self) -> dict[str, Any]:
        return {"label": self.label, "consumed": self._consumed, "attempts": self._attempts}


def split_by_time(
    timestamps: Sequence[datetime],
    *,
    fraction: float = 0.7,
    embargo_bars: int = 0,
) -> tuple[range, range]:
    """Split a series into a leading train range and a trailing test range.

    Half-open ranges over the *bar index*, never over wall-clock dates: a date
    split silently includes a partial session at the boundary.
    """
    if not 0 < fraction < 1:
        raise ValidationError("fraction must be between 0 and 1")
    ordered = list(timestamps)
    if any(later < earlier for earlier, later in zip(ordered, ordered[1:], strict=False)):
        raise ValidationError("timestamps must be sorted")
    cut = int(len(ordered) * fraction)
    test_start = cut + embargo_bars
    if test_start >= len(ordered):
        raise ValidationError("embargo consumes the whole test window")
    return range(0, cut), range(test_start, len(ordered))


def time_windows(
    series: Sequence[datetime], fold: Fold
) -> tuple[datetime, datetime, datetime, datetime]:
    """Resolve a fold's index ranges to half-open timestamps for the manifest."""
    return (
        series[fold.train_start],
        series[fold.train_end - 1] + (series[1] - series[0] if len(series) > 1 else timedelta()),
        series[fold.test_start],
        series[fold.test_end - 1] + (series[1] - series[0] if len(series) > 1 else timedelta()),
    )
