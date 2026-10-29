"""P0 pairs strategy: cointegration-based statistical arbitrage module."""

from typing import Any

from atos.domain.intent import Intent, IntentSide
from atos.events.base import DomainEvent
from atos.strat.statarb.pairs.config import PairsConfig
from atos.strat.statarb.pairs.signals.cointegration import estimate_beta
from atos.strat.statarb.pairs.signals.entry_exit import decision, in_position_action
from atos.strat.statarb.pairs.signals.spread import rolling_spread, z_score

STRATEGY = "strat.statarb.pairs"


class StatArbPairs:
    """Deterministic pairs module; StrategyHook (state, event) -> list[Intent]."""

    __name__ = STRATEGY
    __qualname__ = STRATEGY

    def __init__(self, config: PairsConfig | None = None) -> None:
        self.config = config or PairsConfig()
        self._closes: dict[str, list[float]] = {}
        # pair_key -> entry direction: +1 = z>0 (sell A/buy B), -1 = buy A/sell B
        self._positioned: dict[tuple[str, str], int] = {}

    def _record(self, event: DomainEvent) -> None:
        if event.event_type != "market.bar":
            return
        symbol = event.aggregate_id
        self._closes.setdefault(symbol, []).append(float(event.payload["close"]))

    def _bar_ready(self, pair: tuple[str, str]) -> bool:
        a, b = pair
        return (
            len(self._closes.get(a, [])) >= self.config.lookback
            and len(self._closes.get(b, [])) >= self.config.lookback
        )

    def _spread_z(self, pair: tuple[str, str]) -> float:
        a, b = pair
        pa = self._closes[a][-self.config.lookback :]
        pb = self._closes[b][-self.config.lookback :]
        beta = estimate_beta(pa, pb, self.config.beta_mode)
        return z_score(rolling_spread(pa, pb, beta))

    def _make_intent(self, symbol: str, side: IntentSide, rationale: str) -> Intent:
        return Intent(
            side=side,
            instrument_symbol=symbol,
            hypothesis_id=self.config.hypothesis_id,
            strategy=STRATEGY,
            qty_rule=self.config.qty_rule,
            notional_usd=self.config.notional_usd,
            rationale=rationale,
        )

    def _entry_intents(self, pair: tuple[str, str], z: float) -> list[Intent]:
        a, b = pair
        if z > 0:  # Spread = P_a - beta*P_b rich -> sell A, buy B
            return [
                self._make_intent(a, IntentSide.SELL, "statarb_pairs_entry_sell_a_buy_b"),
                self._make_intent(b, IntentSide.BUY, "statarb_pairs_entry_sell_a_buy_b"),
            ]
        return [
            self._make_intent(a, IntentSide.BUY, "statarb_pairs_entry_buy_a_sell_b"),
            self._make_intent(b, IntentSide.SELL, "statarb_pairs_entry_buy_a_sell_b"),
        ]

    def _exit_intents(self, pair: tuple[str, str], direction: int) -> list[Intent]:
        a, b = pair
        if direction < 0:  # was buy A/sell B -> reverse
            return [
                self._make_intent(a, IntentSide.SELL, "statarb_pairs_exit"),
                self._make_intent(b, IntentSide.BUY, "statarb_pairs_exit"),
            ]
        return [
            self._make_intent(a, IntentSide.BUY, "statarb_pairs_exit"),
            self._make_intent(b, IntentSide.SELL, "statarb_pairs_exit"),
        ]

    def __call__(self, state: dict[str, Any], event: DomainEvent) -> list[Intent]:
        self._record(event)
        out: list[Intent] = []
        for pair in self.config.pairs:
            if not self._bar_ready(pair):
                continue
            z = self._spread_z(pair)
            pair_key: tuple[str, str] = (pair[0], pair[1])
            if pair_key in self._positioned:
                if in_position_action(z, self.config) == "exit":
                    direction = self._positioned.pop(pair_key)
                    out.extend(self._exit_intents(pair, direction))
            elif decision(z, self.config) == "entry":
                self._positioned[pair_key] = 1 if z > 0 else -1
                out.extend(self._entry_intents(pair, z))
        return out


__all__ = ["StatArbPairs", "STRATEGY", "PairsConfig"]
