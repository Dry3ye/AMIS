"""Deterministic paper-only lifecycle, evaluated at fixed trade counts."""

from random import Random
from typing import Any

Record = dict[str, Any]
POLICY = "paper-v1"
PATHS = 500
BLOCK = 5
STEP = 10
WINDOW = 60


def bootstrap(values: list[float]) -> Record:
    """Resample circular blocks, preserving short runs of adjacent results."""
    rng = Random(12012)
    totals = []
    drawdowns = []
    n = len(values)
    for _ in range(PATHS):
        equity = peak = drawdown = 0.0
        for i in range(n):
            if i % BLOCK == 0:
                start = rng.randrange(n)
            equity += values[(start + i % BLOCK) % n]
            peak = max(peak, equity)
            drawdown = max(drawdown, peak - equity)
        totals.append(equity)
        drawdowns.append(drawdown)
    return {
        "paths": PATHS,
        "loss_fraction": sum(x < 0 for x in totals) / PATHS,
        "p05_net": round(sorted(totals)[PATHS // 20 - 1], 2),
        "p95_drawdown": round(sorted(drawdowns)[PATHS * 19 // 20 - 1], 2),
    }


def diagnostics(trades: list[Record]) -> Record:
    values = [float(t["net_pnl"]) for t in trades]
    cost = sum(t["spread_cost"] + t["slippage_cost"] + t["fees"] for t in trades)
    net = sum(values)
    return {
        **bootstrap(values),
        "sample": len(values),
        "net": round(net, 2),
        "double_cost_net": round(net - cost, 2),
        "without_best": round(net - max(values), 2),
        "recent": round(sum(values[-STEP:]), 2),
        "previous": round(sum(values[-2 * STEP : -STEP]), 2),
    }


def evaluate(snapshot: Record, ledger: list[Record], prior: Record | None = None) -> Record:
    """Process all crossed checkpoints, including when a feed catches up in bulk."""
    windows = snapshot["windows"][1:]
    passing = sum(w["decision"] == "include" and w["pnl"] > 0 for w in windows)
    history_ok = (
        snapshot["baseline"]["trades"] >= 30
        and snapshot["baseline"]["pnl"] > 0
        and passing * 2 > len(windows)
        and snapshot["gated_pnl"] > 0
    )
    result: Record = dict(
        policy=POLICY,
        stage="observing",
        reason="Collect 30 closed paper trades",
        history_ok=history_ok,
        passing=passing,
        windows=len(windows),
        checked=0,
        events=[],
        metrics=None,
    )
    if snapshot["fixture"]:
        return {**result, "stage": "excluded", "reason": "Synthetic baseline cannot qualify"}
    if prior and prior.get("policy") == POLICY and prior["checked"] <= len(ledger):
        result = {**prior, "events": list(prior["events"])}
    for count in range(max(30, result["checked"] + STEP), len(ledger) + 1, STEP):
        metrics = diagnostics(ledger[max(0, count - WINDOW) : count])
        old = result["stage"]
        if old == "retired":
            stage, reason = old, result["reason"]
        elif metrics["recent"] < 0 and metrics["previous"] < 0:
            stage, reason = "retired", "Two consecutive losing ten-trade blocks"
        elif metrics["recent"] <= 0:
            stage, reason = "watch", "Latest ten trades were flat or negative"
        elif not history_ok:
            stage, reason = "watch", "Historical validation gate failed"
        elif metrics["double_cost_net"] <= 0:
            stage, reason = "watch", "Doubling recorded costs removed the profit"
        elif metrics["without_best"] <= 0:
            stage, reason = "watch", "Profit depends on the best trade"
        elif metrics["p05_net"] <= 0:
            stage, reason = "watch", "Bootstrap fifth percentile is not positive"
        else:
            stage, reason = "promoted", "Historical and paper checks passed"
        if old != stage:
            result["events"].append(
                dict(
                    before=old,
                    after=stage,
                    closed=count,
                    at=ledger[count - 1]["exit_time"],
                    reason=reason,
                    metrics=metrics,
                )
            )
        result.update(stage=stage, reason=reason, metrics=metrics, checked=count)
    return result
