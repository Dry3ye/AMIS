"""Execution planning: admitted Intent -> concrete Order plan."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from atos.domain.intent import Intent, IntentSide


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"


@dataclass(frozen=True)
class ExecutionPlan:
    """Venue-facing order plan, produced only from an admitted Intent."""

    plan_id: str
    intent_id: str
    instrument_symbol: str
    side: IntentSide
    order_type: OrderType
    quantity: float
    limit_price: float | None = None
    stop_price: float | None = None
    strategy: str = ""
    hypothesis_id: str | None = None
    _notional_usd: float = 0.0

    @property
    def notional_usd(self) -> float:
        """Risk-facing notional carried over from the admitted Intent."""
        return self._notional_usd


class ExecutionPlanner:
    """Builds concrete Order plans using the intent's sizing policy.

    Order type is derived deterministically from the intent: stop orders
    when a stop is set, limit orders when a target is set, market otherwise.
    """

    def __init__(self, qty_by_rule: dict[str, float] | None = None) -> None:
        self._qty_by_rule = qty_by_rule or {"risk_1pct": 0.01, "fixed_100": 100.0}

    def plan(self, intent: Intent, index: int = 0) -> ExecutionPlan:
        if intent.stop is not None:
            order_type = OrderType.STOP
        elif intent.target is not None:
            order_type = OrderType.LIMIT
        else:
            order_type = OrderType.MARKET
        qty = self._qty_by_rule.get(intent.qty_rule, 0.0)
        if qty <= 0:
            raise ValueError(f"unresolvable qty_rule: {intent.qty_rule}")
        return ExecutionPlan(
            plan_id=f"plan.{intent.intent_id}.{index}",
            intent_id=intent.intent_id,
            instrument_symbol=intent.instrument_symbol,
            side=intent.side,
            order_type=order_type,
            quantity=qty,
            strategy=intent.strategy,
            hypothesis_id=intent.hypothesis_id,
            _notional_usd=intent.notional_usd,
            stop_price=intent.stop,
            limit_price=intent.target,
        )
