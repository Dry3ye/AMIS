"""Comparable diagnostics, including explicit small-sample and open-position limits."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import Any


def summarize(result: dict[str, Any], *, detail: bool = False) -> dict[str, Any]:
    trades = result["trades"]
    pnls = [t["net_pnl"] for t in trades]
    positive = sum(max(v, 0) for v in pnls)
    negative = -sum(min(v, 0) for v in pnls)
    daily: dict[str, float] = defaultdict(float)
    by_hour: dict[str, dict[str, Any]] = {}
    for trade in trades:
        daily[trade["entry_time"][:10]] += trade["net_pnl"]
        hour = trade["entry_time"][11:13] + ":00 UTC"
        group = by_hour.setdefault(hour, {"trade_count": 0, "net_pnl": 0.0})
        group["trade_count"] += 1
        group["net_pnl"] += trade["net_pnl"]
    rng = random.Random(1729)
    values = list(daily.values())
    bootstrap = (
        sorted(sum(rng.choice(values) for _ in values) / len(values) for _ in range(200))
        if len(values) >= 5
        else []
    )
    rs = [t["net_r"] for t in trades if t.get("net_r") is not None]
    result_summary = {k: v for k, v in result.items() if k not in ("trades", "equity_curve")}
    result_summary.update(
        profit_factor=positive / negative if negative else None,
        profit_factor_note="No losing closed trades" if positive and not negative else None,
        expectancy=sum(pnls) / len(pnls) if pnls else None,
        expectancy_r=sum(rs) / len(rs) if rs else None,
        traded_dates=len(values),
        daily_pnl=dict(daily),
        session_breakdown=by_hour,
        daily_mean_bootstrap_95=[bootstrap[4], bootstrap[194]] if bootstrap else None,
        uncertainty_note="Exploratory date-cluster bootstrap, not proof after adaptive searches.",
        small_sample=len(trades) < 30 or len(values) < 20,
    )
    if detail:
        curve = result.get("equity_curve", [])
        stride = max(1, math.ceil(len(curve) / 2000))
        selected = curve[::stride]
        if curve and (not selected or selected[-1] != curve[-1]):
            selected.append(curve[-1])
        result_summary.update(
            trades=trades,
            equity_curve=selected,
            curve_observations=len(curve),
            curve_sample_stride=stride,
        )
    return result_summary


def score(result: dict[str, Any], minimum: int) -> float:
    if result["trade_count"] < minimum or result["rejected_orders"]:
        return -math.inf
    return float(result["net_pnl"] - 0.5 * result["max_close_drawdown"])
