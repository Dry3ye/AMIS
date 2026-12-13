"""Bounded parameter optimisation with a full trial ledger (ADR-005 §4).

ADR-005 §4: "all trials are logged; promotion review sees full trial history,
not the best run". That single sentence decides this module's design. It is
therefore not a maximiser that returns the best parameters; it is a search that
*returns everything it tried*, with the best marked.

Bounds are mandatory and enforced per-trial, not per-range:

* a declared ``ParameterRange`` is a closed interval with a step;
* the number of combinations is computed up front and compared against
  ``max_trials`` *before* any simulation runs, so a careless grid cannot quietly
  take a day;
* each trial records its index, parameters, score and whether it was
  superseded, so "we tried 72 things and picked the best" is visible instead of
  implied.

The optimiser never sees the holdout: it is handed a ``score(parameters)``
callable that the caller has already closed over the training window. It cannot
widen its own scope, which is the structural half of preventing repeated
holdout optimisation.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from atos.errors import ValidationError

# A hard ceiling independent of the caller's budget. Exceeding it means the
# request is a mistake (or an attempt to data-mine) rather than a big grid.
ABSOLUTE_MAX_TRIALS = 2000


@dataclass(frozen=True)
class ParameterRange:
    """A closed numeric range sampled on a fixed step."""

    name: str
    minimum: float
    maximum: float
    step: float

    def __post_init__(self) -> None:
        if self.step <= 0:
            raise ValidationError(f"parameter '{self.name}' step must be positive")
        if self.minimum > self.maximum:
            raise ValidationError(f"parameter '{self.name}' minimum exceeds maximum")
        if not (self.minimum <= 0 <= self.maximum or self.minimum > 0):
            raise ValidationError(f"parameter '{self.name}' range is malformed")

    def values(self) -> tuple[float, ...]:
        count = int(round((self.maximum - self.minimum) / self.step)) + 1
        out = tuple(round(self.minimum + index * self.step, 10) for index in range(count))
        return tuple(value for value in out if value <= self.maximum + 1e-12)

    def __len__(self) -> int:
        return len(self.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "step": self.step,
            "values": len(self),
        }


@dataclass(frozen=True)
class Trial:
    """One fully-accounted search step."""

    trial_index: int
    parameters: Mapping[str, float]
    score: float | None
    metric: str
    trades: int = 0
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "trial_index": self.trial_index,
            "parameters": dict(self.parameters),
            "score": None if self.score is None else round(self.score, 8),
            "metric": self.metric,
            "trades": self.trades,
            "note": self.note,
        }


@dataclass(frozen=True)
class SearchResult:
    """Everything the search did, in order, plus the winner and the reason.

    ``complete`` is False when a budget or cancellation stopped the search
    early. A partial search still returns its trials: hiding them because the
    search was interrupted would be exactly the selective reporting ADR-005
    forbids.
    """

    metric: str
    objective: str
    trials: tuple[Trial, ...]
    best: Trial | None
    combinations: int
    max_trials: int
    complete: bool
    stopped_reason: str = ""
    ranges: tuple[ParameterRange, ...] = field(default=())

    @property
    def attempted(self) -> int:
        return len(self.trials)

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "objective": self.objective,
            "combinations": self.combinations,
            "max_trials": self.max_trials,
            "attempted": self.attempted,
            "complete": self.complete,
            "stopped_reason": self.stopped_reason,
            "ranges": [item.to_dict() for item in self.ranges],
            "best": None if self.best is None else self.best.to_dict(),
            "trials": [trial.to_dict() for trial in self.trials],
        }


# ``score`` receives the parameter mapping and returns (score, trade_count).
Scorer = Callable[[Mapping[str, float]], tuple[float | None, int]]


def grid_size(ranges: Sequence[ParameterRange]) -> int:
    total = 1
    for item in ranges:
        total *= len(item)
    return total


def combinations(ranges: Sequence[ParameterRange]) -> Iterator[dict[str, float]]:
    """Deterministic enumeration, first range varying slowest."""
    names = [item.name for item in ranges]
    if len(set(names)) != len(names):
        raise ValidationError("parameter names must be unique")
    for combination in itertools.product(*(item.values() for item in ranges)):
        yield dict(zip(names, combination, strict=True))


def search(
    ranges: Sequence[ParameterRange],
    score: Scorer,
    *,
    metric: str = "expectancy_cash",
    objective: str = "max",
    max_trials: int = 200,
    should_stop: Callable[[], bool] | None = None,
) -> SearchResult:
    """Evaluate every point of the grid, within a hard trial budget.

    ``objective`` is ``"max"`` or ``"min"``. Ties keep the earliest trial, so
    the ordering of the grid is part of the result and is recorded by index.
    """
    if objective not in ("max", "min"):
        raise ValidationError("objective must be 'max' or 'min'")
    if max_trials < 1:
        raise ValidationError("max_trials must be at least 1")
    if max_trials > ABSOLUTE_MAX_TRIALS:
        raise ValidationError(
            f"max_trials {max_trials} exceeds the absolute ceiling {ABSOLUTE_MAX_TRIALS}; "
            "more trials is not more rigour, it is multiple testing"
        )
    if not ranges:
        raise ValidationError("at least one parameter range is required")
    total = grid_size(ranges)
    if total > ABSOLUTE_MAX_TRIALS:
        raise ValidationError(
            f"grid has {total} combinations, above the absolute ceiling "
            f"{ABSOLUTE_MAX_TRIALS}; narrow the ranges"
        )

    trials: list[Trial] = []
    best: Trial | None = None
    complete = True
    stopped_reason = ""

    for index, parameters in enumerate(combinations(ranges)):
        if index >= max_trials:
            complete = False
            stopped_reason = "trial_budget"
            break
        if should_stop is not None and should_stop():
            complete = False
            stopped_reason = "cancelled"
            break
        value, trades = score(parameters)
        trial = Trial(
            trial_index=index,
            parameters=parameters,
            score=value,
            metric=metric,
            trades=trades,
            note="" if value is not None else "undefined_score",
        )
        trials.append(trial)
        if value is None:
            continue
        if (
            best is None
            or best.score is None
            or objective == "max"
            and value > best.score
            or objective == "min"
            and value < best.score
        ):
            best = trial

    if best is None and trials:
        stopped_reason = stopped_reason or "no_defined_scores"
        complete = False

    return SearchResult(
        metric=metric,
        objective=objective,
        trials=tuple(trials),
        best=best,
        combinations=total,
        max_trials=max_trials,
        complete=complete,
        stopped_reason=stopped_reason,
        ranges=tuple(ranges),
    )


def superseded_indices(result: SearchResult) -> list[int]:
    """Indices of trials dominated by the winner (all but the winner itself)."""
    if result.best is None:
        return [trial.trial_index for trial in result.trials]
    return [
        trial.trial_index for trial in result.trials if trial.trial_index != result.best.trial_index
    ]


def overfitting_ratio(result: SearchResult) -> float | None:
    """Best score over the median score.

    A grid whose best result is far above the typical point in the same grid is
    a grid that found noise. This number is the cheapest early warning of that,
    and reporting it costs one line.
    """
    scores = sorted(trial.score for trial in result.trials if trial.score is not None)
    if len(scores) < 3:
        return None
    median = scores[len(scores) // 2]
    if median == 0:
        return None
    best = result.best.score if result.best is not None else None
    if best is None:
        return None
    return best / median
