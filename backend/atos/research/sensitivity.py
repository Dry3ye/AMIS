"""Transaction-cost sensitivity (brief §2, "1x / 1.5x / 2x cost sensitivity").

The brief asks for this as a *test*, not a report: a strategy whose edge
survives a doubled spread is different from one that does not, and the
difference is invisible at the base cost model.

Two ways to re-score, and the choice matters:

* **Rescoring** (cheap) adjusts realised P&L by the change in costs. It is exact
  when the cost change scales costs only. It is available for closed trades
  because each one records its spread, slippage and fees separately.
* **Re-simulation** (correct) re-runs the simulator, because changing costs can
  change which trades happen at all — a cost filter, a tighter stop budget.
  The function here does the rescoring; the caller passes a simulator when
  re-simulation is required, and the difference between the two is reported so
  a rescored result is never mistaken for a simulated one.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from atos.errors import ValidationError
from atos.research.evaluate import Evaluation, TradeOutcome, evaluate


@dataclass(frozen=True)
class CostModel:
    """The three separable cost components, per fill conventions of the runs."""

    spread_cost: float = 0.0
    slippage_cost: float = 0.0
    fees: float = 0.0

    @property
    def total(self) -> float:
        return self.spread_cost + self.slippage_cost + self.fees


@dataclass(frozen=True)
class ScaledTrade:
    """A trade with its costs scaled, keeping the original for comparison."""

    original: TradeOutcome
    scaled: TradeOutcome

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_net": round(self.original.net_pnl, 8),
            "scaled_net": round(self.scaled.net_pnl, 8),
            "delta": round(self.scaled.net_pnl - self.original.net_pnl, 8),
        }


@dataclass(frozen=True)
class Scenario:
    """One cost multiple applied to the trade sequence."""

    multiplier: float
    evaluation: Evaluation
    surviving_trades: int
    flipped_trades: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "multiplier": self.multiplier,
            "evaluation": self.evaluation.to_dict(),
            "surviving_trades": self.surviving_trades,
            "flipped_trades": self.flipped_trades,
        }


@dataclass(frozen=True)
class SensitivityResult:
    """Base plus each multiple, and the first multiple that kills the edge."""

    base: Scenario
    scenarios: tuple[Scenario, ...]
    method: str
    breakeven_multiplier: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "base": self.base.to_dict(),
            "scenarios": [scenario.to_dict() for scenario in self.scenarios],
            "breakeven_multiplier": None
            if self.breakeven_multiplier is None
            else round(self.breakeven_multiplier, 6),
        }


def rescore(
    trades: Sequence[Mapping[str, Any]],
    *,
    multipliers: Sequence[float] = (1.0, 1.5, 2.0),
) -> SensitivityResult:
    """Scale the recorded costs of each trade and re-evaluate.

    ``trades`` are report rows carrying ``net_pnl`` plus the three cost
    components. Trades whose costs are not separable (legacy pair rows with only
    a net figure) raise rather than being approximated: silently treating an
    unknown cost as zero would make the strategy look robust.
    """
    if not multipliers:
        raise ValidationError("at least one cost multiplier is required")
    if any(value <= 0 for value in multipliers):
        raise ValidationError("cost multipliers must be positive")

    base_outcomes: list[TradeOutcome] = []
    costs: list[CostModel] = []
    for row in trades:
        missing = [key for key in ("spread_cost", "slippage_cost", "fees") if key not in row]
        if missing:
            raise ValidationError(
                "cost sensitivity needs per-trade cost components; missing "
                f"{', '.join(missing)}. Legacy or aggregate rows cannot be rescored "
                "without re-simulation."
            )
        base_outcomes.append(_outcome(row))
        costs.append(
            CostModel(
                spread_cost=float(row["spread_cost"] or 0.0),
                slippage_cost=float(row["slippage_cost"] or 0.0),
                fees=float(row["fees"] or 0.0),
            )
        )

    base_scenario = Scenario(
        multiplier=1.0,
        evaluation=evaluate(base_outcomes),
        surviving_trades=sum(1 for trade in base_outcomes if trade.net_pnl > 0),
        flipped_trades=0,
    )

    scenarios: list[Scenario] = []
    for multiplier in multipliers:
        if multiplier == 1.0:
            scenarios.append(base_scenario)
            continue
        scaled = [
            _scale(outcome, cost, multiplier)
            for outcome, cost in zip(base_outcomes, costs, strict=True)
        ]
        scenarios.append(
            Scenario(
                multiplier=multiplier,
                evaluation=evaluate(scaled),
                surviving_trades=sum(1 for trade in scaled if trade.net_pnl > 0),
                flipped_trades=sum(
                    1
                    for original, changed in zip(base_outcomes, scaled, strict=True)
                    if (original.net_pnl > 0) != (changed.net_pnl > 0)
                ),
            )
        )

    return SensitivityResult(
        base=base_scenario,
        scenarios=tuple(scenarios),
        method="rescored",
        breakeven_multiplier=_breakeven(base_outcomes, costs),
    )


def resimulate(
    trades: Sequence[Mapping[str, Any]],
    simulate_at: Callable[[float], Sequence[Mapping[str, Any]]],
    *,
    multipliers: Sequence[float] = (1.0, 1.5, 2.0),
) -> SensitivityResult:
    """Re-run the simulator at each cost multiple.

    Use this whenever costs feed back into trade selection (a cost filter, a
    stop distance budget). The ``method`` field says ``resimulated`` so nobody
    compares these numbers with a rescored table.
    """
    if not multipliers:
        raise ValidationError("at least one cost multiplier is required")

    outcomes = [_outcome(row) for row in trades]
    base_scenario = Scenario(
        multiplier=1.0,
        evaluation=evaluate(outcomes),
        surviving_trades=sum(1 for trade in outcomes if trade.net_pnl > 0),
        flipped_trades=0,
    )
    scenarios: list[Scenario] = []
    for multiplier in multipliers:
        if multiplier == 1.0:
            scenarios.append(base_scenario)
            continue
        rows = simulate_at(multiplier)
        outcomes_at = [_outcome(row) for row in rows]
        scenarios.append(
            Scenario(
                multiplier=multiplier,
                evaluation=evaluate(outcomes_at),
                surviving_trades=sum(1 for trade in outcomes_at if trade.net_pnl > 0),
                flipped_trades=0,
            )
        )
    return SensitivityResult(
        base=base_scenario,
        scenarios=tuple(scenarios),
        method="resimulated",
        breakeven_multiplier=None,
    )


def _outcome(row: Mapping[str, Any]) -> TradeOutcome:
    return TradeOutcome(
        net_pnl=float(row.get("net_pnl", 0.0) or 0.0),
        gross_pnl=float(row.get("gross_pnl", 0.0) or 0.0),
        risk=float(row.get("planned_risk", row.get("risk", 0.0)) or 0.0),
        session_date=str(row.get("session_date", "")),
        side=str(row.get("side", "")),
        model=str(row.get("model", "")),
        exit_reason=str(row.get("exit_reason", "")),
    )


def _scale(outcome: TradeOutcome, costs: CostModel, multiplier: float) -> TradeOutcome:
    """Apply the cost delta to net P&L.

    Scaling costs by ``m`` changes total cost from ``c`` to ``m*c``, so net
    P&L falls by ``(m - 1) * c``.
    """
    delta = (multiplier - 1.0) * costs.total
    return TradeOutcome(
        net_pnl=outcome.net_pnl - delta,
        gross_pnl=outcome.gross_pnl,
        risk=outcome.risk,
        session_date=outcome.session_date,
        side=outcome.side,
        model=outcome.model,
        exit_reason=outcome.exit_reason,
    )


def _breakeven(outcomes: Sequence[TradeOutcome], costs: Sequence[CostModel]) -> float | None:
    """The cost multiple at which net P&L reaches zero, if one exists in range.

    Only defined when total costs are strictly positive: with zero costs, no
    multiple changes anything.
    """
    total_cost = sum(cost.total for cost in costs)
    if total_cost <= 0:
        return None
    net = sum(outcome.net_pnl for outcome in outcomes)
    # net(m) = net(1) - (m - 1) * total_cost = 0  =>  m = 1 + net/total_cost
    return 1.0 + net / total_cost


__all__ = [
    "CostModel",
    "ScaledTrade",
    "Scenario",
    "SensitivityResult",
    "rescore",
    "resimulate",
]
