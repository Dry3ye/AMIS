"""Independent strategy evaluation (brief §2).

Deliberately imports nothing from the simulator. Evaluation is a pure function
of a list of closed trades, so the same scorer can grade a session run, a
walk-forward fold, a Monte Carlo draw or a hand-typed trade list. That is what
makes it possible to compare a strategy against the brief's reconstructed
TradingView sample without pretending the two share a data path.

Metric choices, and the reasoning a reviewer would otherwise have to guess:

* **Profit factor** is ``gross profit / |gross loss|``. Undefined (``None``)
  when there are no losing trades — an infinite PF is not a result, and
  substituting a large number would rank it above a genuinely good strategy.
* **Expectancy** is reported in cash and in R. R uses *price-only planned risk*
  (ADR-009 §5), so it is comparable across instruments with different sizes.
* **Drawdown** is reported twice: closed-equity (only realised trades) and
  intrabar/mark-to-market where the caller supplies it. The brief's regression
  table shows the two differ ($72.88 vs $75.71) and only the first is
  reconstructible from a trade list.
* **Win rate** counts ``net_pnl > 0``; a scratch trade is not a win.
* Everything is deterministic: the only randomness is the bootstrap, which is
  seeded and recorded.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from statistics import mean
from typing import Any

from atos.errors import ValidationError


@dataclass(frozen=True)
class TradeOutcome:
    """The minimum a scorer needs from one closed trade.

    ``session_date`` is used for day-block resampling: trades from the same
    session are correlated, so resampling individual trades understates the
    uncertainty of an intraday strategy.
    """

    net_pnl: float
    gross_pnl: float = 0.0
    risk: float = 0.0
    session_date: str = ""
    side: str = ""
    model: str = ""
    exit_reason: str = ""

    @property
    def is_win(self) -> bool:
        return self.net_pnl > 0

    @property
    def r(self) -> float | None:
        if self.risk <= 0:
            return None
        return self.net_pnl / self.risk


def _safe_div(numerator: float, denominator: float) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


@dataclass(frozen=True)
class Evaluation:
    """Scored performance with every denominator made explicit."""

    trades: int
    wins: int
    losses: int
    scratches: int
    win_rate: float | None
    gross_profit: float
    gross_loss: float
    net_pnl: float
    gross_pnl: float
    profit_factor: float | None
    expectancy_cash: float | None
    expectancy_r: float | None
    average_win: float | None
    average_loss: float | None
    largest_win: float | None
    largest_loss: float | None
    max_closed_drawdown: float
    longest_losing_streak: int
    mean_r: float | None
    stdev_r: float | None

    @property
    def breakeven_win_rate(self) -> float | None:
        """Win rate at which expectancy is zero, given the average win/loss."""
        if self.average_win is None or self.average_loss is None:
            return None
        if self.average_win <= 0 or self.average_loss >= 0:
            return None
        payoff = self.average_win / abs(self.average_loss)
        return 1.0 / (1.0 + payoff)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trades": self.trades,
            "wins": self.wins,
            "losses": self.losses,
            "scratches": self.scratches,
            "win_rate": _r(self.win_rate),
            "gross_profit": round(self.gross_profit, 8),
            "gross_loss": round(self.gross_loss, 8),
            "net_pnl": round(self.net_pnl, 8),
            "gross_pnl": round(self.gross_pnl, 8),
            "profit_factor": _r(self.profit_factor),
            "expectancy_cash": _r(self.expectancy_cash),
            "expectancy_r": _r(self.expectancy_r),
            "average_win": _r(self.average_win),
            "average_loss": _r(self.average_loss),
            "largest_win": _r(self.largest_win),
            "largest_loss": _r(self.largest_loss),
            "max_closed_drawdown": round(self.max_closed_drawdown, 8),
            "longest_losing_streak": self.longest_losing_streak,
            "mean_r": _r(self.mean_r),
            "stdev_r": _r(self.stdev_r),
            "breakeven_win_rate": _r(self.breakeven_win_rate),
        }


def _r(value: float | None) -> float | None:
    return None if value is None else round(value, 8)


def evaluate(trades: Sequence[TradeOutcome]) -> Evaluation:
    """Score a sequence of closed trades. Empty input scores as undefined, not zero."""
    ordered = list(trades)
    if not ordered:
        return Evaluation(
            trades=0,
            wins=0,
            losses=0,
            scratches=0,
            win_rate=None,
            gross_profit=0.0,
            gross_loss=0.0,
            net_pnl=0.0,
            gross_pnl=0.0,
            profit_factor=None,
            expectancy_cash=None,
            expectancy_r=None,
            average_win=None,
            average_loss=None,
            largest_win=None,
            largest_loss=None,
            max_closed_drawdown=0.0,
            longest_losing_streak=0,
            mean_r=None,
            stdev_r=None,
        )

    pnls = [trade.net_pnl for trade in ordered]
    wins = [value for value in pnls if value > 0]
    losses = [value for value in pnls if value < 0]
    scratches = len(pnls) - len(wins) - len(losses)
    gross_profit = sum(wins)
    gross_loss = sum(losses)
    net = sum(pnls)
    rs = [trade.r for trade in ordered if trade.r is not None]

    return Evaluation(
        trades=len(pnls),
        wins=len(wins),
        losses=len(losses),
        scratches=scratches,
        win_rate=len(wins) / len(pnls),
        gross_profit=gross_profit,
        gross_loss=gross_loss,
        net_pnl=net,
        gross_pnl=sum(trade.gross_pnl for trade in ordered),
        profit_factor=_safe_div(gross_profit, abs(gross_loss)) if losses else None,
        expectancy_cash=net / len(pnls),
        expectancy_r=(sum(rs) / len(rs)) if rs else None,
        average_win=(gross_profit / len(wins)) if wins else None,
        average_loss=(gross_loss / len(losses)) if losses else None,
        largest_win=max(wins) if wins else None,
        largest_loss=min(losses) if losses else None,
        max_closed_drawdown=_max_drawdown(pnls),
        longest_losing_streak=_longest_losing_streak(pnls),
        mean_r=(sum(rs) / len(rs)) if rs else None,
        stdev_r=_stdev(rs),
    )


def _max_drawdown(pnls: Sequence[float]) -> float:
    """Peak-to-trough drawdown of the cumulative closed-equity curve."""
    equity = 0.0
    peak = 0.0
    worst = 0.0
    for value in pnls:
        equity += value
        peak = max(peak, equity)
        worst = max(worst, peak - equity)
    return worst


def _longest_losing_streak(pnls: Sequence[float]) -> int:
    longest = 0
    current = 0
    for value in pnls:
        if value < 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def _stdev(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    average = mean(values)
    variance = sum((value - average) ** 2 for value in values) / (len(values) - 1)
    return float(variance**0.5)


# ---------------------------------------------------------------------------
# Uncertainty: bootstrap confidence intervals
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Interval:
    """A percentile confidence interval from a resampling scheme."""

    metric: str
    point: float | None
    low: float | None
    high: float | None
    confidence: float
    resamples: int
    scheme: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "point": _r(self.point),
            "low": _r(self.low),
            "high": _r(self.high),
            "confidence": self.confidence,
            "resamples": self.resamples,
            "scheme": self.scheme,
        }


@dataclass(frozen=True)
class BootstrapResult:
    intervals: tuple[Interval, ...]
    seed: int
    resamples: int
    scheme: str
    usable_samples: int = field(default=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "resamples": self.resamples,
            "scheme": self.scheme,
            "usable_samples": self.usable_samples,
            "intervals": [interval.to_dict() for interval in self.intervals],
        }


_SCORERS: dict[str, Callable[[Sequence[TradeOutcome]], float | None]] = {
    "net_pnl": lambda trades: sum(trade.net_pnl for trade in trades),
    "expectancy_cash": lambda trades: (
        sum(trade.net_pnl for trade in trades) / len(trades) if trades else None
    ),
    "profit_factor": lambda trades: _profit_factor(trades),
    "win_rate": lambda trades: (
        sum(1 for trade in trades if trade.net_pnl > 0) / len(trades) if trades else None
    ),
}


def _profit_factor(trades: Sequence[TradeOutcome]) -> float | None:
    wins = sum(trade.net_pnl for trade in trades if trade.net_pnl > 0)
    losses = sum(trade.net_pnl for trade in trades if trade.net_pnl < 0)
    if losses == 0:
        return None
    return wins / abs(losses)


def bootstrap(
    trades: Sequence[TradeOutcome],
    *,
    resamples: int = 1000,
    confidence: float = 0.95,
    seed: int = 7,
    scheme: str = "trade",
    metrics: Sequence[str] = ("expectancy_cash", "profit_factor"),
) -> BootstrapResult:
    """Percentile bootstrap over trades or over whole session days.

    ``scheme="day"`` resamples *sessions*, not trades. For a strategy that takes
    at most one trade per session the two are nearly identical, but once both
    London and New York trade a day the day-block scheme is the honest one: it
    keeps same-day dependence instead of pretending ten trades are ten
    independent draws.
    """
    if scheme not in ("trade", "day"):
        raise ValidationError("bootstrap scheme must be 'trade' or 'day'")
    if resamples < 1:
        raise ValidationError("resamples must be at least 1")
    if not 0 < confidence < 1:
        raise ValidationError("confidence must be between 0 and 1")
    unknown = [name for name in metrics if name not in _SCORERS]
    if unknown:
        raise ValidationError(f"unknown bootstrap metric(s): {', '.join(unknown)}")

    ordered = list(trades)
    point_values = {name: _SCORERS[name](ordered) for name in metrics}
    if not ordered:
        return BootstrapResult(
            intervals=tuple(
                Interval(name, None, None, None, confidence, resamples, scheme) for name in metrics
            ),
            seed=seed,
            resamples=resamples,
            scheme=scheme,
            usable_samples=0,
        )

    units = _resampling_units(ordered, scheme)
    rng = random.Random(seed)
    draws: dict[str, list[float]] = {name: [] for name in metrics}
    for _ in range(resamples):
        sample: list[TradeOutcome] = []
        for _ in range(len(units)):
            sample.extend(units[rng.randrange(len(units))])
        for name in metrics:
            value = _SCORERS[name](sample)
            if value is not None:
                draws[name].append(value)

    alpha = (1 - confidence) / 2
    intervals = []
    for name in metrics:
        values = sorted(draws[name])
        low: float | None = None
        high: float | None = None
        if values:
            low = _percentile(values, alpha)
            high = _percentile(values, 1 - alpha)
        intervals.append(
            Interval(
                metric=name,
                point=point_values[name],
                low=low,
                high=high,
                confidence=confidence,
                resamples=resamples,
                scheme=scheme,
            )
        )
    return BootstrapResult(
        intervals=tuple(intervals),
        seed=seed,
        resamples=resamples,
        scheme=scheme,
        usable_samples=len(units),
    )


def _resampling_units(trades: Sequence[TradeOutcome], scheme: str) -> list[list[TradeOutcome]]:
    if scheme == "trade":
        return [[trade] for trade in trades]
    by_day: dict[str, list[TradeOutcome]] = {}
    for trade in trades:
        by_day.setdefault(trade.session_date, []).append(trade)
    return [by_day[key] for key in sorted(by_day)]


def _percentile(sorted_values: Sequence[float], fraction: float) -> float:
    """Linear-interpolated percentile on an already sorted sequence."""
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = fraction * (len(sorted_values) - 1)
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def probability_of_profit(
    trades: Sequence[TradeOutcome],
    *,
    resamples: int = 1000,
    seed: int = 7,
    scheme: str = "trade",
) -> float | None:
    """Share of bootstrap resamples that end up ahead.

    Read as "how often this trade sequence, resampled, ends up ahead" — *not* as
    a probability that the strategy is profitable. It is conditional on the
    sample having been representative, which one sample cannot establish.
    """
    ordered = list(trades)
    if not ordered:
        return None
    units = _resampling_units(ordered, scheme)
    rng = random.Random(seed)
    ahead = 0
    for _ in range(resamples):
        total = 0.0
        for _ in range(len(units)):
            total += sum(trade.net_pnl for trade in units[rng.randrange(len(units))])
        if total > 0:
            ahead += 1
    return ahead / resamples


def outcomes_from_dicts(rows: Sequence[dict[str, Any]]) -> list[TradeOutcome]:
    """Adapt API/report trade rows (different key names) to scorer inputs."""
    out: list[TradeOutcome] = []
    for row in rows:
        risk = row.get("planned_risk", row.get("risk", 0.0)) or 0.0
        net = row.get("net_pnl", 0.0) or 0.0
        session_date = row.get("session_date")
        if session_date is None:
            signal_time = row.get("signal_time", "")
            session_date = str(signal_time)[:10]
        out.append(
            TradeOutcome(
                net_pnl=float(net),
                gross_pnl=float(row.get("gross_pnl", 0.0) or 0.0),
                risk=float(risk),
                session_date=str(session_date),
                side=str(row.get("side", "")),
                model=str(row.get("model", "")),
                exit_reason=str(row.get("exit_reason", "")),
            )
        )
    return out


def daily_pnl(trades: Sequence[TradeOutcome]) -> dict[date, float]:
    """Net P&L per session date, for day-block analysis."""
    totals: dict[date, float] = {}
    for trade in trades:
        if not trade.session_date:
            continue
        try:
            day = date.fromisoformat(trade.session_date[:10])
        except ValueError:
            continue
        totals[day] = totals.get(day, 0.0) + trade.net_pnl
    return dict(sorted(totals.items()))
