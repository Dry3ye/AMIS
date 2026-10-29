"""Deterministic risk gate: Admit | Reject(reason_code)."""

from __future__ import annotations

from dataclasses import dataclass

from atos.domain.intent import Intent


@dataclass(frozen=True)
class RiskLimits:
    """Static risk limits (per-run configuration)."""

    max_open_intents: int = 10
    max_intent_notional_usd: float = 100_000.0
    max_net_exposure_usd: float = 250_000.0
    allowed_strategies: frozenset[str] = frozenset({"strat.statarb.pairs"})


@dataclass(frozen=True)
class RiskDecision:
    """Output of the risk gate."""

    admitted: bool
    intent_id: str
    reason_code: str | None = None

    @property
    def rejected(self) -> bool:
        return not self.admitted


class RiskGate:
    """Pure risk gate for intent admission."""

    def __init__(self, limits: RiskLimits) -> None:
        self._limits = limits
        self._open_intent_ids: set[str] = set()
        self._current_net_exposure_usd = 0.0

    def admit(self, intent: Intent, intent_notional_usd: float) -> RiskDecision:
        if intent.intent_id in self._open_intent_ids:
            return RiskDecision(False, intent.intent_id, "duplicate_intent")
        if intent.strategy not in self._limits.allowed_strategies:
            return RiskDecision(False, intent.intent_id, "strategy_not_allowed")
        if len(self._open_intent_ids) >= self._limits.max_open_intents:
            return RiskDecision(False, intent.intent_id, "max_open_intents_exceeded")
        if intent_notional_usd > self._limits.max_intent_notional_usd:
            return RiskDecision(False, intent.intent_id, "max_intent_notional_exceeded")
        if self._current_net_exposure_usd + intent_notional_usd > self._limits.max_net_exposure_usd:
            return RiskDecision(False, intent.intent_id, "max_net_exposure_exceeded")
        self._open_intent_ids.add(intent.intent_id)
        self._current_net_exposure_usd += intent_notional_usd
        return RiskDecision(True, intent.intent_id)

    def settle(self, intent_id: str, notional_usd: float) -> None:
        """Reduce exposure when an intent is filled/closed."""
        self._open_intent_ids.discard(intent_id)
        self._current_net_exposure_usd = max(0.0, self._current_net_exposure_usd - notional_usd)

    @property
    def open_intent_count(self) -> int:
        return len(self._open_intent_ids)

    @property
    def net_exposure_usd(self) -> float:
        return self._current_net_exposure_usd
