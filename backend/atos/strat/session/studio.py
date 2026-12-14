"""Versioned, closed-vocabulary strategies over completed bars only."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from atos.domain.sessions import SessionWindow
from atos.research.session_sim import SessionBar, Signal
from atos.strat.session.config import SessionConfig
from atos.strat.session.context import aligned
from atos.strat.session.indicators import atr
from atos.strat.session.rules import ModelCandidate, ModelContext
from atos.strat.session.strategy import SessionStrategy


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False, strict=True)
    version: Literal["v1", "v2"] = "v1"
    trigger: Literal["momentum", "reversion", "breakout", "rejection"] = "momentum"
    lookback: int = Field(12, ge=3, le=48)
    threshold: float = Field(0.5, ge=0, le=5)
    direction: Literal["both", "long", "short"] = "both"
    session: Literal["both", "London", "NewYork"] = "both"
    location: Literal["any", "value", "extension"] = "any"
    stop_atr: float = Field(1.5, ge=0.7, le=2.5)
    target_r: float = Field(1.5, ge=0.5, le=5)

    confirmation: Literal["none", "fvg", "fvg_retest", "close_break", "engulfing"] = Field(
        "none", exclude_if=lambda v: v == "none"
    )
    wait_bars: int = Field(0, ge=0, le=24, exclude_if=lambda v: v == 0)

    average: Literal["off", "sma20"] = Field("off", exclude_if=lambda v: v == "off")
    oscillator: Literal["off", "cutler14"] = Field("off", exclude_if=lambda v: v == "off")
    bias: Literal["off", "M15", "H1"] = Field("off", exclude_if=lambda v: v == "off")
    structure: Literal["off", "bos", "choch"] = Field("off", exclude_if=lambda v: v == "off")
    zone: Literal["off", "retest"] = Field("off", exclude_if=lambda v: v == "off")
    stop_mode: Literal["atr", "candle"] = Field("atr", exclude_if=lambda v: v == "atr")
    management: Literal["fixed", "breakeven", "half", "half_be"] = Field(
        "fixed", exclude_if=lambda v: v == "fixed"
    )

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.management != "fixed" and self.target_r <= 1:
            raise ValueError("1R management requires a final target above 1R")
        if self.version == "v1":
            if self.confirmation != "none" or self.wait_bars:
                raise ValueError("v1 requires no confirmation and zero wait")
        elif self.confirmation == "none" or self.wait_bars < (
            3 if self.confirmation == "fvg_retest" else 2 if self.confirmation == "fvg" else 1
        ):
            raise ValueError("Choose a confirmation and allow enough bars for it to form")
        return self

    @property
    def key(self) -> str:
        return "studio." + hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]

    def hypothesis(self) -> str:
        sequence = (
            ""
            if self.version == "v1"
            else f" then {self.confirmation} within {self.wait_bars} bars"
        )
        if any(
            (
                self.bias != "off",
                self.structure != "off",
                self.zone != "off",
                self.stop_mode != "atr",
                self.management != "fixed",
            )
        ):
            sequence += (
                f" [{self.bias}, {self.structure}, zone {self.zone}, "
                f"{self.stop_mode}, {self.management}]"
            )
        if self.average != "off":
            sequence += " aligned with SMA20"
        if self.oscillator != "off":
            sequence += " with Cutler RSI14 beyond 30/70"
        return (
            f"{self.trigger}{sequence} over {self.lookback} bars with {self.location} location "
            f"has positive mean net R in {self.session} ({self.direction})."
        )


def indicator_gate(rule: Rule, history: Sequence[float], close: float, up: bool) -> bool:
    """History excludes the setup candle. Use only completed M5 closes."""
    if rule.average == "sma20":
        if len(history) < 19:
            return False
        mean = (sum(history[-19:]) + close) / 20
        if (close - mean) * (1 if up else -1) <= 0:
            return False
    if rule.oscillator == "cutler14":
        if len(history) < 14:
            return False
        values = [*history[-14:], close]
        moves = [b - a for a, b in zip(values[:-1], values[1:], strict=True)]
        total = sum(abs(x) for x in moves)
        if not total:
            return False
        rsi = 100 * sum(max(x, 0) for x in moves) / total
        return rsi <= 30 if up else rsi >= 70
    return True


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


@dataclass
class Pending:
    side: str
    start: int
    last: datetime
    zone: tuple[float, float] | None = None
    formed: int = 0


class StudioStrategy(SessionStrategy):
    def __init__(self, config: SessionConfig, sessions: tuple[SessionWindow, ...], rule: Rule):
        super().__init__(config, sessions)
        self.rule = rule
        self.key = rule.key
        self.pending: dict[tuple[str, str], Pending] = {}

        self.prior: list[SessionBar] = []
        self.current: SessionBar | None = None

    def __call__(self, index: int, bars: Sequence[SessionBar]) -> list[Signal]:
        self.current = bars[index]
        if self.rule.bias != "off" or self.rule.structure != "off" or self.rule.zone != "off":
            self.prior = [bars[j] for j in range(max(index - 48, 0), index)]
        return super().__call__(index, bars)

    def _setup(self, ctx: ModelContext, when: datetime) -> list[ModelCandidate]:
        matches = self._candidates(ctx)
        r = self.rule
        if (
            matches
            and self.current
            and not aligned(
                self.prior,
                when,
                self.current,
                matches[0].side == "long",
                r.bias,
                r.structure,
                r.zone == "retest",
            )
        ):
            return []
        return matches

    def _window_candidates(
        self, ctx: ModelContext, key: tuple[str, str], when: datetime
    ) -> list[ModelCandidate]:
        matches = self._sequence(ctx, key, when)
        if not matches:
            return []
        candidate = matches[0]
        if self.rule.management != "fixed":
            candidate.details["management"] = self.rule.management
        if self.rule.stop_mode == "candle":
            bar = ctx.bars[-1]
            candidate = replace(
                candidate, stop_anchor=bar.low if candidate.side == "long" else bar.high
            )
        return [candidate]

    def _sequence(
        self, ctx: ModelContext, key: tuple[str, str], when: datetime
    ) -> list[ModelCandidate]:
        if self.rule.version == "v1":
            return self._setup(ctx, when)
        # Keep independent clocks for overlapping session windows.
        for old in list(self.pending):
            if old[0] == key[0] and old != key:
                del self.pending[old]
        state = self.pending.get(key)
        i = ctx.session_index
        if state and (
            when - state.last != timedelta(minutes=5) or i - state.start > self.rule.wait_bars
        ):
            del self.pending[key]
            state = None
        if state is None:
            setup = self._setup(ctx, when)
            if setup:
                self.pending[key] = Pending(setup[0].side, i, when)
            return []
        state.last = when
        long = state.side == "long"
        prev, bar = ctx.bars[-2:]
        kind = self.rule.confirmation
        age = i - state.start
        if kind == "close_break":
            confirmed = bar.close > prev.high if long else bar.close < prev.low
        elif kind == "engulfing":
            confirmed = (
                (prev.close < prev.open and bar.open <= prev.close and bar.close >= prev.open)
                if long
                else (prev.close > prev.open and bar.open >= prev.close and bar.close <= prev.open)
            )
        elif state.zone is None:
            if age < 2:
                return []
            first = ctx.bars[-3]
            low, high = (first.high, bar.low) if long else (bar.high, first.low)
            if high <= low:
                return []
            state.zone = (low, high)
            state.formed = i
            confirmed = kind == "fvg"
        else:
            low, high = state.zone
            if bar.close < low if long else bar.close > high:
                del self.pending[key]
                return []
            confirmed = bar.low <= high and bar.high >= low
        if not confirmed:
            return []
        del self.pending[key]
        scale = atr(ctx.history_highs, ctx.history_lows, ctx.history_closes)
        if not scale or scale <= 0:
            return []
        anchor = bar.close + (-1 if long else 1) * scale * (
            self.rule.stop_atr - self.config.stop_buffer_atr
        )
        details = {"atr": scale, "setup_bar": state.start + 1, "waited_bars": age}
        if state.zone:
            details.update(gap_low=state.zone[0], gap_high=state.zone[1], gap_bar=state.formed + 1)
        return [
            ModelCandidate(
                self.key, state.side, anchor, f"{self.rule.trigger} then {kind}", details=details
            )
        ]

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
        if up == down or not indicator_gate(rule, ctx.history_closes, bar.close, up):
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
