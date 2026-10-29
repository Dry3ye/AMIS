"""Strategy-outcome metrics computed from execution fills (net of costs).

Implements the strategy-outcome layer from Statistics/Expectancy-Sharpe-and-Metrics:
net PnL, expectancy, Sharpe, max drawdown, profit factor — after costs.

Fills are the enriched 5-tuple ``(plan_id, symbol, side, fill_price, quantity)``
in chronological order. A round trip is two consecutive fills on the same
symbol with opposite sides (e.g. SELL-then-BUY for a short, BUY-then-SELL for
a long). PnL is per-trade in price units, matching the P0 notional sizing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Trade:
    """A closed round trip on one symbol."""

    symbol: str
    entry_side: str  # "buy" | "sell"
    entry_price: float
    exit_price: float
    quantity: float

    @property
    def pnl(self) -> float:
        if self.entry_side == "sell":  # short: entry above exit
            return (self.entry_price - self.exit_price) * self.quantity
        return (self.exit_price - self.entry_price) * self.quantity


@dataclass(frozen=True)
class Metrics:
    """Strategy-outcome stack (net of costs)."""

    trade_count: int
    total_pnl: float
    expectancy: float
    win_rate: float
    payoff_ratio: float
    profit_factor: float
    sharpe: float
    max_drawdown: float
    turnover: float

    def as_dict(self) -> dict[str, float | int]:
        return {
            "trade_count": self.trade_count,
            "total_pnl": round(self.total_pnl, 6),
            "expectancy": round(self.expectancy, 6),
            "win_rate": round(self.win_rate, 6),
            "payoff_ratio": round(self.payoff_ratio, 6),
            "profit_factor": round(self.profit_factor, 6),
            "sharpe": round(self.sharpe, 6),
            "max_drawdown": round(self.max_drawdown, 6),
            "turnover": round(self.turnover, 6),
        }


def pair_fills(fills: list[tuple[str, str, str, float, float]]) -> list[Trade]:
    """Group fills into per-symbol round trips by alternating sides.

    Fills alternate by construction for the supported idempotent strategies
    (open long/short then reverse) — pairs are ``(entry, exit)`` in time order.
    """
    by_symbol: dict[str, list[tuple[str, float, float]]] = {}
    for _plan_id, symbol, side, price, qty in fills:
        by_symbol.setdefault(symbol, []).append((side, price, qty))

    trades: list[Trade] = []
    for symbol, legs in by_symbol.items():
        pending: tuple[str, float, float] | None = None  # (side, price, qty)
        for side, price, qty in legs:
            if pending is None or pending[0] == side:
                pending = (side, price, qty)
                continue
            entry_side, entry_price, entry_qty = pending
            trades.append(
                Trade(
                    symbol=symbol,
                    entry_side=entry_side,
                    entry_price=entry_price,
                    exit_price=price,
                    quantity=min(entry_qty, qty),
                )
            )
            pending = None
    return trades


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _stdev(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def compute_metrics(fills: list[tuple[str, str, str, float, float]]) -> Metrics:
    """Compute the strategy-outcome metric stack from ordered fills."""
    trades = pair_fills(fills)
    pnls = [t.pnl for t in trades]
    total = sum(pnls)

    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    win_rate = len(wins) / len(pnls) if pnls else 0.0
    avg_win = _mean(wins)
    avg_loss = abs(_mean(losses))
    payoff_ratio = avg_win / avg_loss if avg_loss > 0 else 0.0
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0.0

    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    for p in pnls:
        equity += p
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)

    stdev = _stdev(pnls)
    sharpe = _mean(pnls) / stdev if stdev > 0 else 0.0
    turnover = sum(t.quantity for t in trades)

    return Metrics(
        trade_count=len(trades),
        total_pnl=total,
        expectancy=_mean(pnls),
        win_rate=win_rate,
        payoff_ratio=payoff_ratio,
        profit_factor=profit_factor,
        sharpe=sharpe,
        max_drawdown=max_dd,
        turnover=turnover,
    )
