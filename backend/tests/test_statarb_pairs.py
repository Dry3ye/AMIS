"""Phase 5: StatArb pairs module — signals, module, golden pipeline."""

import pytest
from atos.domain.intent import IntentSide
from atos.events.types import MarketBarEvent
from atos.runtime.backtest import BacktestRuntime
from atos.strat.statarb.pairs import STRATEGY, PairsConfig, StatArbPairs
from atos.strat.statarb.pairs.signals.cointegration import estimate_beta
from atos.strat.statarb.pairs.signals.entry_exit import decision, in_position_action
from atos.strat.statarb.pairs.signals.spread import z_score

CFG = PairsConfig(lookback=50, z_entry=2.0, z_exit=0.5, z_kill=6.0)


def bar(symbol, close):
    return MarketBarEvent(
        aggregate_id=symbol,
        payload={
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1000.0,
        },
    )


def coint_series(n=180, joint=181, spur=52):
    """Base cointegrated series + one spike on leg A to force entry + reversion."""
    pairs = []
    for _ in range(spur):
        pairs.append((joint, joint))  # flat spread -> z ~ 0
    for _ in range(n):
        pairs.append((joint, joint))
    # 4-sigma divergence: leg A spikes then reverts
    pairs.extend([(joint + 4.0, joint)] * 3)
    pairs.extend([(joint + 2.0, joint)] * 3)
    pairs.extend([(joint + 1.0, joint)] * 4)
    pairs.extend([(joint, joint)] * 5)
    return pairs


COINT = coint_series()


def test_beta_fixed_and_ols():
    assert estimate_beta([1.0, 2.0], [1.0, 2.0], "fixed") == 1.0
    beta = estimate_beta([2.0, 4.0, 8.0], [1.0, 2.0, 4.0], "ols")
    assert beta == pytest.approx(2.0, abs=1e-9)


def test_z_score_known_value():
    spread = [0.0, 0.0, 0.0, 2.0]
    # pstdev = sqrt(0.75) ~ 0.8660; mean = 0.5; z = (2 - 0.5)/0.8660 ~ 1.732
    assert z_score(spread) == pytest.approx(1.73205, abs=1e-4)


def test_rules_thresholds():
    assert decision(2.0, CFG) == "entry"
    assert decision(1.9, CFG) == "wait"
    assert in_position_action(0.5, CFG) == "exit"
    assert in_position_action(6.0, CFG) == "exit"
    assert in_position_action(1.0, CFG) == "hold"


def test_module_emits_pair_entry_then_direction_reversed_exit():
    mod = StatArbPairs(CFG)
    intents: list = []
    for a, b in COINT:
        intents.extend(mod({}, bar("XAUUSD", a)))
        intents.extend(mod({}, bar("XAGUSD", b)))
    # One or more round trips in pairs; every pair is (A, B) legs
    assert len(intents) >= 4 and len(intents) % 2 == 0
    assert all(i.strategy == STRATEGY for i in intents)
    assert all(i.hypothesis_id == CFG.hypothesis_id for i in intents)
    legs = [
        (intents[i].instrument_symbol, intents[i + 1].instrument_symbol)
        for i in range(0, len(intents), 2)
    ]
    assert all(leg == ("XAUUSD", "XAGUSD") for leg in legs)
    # First signal is the +z entry: leg A rich -> sell A / buy B
    assert intents[0].side == IntentSide.SELL
    assert intents[1].side == IntentSide.BUY

    # Every position is eventually reversed: sells of A == buys of A (and B)
    def counts(symbol, side):
        return sum(1 for i in intents if i.instrument_symbol == symbol and i.side == side)

    assert counts("XAUUSD", IntentSide.SELL) == counts("XAUUSD", IntentSide.BUY)
    assert counts("XAGUSD", IntentSide.BUY) == counts("XAGUSD", IntentSide.SELL)


def test_golden_pipeline_e2e_and_determinism():
    bars = []
    for a, b in COINT:
        bars.append(bar("XAUUSD", a))
        bars.append(bar("XAGUSD", b))

    def run_once():
        rt = BacktestRuntime(
            bars=bars,
            strategy=StatArbPairs(CFG),
        )
        rt.run()
        return [(p, q) for _, _, _, p, q in rt.fills]

    f1 = run_once()
    f2 = run_once()
    # plan ids embed uuid4; determinism is about prices/quantities
    assert f1 == f2
    assert len(f1) >= 4 and len(f1) % 2 == 0
    assert all(p > 0 and q > 0 for p, q in f1)
