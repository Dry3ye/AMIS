"""Session-run reporting: chronological equity, drawdown, R stats and coverage.

Reporting follows ADR-009 §6: zero denominators yield ``None`` (serialised as
``null``/``undefined``), never a fake zero; closed-equity and intrabar drawdown
are kept apart; coverage counts distinct session dates with fills over eligible
session dates.
"""

from __future__ import annotations

import math
from collections import defaultdict

# A session is eligible only when the dataset actually covered it: partial windows
# (``invalid_window``) and windows with no bars at all (``unobserved``) cannot
# fairly be counted in the denominator of coverage.
_INELIGIBLE_STATUSES = frozenset({"invalid_window", "unobserved"})

from typing import Any  # noqa: E402

from atos.research.session_sim import Trade  # noqa: E402


def _round(value: float | None, digits: int = 6) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return round(value, digits)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def _stdev(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    return math.sqrt(variance)


def max_closed_drawdown(trades: list[Trade]) -> tuple[float | None, list[dict[str, Any]]]:
    """Chronological closed-equity drawdown curve (peak-relative)."""
    equity = 0.0
    peak = 0.0
    worst: float | None = None
    curve: list[dict[str, Any]] = [{"trade": 0, "equity": 0.0, "drawdown": 0.0}]
    for trade in trades:
        equity = round(equity + trade.net_pnl, 8)
        peak = max(peak, equity)
        drawdown = round(peak - equity, 8)
        worst = drawdown if worst is None else max(worst, drawdown)
        curve.append({"trade": trade.trade_index, "equity": equity, "drawdown": drawdown})
    return worst, curve


def compute_report(
    *,
    trades: list[Trade],
    expiries: list[dict[str, Any]],
    rejections: list[dict[str, Any]],
    ambiguous_bars: int,
    max_intrabar_drawdown: float | None,
    sessions: list[dict[str, Any]],
    suppressed: list[dict[str, Any]],
    instrument_id: str,
    model: str,
    execution_mode: str,
    run_id: str,
) -> dict[str, Any]:
    """Assemble the full report for one run."""
    pnls = [trade.net_pnl for trade in trades]
    wins = [value for value in pnls if value > 0]
    losses = [value for value in pnls if value <= 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    net = sum(pnls)
    closed_dd, equity_curve = max_closed_drawdown(trades)

    streak = 0
    best_streak = 0
    for value in pnls:
        streak = streak + 1 if value < 0 else 0
        best_streak = max(best_streak, streak)

    net_r_values = [trade.net_r for trade in trades if trade.net_r is not None]
    stdev = _stdev(pnls)
    mean = _mean(pnls)
    sharpe = _ratio(mean, stdev) if mean is not None and stdev else None

    costs = sum(trade.spread_cost + trade.slippage_cost + trade.fees for trade in trades)

    def _group(key: str) -> dict[str, dict[str, Any]]:
        grouped: dict[str, list[Trade]] = defaultdict(list)
        for trade in trades:
            grouped[getattr(trade, key)].append(trade)
        return {
            name: {
                "trades": len(items),
                "net_pnl": _round(sum(item.net_pnl for item in items)),
                "wins": sum(1 for item in items if item.is_win),
                "gross_pnl": _round(sum(item.gross_pnl for item in items)),
                "costs": _round(
                    sum(item.spread_cost + item.slippage_cost + item.fees for item in items)
                ),
            }
            for name, items in sorted(grouped.items())
        }

    eligible = [session for session in sessions if session["status"] not in _INELIGIBLE_STATUSES]
    traded = [session for session in sessions if session["status"] == "traded"]
    session_dates: dict[str, set[str]] = defaultdict(set)
    traded_dates: dict[str, set[str]] = defaultdict(set)
    for session in sessions:
        if session["status"] not in _INELIGIBLE_STATUSES:
            session_dates[session["session_name"]].add(session["session_date"])
        if session["status"] == "traded":
            traded_dates[session["session_name"]].add(session["session_date"])
    both_day_dates = {
        date for date in traded_dates.get("London", set()) & traded_dates.get("NewYork", set())
    }

    report = {
        "run_id": run_id,
        "instrument_id": instrument_id,
        "model": model,
        "execution_mode": execution_mode,
        "trade_count": len(trades),
        "signals": len(trades) + len(expiries) + len(rejections),
        "entries": len(trades),
        "rejects": len(rejections),
        "timeouts": sum(
            1 for item in expiries if item["reason"] in ("gap_expired", "session_cutoff")
        ),
        "ambiguous_bars": ambiguous_bars,
        "gross_pnl": _round(sum(trade.gross_pnl for trade in trades)),
        "net_pnl": _round(net),
        "total_costs": _round(costs),
        "cost_breakdown": {
            "spread": _round(sum(trade.spread_cost for trade in trades)),
            "slippage": _round(sum(trade.slippage_cost for trade in trades)),
            "fees": _round(sum(trade.fees for trade in trades)),
        },
        "gross_profit": _round(gross_profit),
        "gross_loss": _round(gross_loss),
        "profit_factor": _round(_ratio(gross_profit, gross_loss)),
        "win_rate": _round(_ratio(len(wins), len(pnls))),
        "expectancy_usd": _round(mean),
        "expectancy_r": _round(_mean(net_r_values) if net_r_values else None),
        "avg_win": _round(_mean(wins)),
        "avg_loss": _round(_mean([abs(value) for value in losses])),
        "longest_losing_streak": best_streak,
        "sharpe_trade": _round(sharpe),
        "max_closed_drawdown": _round(closed_dd),
        "max_intrabar_drawdown": _round(max_intrabar_drawdown),
        "equity_curve": equity_curve,
        "by_model": _group("model"),
        "by_side": _group("side"),
        "by_session": _group("session_name"),
        "sessions": {
            "eligible": len(eligible),
            "traded": len(traded),
            "signalled": sum(1 for session in sessions if session["status"] == "signalled"),
            "skipped": sum(1 for session in sessions if session["status"] == "skipped"),
            "invalid": sum(1 for session in sessions if session["status"] == "invalid_window"),
            "unobserved": sum(1 for session in sessions if session["status"] == "unobserved"),
            "both_session_days": len(both_day_dates),
            "by_name": {
                name: {
                    "eligible": len(session_dates.get(name, set())),
                    "traded": len(traded_dates.get(name, set())),
                    "coverage": _round(
                        _ratio(
                            len(traded_dates.get(name, set())),
                            len(session_dates.get(name, set())),
                        )
                    ),
                }
                for name in ("London", "NewYork")
            },
        },
        "suppressed_alternatives": suppressed,
        "expiries": expiries,
        "rejections": rejections,
    }
    coverage = _ratio(len(traded), len(eligible))
    report["coverage"] = _round(coverage)
    return report


__all__ = ["compute_report", "max_closed_drawdown"]
