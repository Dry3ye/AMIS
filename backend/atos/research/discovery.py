"""Offline, reproducible search with a frozen forward check."""

from __future__ import annotations

import hashlib
import random
from collections import defaultdict
from math import sqrt
from statistics import NormalDist
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from atos.strat.session.studio import Rule


class Market(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    dataset_id: str = Field(min_length=1, max_length=128)
    spread_price: float = Field(ge=0, le=10000)
    slippage_price: float = Field(ge=0, le=10000)
    fee_per_fill_usd: float = Field(ge=0, le=10000)


class Plan(BaseModel):
    ai: bool = False
    parallel: bool = False
    provider: Literal["offline", "ollama", "openai"] = "offline"
    objective: str = Field("Explore robust M5 session strategies", min_length=1, max_length=600)
    cloud_consent: bool = False
    risk_usd: float = Field(12.5, gt=0, le=1000000)
    capital: float = Field(2500, gt=0, le=100000000)
    max_dd_pct: float = Field(5, gt=0, le=100)
    min_pf: float = Field(1.5, ge=1, le=100)
    min_trades: int = Field(30, ge=30, le=100000, strict=True)
    markets: list[Market] = Field(default_factory=list, max_length=2)
    atlas_ids: list[str] = Field(default_factory=list, max_length=3)
    atlas_digest: str | None = Field(None, pattern="^[0-9a-f]{64}$")
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    dataset_id: str = Field(min_length=1, max_length=128)
    explore_context: bool = False
    seed_rule: str | None = Field(None, pattern=r"^studio\.[a-f0-9]{16}$")
    seed: int = Field(42, ge=0, le=2**31 - 1, strict=True)
    candidates: int = Field(12, ge=4, le=128, strict=True)
    minutes: int = Field(60, ge=1, le=720, strict=True)
    coverage: float = Field(0.8, ge=0, le=1)
    spread_price: float = Field(0.30, ge=0, le=10000)
    slippage_price: float = Field(0.05, ge=0, le=10000)
    fee_per_fill_usd: float = Field(0.05, ge=0, le=10000)

    def costs(self, scale: float) -> dict[str, float]:
        return {
            k: scale * getattr(self, k)
            for k in ("spread_price", "slippage_price", "fee_per_fill_usd")
        }


SPACE: dict[str, tuple[Any, ...]] = {
    "trigger": ("momentum", "reversion", "breakout", "rejection"),
    "lookback": (6, 12, 18, 24, 36, 48),
    "threshold": (0.0, 0.25, 0.5, 0.75, 1.0, 1.5),
    "location": ("any", "value", "extension"),
    "stop_atr": (1.0, 1.25, 1.5, 1.75, 2.0, 2.5),
    "target_r": (1.0, 1.25, 1.5, 2.0, 2.5, 3.0),
}


def propose(
    seed: int, base: Rule | None, rows: list[dict[str, Any]], *, explore_context: bool = False
) -> tuple[Rule, str | None]:
    """The first four explore distinct families. Later proposals mutate leaders or restart."""
    if not rows and base:
        return base, None
    seen = {r["rule_id"] for r in rows}
    n = len(rows)
    rng = random.Random(hashlib.sha256(f"discovery-v1/{seed}/{n}".encode()).digest())
    leaders = sorted(
        (
            r
            for r in rows
            if r["score"] is not None
            and r["reason"] not in ("insufficient", "coverage", "incomplete")
        ),
        key=lambda r: -r["score"],
    )[:3]
    for attempt in range(256):
        parent = None
        data = base.model_dump() if base else {}
        if n >= 4 and n % 4 != 0 and leaders and attempt < 64:
            parent = rng.choice(leaders)
            data = parent["rule"].copy()
            for field in rng.sample(list(SPACE), rng.randint(1, 3)):
                data[field] = rng.choice(SPACE[field])
        else:
            data.update({k: rng.choice(v) for k, v in SPACE.items()})
            if n < 4:
                families = [
                    t for t in SPACE["trigger"] if t not in {r["rule"]["trigger"] for r in rows}
                ]
                data["trigger"] = families[0]
        if explore_context and base is None and parent is None:
            # Add only one context constraint per restart to limit sparsity.
            field, setting = rng.choice(
                [
                    ("bias", "M15"),
                    ("bias", "H1"),
                    ("zone", "retest"),
                    ("structure", "bos"),
                    ("structure", "choch"),
                ]
            )
            data[field] = setting
            data["stop_mode"] = rng.choice(("atr", "candle"))
            data["management"] = rng.choice(("fixed", "breakeven", "half", "half_be"))
            if rng.choice((False, True)):
                data.update(
                    version="v2",
                    confirmation=rng.choice(("close_break", "engulfing", "fvg", "fvg_retest")),
                    wait_bars=rng.choice((3, 6, 12)),
                )
        if data.get("management", "fixed") != "fixed" and data["target_r"] <= 1:
            continue
        if data.get("stop_mode") == "candle":
            data["stop_atr"] = base.stop_atr if base else 1.5
        rule = Rule.model_validate(data)
        if rule.key not in seen:
            return rule, parent["rule_id"] if parent else None
    raise RuntimeError("Candidate space exhausted")


def assess(
    plan: Plan, rule: Rule, report: dict[str, Any], trades: list[dict[str, Any]], stage: str
) -> dict[str, Any]:
    # Training uses a surcharge with frozen fills. Final stress actually replays fills.
    by_day: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        if t["planned_risk"] <= 0:
            continue
        extra = 0.5 * (t["fees"] + t["spread_cost"] + t["slippage_cost"]) if stage == "train" else 0
        by_day[t["session_date"]].append((t["net_pnl"] - extra) / t["planned_risk"])
    n = sum(map(len, by_day.values()))
    days = len(by_day)
    mean = sum(map(sum, by_day.values())) / n if n else None
    score = None
    if mean is not None and days >= 2:
        residuals = [sum(vals) - mean * len(vals) for vals in by_day.values()]
        se = sqrt(days / (days - 1) * sum(x * x for x in residuals)) / n
        score = (
            mean
            - NormalDist().inv_cdf(1 - 0.05 / (plan.candidates if stage == "train" else 1)) * se
        )
    sessions = report["sessions"]["by_name"]
    required = ("London", "NewYork") if rule.session == "both" else (rule.session,)
    reason = "eligible"
    if report["status"] != "completed" or n != len(trades):
        reason = "incomplete"
    elif n < 30 or days < 20 or score is None:
        reason = "insufficient"
    elif any((sessions[s]["coverage"] or 0) < plan.coverage for s in required):
        reason = "coverage"
    elif mean is None or mean <= 0 or (report["expectancy_r"] or 0) <= 0:
        reason = "costs"
    elif score <= 0:
        reason = "uncertain"
    return {
        "stage": stage,
        "rule_id": rule.key,
        "rule": rule.model_dump(),
        "run_id": report["run_id"],
        "trades": len(trades),
        "days": days,
        "mean_r": report["expectancy_r"],
        "net": report["net_pnl"],
        "drawdown": report["max_closed_drawdown"],
        "score": score,
        "adjusted_r": mean,
        "reason": reason,
        "london": sessions["London"]["coverage"],
        "new_york": sessions["NewYork"]["coverage"],
        "both_days": report["sessions"]["both_session_days"],
    }
