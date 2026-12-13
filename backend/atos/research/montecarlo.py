"""Monte Carlo analysis over a closed-trade sequence (brief §2).

What this can and cannot say, stated once so no report overstates it:

* It **can** say how much the outcome depends on the *order* and *mix* of the
  trades that actually happened. Reshuffling (or resampling) the same trades
  shows the range of drawdowns and final equities consistent with this sample.
* It **cannot** say what would have happened in another market. A bootstrap of
  ten trades is ten trades, recombined.

Two schemes:

* ``shuffle`` — a permutation of the realised trades. Order changes, composition
  does not: this isolates path risk (how bad a drawdown this exact P&L could
  have looked).
* ``bootstrap`` — resample with replacement. Composition and order both change,
  which widens the interval to include "we happened to get a lucky mix".

Both are seeded and record the seed, so a report is reproducible.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import mean
from typing import Any

from atos.errors import ValidationError
from atos.research.evaluate import TradeOutcome


@dataclass(frozen=True)
class SimulationPath:
    """Summary of one resampled equity path."""

    final_equity: float
    max_drawdown: float
    max_losing_streak: int
    best_equity: float
    worst_equity: float


@dataclass(frozen=True)
class MonteCarloResult:
    """Distribution of path outcomes, with percentiles rather than a verdict."""

    scheme: str
    runs: int
    seed: int
    trades: int
    initial_equity: float
    mean_final: float | None
    median_final: float | None
    p05_final: float | None
    p95_final: float | None
    mean_max_drawdown: float | None
    p95_max_drawdown: float | None
    worst_max_drawdown: float | None
    mean_max_losing_streak: float | None
    worst_max_losing_streak: int | None
    probability_of_loss: float | None

    def to_dict(self) -> dict[str, Any]:
        def r(value: float | None) -> float | None:
            return None if value is None else round(value, 6)

        return {
            "scheme": self.scheme,
            "runs": self.runs,
            "seed": self.seed,
            "trades": self.trades,
            "initial_equity": self.initial_equity,
            "mean_final": r(self.mean_final),
            "median_final": r(self.median_final),
            "p05_final": r(self.p05_final),
            "p95_final": r(self.p95_final),
            "mean_max_drawdown": r(self.mean_max_drawdown),
            "p95_max_drawdown": r(self.p95_max_drawdown),
            "worst_max_drawdown": r(self.worst_max_drawdown),
            "mean_max_losing_streak": r(self.mean_max_losing_streak),
            "worst_max_losing_streak": self.worst_max_losing_streak,
            "probability_of_loss": r(self.probability_of_loss),
        }


def simulate(
    trades: Sequence[TradeOutcome],
    *,
    runs: int = 1000,
    seed: int = 7,
    scheme: str = "bootstrap",
    initial_equity: float = 0.0,
) -> MonteCarloResult:
    """Resample ``trades`` and summarise the resulting equity paths."""
    if scheme not in ("bootstrap", "shuffle"):
        raise ValidationError("scheme must be 'bootstrap' or 'shuffle'")
    if runs < 1:
        raise ValidationError("runs must be at least 1")

    ordered = list(trades)
    if not ordered:
        return MonteCarloResult(
            scheme=scheme,
            runs=runs,
            seed=seed,
            trades=0,
            initial_equity=initial_equity,
            mean_final=None,
            median_final=None,
            p05_final=None,
            p95_final=None,
            mean_max_drawdown=None,
            p95_max_drawdown=None,
            worst_max_drawdown=None,
            mean_max_losing_streak=None,
            worst_max_losing_streak=None,
            probability_of_loss=None,
        )

    pnls = [trade.net_pnl for trade in ordered]
    rng = random.Random(seed)
    paths = [
        _run_path(pnls, scheme=scheme, rng=rng, initial_equity=initial_equity) for _ in range(runs)
    ]

    finals = sorted(path.final_equity for path in paths)
    drawdowns = sorted(path.max_drawdown for path in paths)
    streaks = [path.max_losing_streak for path in paths]

    return MonteCarloResult(
        scheme=scheme,
        runs=runs,
        seed=seed,
        trades=len(ordered),
        initial_equity=initial_equity,
        mean_final=mean(finals),
        median_final=_percentile(finals, 0.5),
        p05_final=_percentile(finals, 0.05),
        p95_final=_percentile(finals, 0.95),
        mean_max_drawdown=mean(drawdowns),
        p95_max_drawdown=_percentile(drawdowns, 0.95),
        worst_max_drawdown=max(drawdowns) if drawdowns else None,
        mean_max_losing_streak=mean(streaks) if streaks else None,
        worst_max_losing_streak=max(streaks) if streaks else None,
        probability_of_loss=sum(1 for value in finals if value < initial_equity) / len(finals),
    )


def _run_path(
    pnls: Sequence[float], *, scheme: str, rng: random.Random, initial_equity: float
) -> SimulationPath:
    if scheme == "shuffle":
        sequence = list(pnls)
        rng.shuffle(sequence)
    else:
        sequence = [pnls[rng.randrange(len(pnls))] for _ in range(len(pnls))]

    equity = initial_equity
    peak = initial_equity
    worst_drawdown = 0.0
    streak = 0
    worst_streak = 0
    best = equity
    worst = equity
    for value in sequence:
        equity += value
        peak = max(peak, equity)
        worst_drawdown = max(worst_drawdown, peak - equity)
        best = max(best, equity)
        worst = min(worst, equity)
        if value < 0:
            streak += 1
            worst_streak = max(worst_streak, streak)
        else:
            streak = 0
    return SimulationPath(
        final_equity=equity,
        max_drawdown=worst_drawdown,
        max_losing_streak=worst_streak,
        best_equity=best,
        worst_equity=worst,
    )


def _percentile(sorted_values: Sequence[float], fraction: float) -> float | None:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = fraction * (len(sorted_values) - 1)
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def compare_schemes(
    trades: Sequence[TradeOutcome],
    *,
    runs: int = 1000,
    seed: int = 7,
) -> dict[str, Any]:
    """Both schemes side by side.

    The gap between them is informative: if shuffling the realised trades yields
    a much better worst case than resampling them, the sample contains a few
    outsized winners and the strategy depends on them.
    """
    return {
        "shuffle": simulate(trades, runs=runs, seed=seed, scheme="shuffle").to_dict(),
        "bootstrap": simulate(trades, runs=runs, seed=seed, scheme="bootstrap").to_dict(),
    }
