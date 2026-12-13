"""Target selection: choose one target-R per model from *training* bars only.

The brief requires 1R / 1.5R / 2R / 2.5R to be compared on a common observation
window, selected using completed training trades only, with boundary-crossing
samples discarded, the choice frozen before the holdout, the sample size shown,
and 1.5R retained when there are fewer than 30 training examples.

Design decision: candidates are compared by **re-simulating** the training window
at each multiple, not by re-pricing the recorded trades. Re-pricing would have to
assume how far price ran after the trade closed, which the trade ledger does not
record; a wider target changes which exit happens, and only a real simulation
knows that. Re-simulating is slower but it cannot be wrong about path.

The result is explicitly in-sample. It says which target paid best on the training
window. It is not a forward test, and the holdout is never consulted here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from atos.research.session_sim import Trade
from atos.strat.session.config import TARGET_UNITS

CANDIDATES: tuple[float, ...] = tuple(float(unit) for unit in TARGET_UNITS)
FALLBACK_TARGET_R = 1.5
MIN_TRAINING_TRADES = 30

# ``simulate`` takes the target multiple and returns the training-window trades.
Simulator = Callable[[float], list[Trade]]


@dataclass(frozen=True)
class TargetScore:
    """One candidate multiple evaluated over the training window."""

    target_r: float
    trades: int
    wins: int
    net_pnl: float
    gross_pnl: float
    win_rate: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_r": self.target_r,
            "trades": self.trades,
            "wins": self.wins,
            "net_pnl": round(self.net_pnl, 8),
            "gross_pnl": round(self.gross_pnl, 8),
            "win_rate": round(self.win_rate, 8),
        }


@dataclass(frozen=True)
class TargetSelection:
    """The frozen choice plus the evidence behind it."""

    model: str
    target_r: float
    selected: bool
    reason: str
    training_trades: int
    discarded_boundary: int
    candidates: tuple[TargetScore, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "target_r": self.target_r,
            "selected": self.selected,
            "reason": self.reason,
            "training_trades": self.training_trades,
            "discarded_boundary": self.discarded_boundary,
            "min_training_trades": MIN_TRAINING_TRADES,
            "candidates": [score.to_dict() for score in self.candidates],
            "note": (
                "Selected in-sample on completed training trades only. Not a forward "
                "test; the holdout must not be used to re-pick."
            ),
        }


def _score(target_r: float, trades: list[Trade]) -> TargetScore:
    wins = sum(1 for trade in trades if trade.net_pnl > 0)
    return TargetScore(
        target_r=target_r,
        trades=len(trades),
        wins=wins,
        net_pnl=sum(trade.net_pnl for trade in trades),
        gross_pnl=sum(trade.gross_pnl for trade in trades),
        win_rate=(wins / len(trades)) if trades else 0.0,
    )


def select_targets(
    model: str,
    *,
    simulate: Simulator,
    training_end: datetime | None,
    min_training_trades: int = MIN_TRAINING_TRADES,
    candidates: tuple[float, ...] = CANDIDATES,
    fallback_r: float = FALLBACK_TARGET_R,
) -> TargetSelection:
    """Pick one target multiple for one model, from training trades only.

    ``simulate(target_r)`` must run the model with that target and return the
    trades it produced. Trades that enter or exit on/after ``training_end`` are
    dropped: a straddling trade has seen the holdout.
    """
    scores: list[TargetScore] = []
    training_counts: list[int] = []
    # Also count everything simulated before the cut so the discard figure is
    # reported once, from a single pass, rather than costing an extra simulation.
    total_before_cut = 0
    for candidate in candidates:
        produced = simulate(candidate)
        trades = produced
        if training_end is not None:
            trades = [
                trade
                for trade in produced
                if trade.entry_time < training_end and trade.exit_time < training_end
            ]
        training_counts.append(len(trades))
        if fallback_r in candidates and candidate == fallback_r:
            total_before_cut = len(produced)
        scores.append(_score(candidate, trades))

    if fallback_r in candidates:
        index = candidates.index(fallback_r)
        training_trades = training_counts[index]
        discarded = max(total_before_cut - training_counts[index], 0)
    else:
        training_trades = min(training_counts)
        discarded = 0
    if training_trades < min_training_trades:
        return TargetSelection(
            model=model,
            target_r=fallback_r,
            selected=False,
            reason="insufficient_samples",
            training_trades=training_trades,
            discarded_boundary=discarded,
            candidates=tuple(scores),
        )

    # Prefer net P&L; break ties toward the tighter target (fewer give-backs,
    # faster recycling). Deterministic and stated rather than incidental.
    best = max(scores, key=lambda score: (score.net_pnl, -score.target_r))
    return TargetSelection(
        model=model,
        target_r=best.target_r,
        selected=True,
        reason="best_training_net",
        training_trades=training_trades,
        discarded_boundary=discarded,
        candidates=tuple(scores),
    )


def with_target(target_r: float, config: Any) -> Any:
    """Return a copy of a ``SessionConfig`` with ``target_r`` set."""
    return replace(config, target_r=target_r)


__all__ = [
    "CANDIDATES",
    "FALLBACK_TARGET_R",
    "MIN_TRAINING_TRADES",
    "TargetScore",
    "TargetSelection",
    "select_targets",
    "with_target",
]
