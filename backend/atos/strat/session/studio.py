"""Versioned, closed-vocabulary strategies over completed bars only."""

import hashlib
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atos.domain.sessions import SessionWindow
from atos.strat.session.config import SessionConfig
from atos.strat.session.indicators import atr
from atos.strat.session.rules import ModelCandidate, ModelContext
from atos.strat.session.strategy import SessionStrategy


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False, strict=True)
    version: Literal["v1"] = "v1"
    trigger: Literal["momentum", "reversion", "breakout", "rejection"] = "momentum"
    lookback: int = Field(12, ge=3, le=48)
    threshold: float = Field(0.5, ge=0, le=5)
    direction: Literal["both", "long", "short"] = "both"
    session: Literal["both", "London", "NewYork"] = "both"
    location: Literal["any", "value", "extension"] = "any"
    stop_atr: float = Field(1.5, ge=0.7, le=2.5)
    target_r: float = Field(1.5, ge=0.5, le=5)

    @property
    def key(self) -> str:
        return "studio." + hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]

    def hypothesis(self) -> str:
        return (
            f"{self.trigger} over {self.lookback} bars with {self.location} location "
            f"has positive mean net R in {self.session} ({self.direction})."
        )


def generate(seed: Rule, round_number: int) -> list[Rule]:
    """Cross the operator's constraints with a deterministic design, excluding the parent."""
    children = []
    for i, trigger in enumerate(("momentum", "reversion", "breakout", "rejection")):
        step = round_number + i
        data = seed.model_dump()
        data.update(
            trigger=trigger,
            lookback=(6, 12, 24, 48)[step % 4],
            threshold=(0.0, 0.25, 0.5, 1.0)[(step // 4 + i) % 4],
        )
        child = Rule(**data)
        if child == seed:
            data["lookback"] = 48 if child.lookback != 48 else 24
            child = Rule(**data)
        children.append(child)
    return children


class StudioStrategy(SessionStrategy):
    def __init__(self, config: SessionConfig, sessions: tuple[SessionWindow, ...], rule: Rule):
        super().__init__(config, sessions)
        self.rule = rule
        self.key = rule.key

    def _active_windows(self, when: datetime) -> list[SessionWindow]:
        return [w for w in super()._active_windows(when) if self.rule.session in ("both", w.name)]

    def _choose(
        self, candidates: list[ModelCandidate]
    ) -> tuple[ModelCandidate, list[ModelCandidate]]:
        return candidates[0], []

    def _candidates(self, ctx: ModelContext) -> list[ModelCandidate]:
        rule = self.rule
        n = rule.lookback
        if len(ctx.history_closes) < max(n, 15):
            return []
        scale = atr(ctx.history_highs, ctx.history_lows, ctx.history_closes)
        if not scale or scale <= 0:
            return []
        bar = ctx.bars[-1]
        hi = max(ctx.history_highs[-n:])
        lo = min(ctx.history_lows[-n:])
        delta = bar.close - ctx.history_closes[-n]
        gap = rule.threshold * scale
        if rule.trigger == "breakout":
            up, down = bar.close > hi + gap, bar.close < lo - gap
        elif rule.trigger == "rejection":
            up, down = (
                bar.low < lo - gap and lo < bar.close < hi,
                bar.high > hi + gap and lo < bar.close < hi,
            )
        elif rule.trigger == "momentum":
            up, down = delta > gap, delta < -gap
        else:
            diff = bar.close - sum(ctx.history_closes[-n:]) / n
            up, down = diff < -gap, diff > gap
        if up == down:
            return []
        side = "long" if up else "short"
        if rule.direction not in ("both", side):
            return []
        mid = (max(ctx.history_highs[-48:]) + min(ctx.history_lows[-48:])) / 2
        signed = (bar.close - mid) * (1 if up else -1)
        if (rule.location == "value" and signed >= 0) or (
            rule.location == "extension" and signed <= 0
        ):
            return []
        anchor = bar.close + (-1 if up else 1) * scale * (
            rule.stop_atr - self.config.stop_buffer_atr
        )
        return [ModelCandidate(self.key, side, anchor, rule.trigger, details={"atr": scale})]
