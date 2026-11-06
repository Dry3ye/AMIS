"""Phase 3: fills, E2E backtest, parity, adapter contract."""

import pytest
from atos.db.event_store import EventStore
from atos.db.migrate import migrate
from atos.domain.intent import Intent, IntentSide
from atos.events.types import MarketBarEvent
from atos.execution.mt5 import Mt5Adapter
from atos.execution.sim import SimulatedExchange
from atos.execution.types import OrderStatus, SubmissionAck, VenueError
from atos.kernel.execution import ExecutionPlanner
from atos.runtime.backtest import BacktestRuntime
from atos.runtime.base import SubmissionUncertainError
from atos.runtime.replay import ReplayRuntime

STRAT = "strat.statarb.pairs"


def bar(symbol, close, high=None, low=None):
    return MarketBarEvent(
        aggregate_id=symbol,
        payload={
            "open": close,
            "high": high if high is not None else close,
            "low": low if low is not None else close,
            "close": close,
            "volume": 1000.0,
        },
    )


def intent(side=IntentSide.BUY, stop=None, target=None, symbol="EURUSD"):
    return Intent(
        side=side,
        instrument_symbol=symbol,
        hypothesis_id="hyp.test",
        strategy=STRAT,
        qty_rule="fixed_100",
        stop=stop,
        target=target,
        rationale="test",
        metadata={"notional_usd": 100.0},
    )


def emit_once(signal_intent):
    fired = {"done": False}

    def _strategy(state, event):
        if not fired["done"]:
            fired["done"] = True
            return [signal_intent]
        return []

    return _strategy


def test_market_order_fills_on_next_bar_no_lookahead():
    rt = BacktestRuntime(
        bars=[bar("EURUSD", 100.0), bar("EURUSD", 101.0)],
        strategy=emit_once(intent()),
    )
    rt.run()
    # Plan submitted on bar 0 must NOT fill on bar 0 (same-bar look-ahead bias).
    assert rt.adapter.pending_count == 0
    assert len(rt.fills) == 1
    plan_id, symbol, side, price, qty = rt.fills[0]
    # cost.apply(101.0, buy) = 101 + 101*2/10000 + 101*5/10000/2
    assert price == pytest.approx(101.04545, abs=1e-4)
    assert qty == 100.0
    assert plan_id.startswith("plan.")


def test_limit_order_fills_at_limit_when_touched_and_not_when_not():
    touched = BacktestRuntime(
        bars=[bar("EURUSD", 100.0), bar("EURUSD", 99.0, low=98.5, high=99.5)],
        strategy=emit_once(intent(target=99.0)),
    )
    touched.run()
    assert len(touched.fills) == 1
    assert touched.fills[0][3] == 99.0

    untouched = BacktestRuntime(
        bars=[bar("EURUSD", 100.0), bar("EURUSD", 99.5, low=99.2, high=99.8)],
        strategy=emit_once(intent(target=99.0)),
    )
    untouched.run()
    assert untouched.fills == []
    assert untouched.adapter.pending_count == 1


def test_stop_order_fills_with_slippage_when_touched():
    rt = BacktestRuntime(
        bars=[bar("EURUSD", 100.0), bar("EURUSD", 102.5, low=101.0, high=103.0)],
        strategy=emit_once(intent(stop=102.0)),
    )
    rt.run()
    assert len(rt.fills) == 1
    # 102.0 + 102*2/10000 slippage = 102.0204
    assert rt.fills[0][3] == pytest.approx(102.0204, abs=1e-4)


def test_risk_settles_exposure_after_fill():
    rt = BacktestRuntime(
        bars=[bar("EURUSD", 100.0), bar("EURUSD", 101.0)],
        strategy=emit_once(intent()),
    )
    assert rt.risk.open_intent_count == 0
    rt.step(rt.bars[0])
    assert rt.risk.open_intent_count == 1
    rt.step(rt.bars[1])
    assert rt.risk.open_intent_count == 0


def test_backtest_and_replay_produce_identical_fills():
    bars = [
        bar("EURUSD", 100.0, low=99.0, high=101.0),
        bar("EURUSD", 101.0, low=100.0, high=102.0),
        bar("EURUSD", 102.0, low=101.0, high=103.0),
    ]
    bt = BacktestRuntime(bars=bars, strategy=emit_once(intent()))
    rp = ReplayRuntime(recorded_events=bars, strategy=emit_once(intent()))
    bt.run()
    rp.run()
    # Intent IDs are uuid4-random; parity is about deterministic price/qty.
    assert [(p, q) for _, _, _, p, q in bt.fills] == [(p, q) for _, _, _, p, q in rp.fills]
    assert len(bt.fills) == 1


def test_mt5_adapter_contract_unreachable_without_terminal():
    adapter = Mt5Adapter()
    ack = adapter.submit(ExecutionPlanner().plan(intent()))
    assert ack.status == OrderStatus.REJECTED
    assert ack.venue_error == VenueError.UNREACHABLE
    assert ack.plan_id.startswith("plan.")


def test_rejection_is_recorded_and_releases_reservation(tmp_path, monkeypatch):
    path = tmp_path / "events.db"
    migrate(path)
    exchange = SimulatedExchange()
    run_id = "run.rejected"
    with EventStore(path) as store:

        def reject(plan):
            attempted = store.events_by_run(run_id)[-1]
            assert attempted.event_type == "order.submitted"
            assert attempted.payload["plan_id"] == plan.plan_id
            return SubmissionAck(plan.plan_id, "venue-id", OrderStatus.REJECTED)

        monkeypatch.setattr(exchange, "submit", reject)
        runtime = BacktestRuntime(
            bars=[bar("EURUSD", 100.0)],
            strategy=emit_once(intent()),
            exchange=exchange,
            persistence=store,
            run_id=run_id,
        )
        runtime.run()
        rejected = store.events_by_run(run_id)[-1]

    assert rejected.event_type == "order.rejected"
    assert rejected.payload["ack_id"] == "venue-id"
    assert rejected.payload["reason"] == VenueError.ORDER_REJECTED.value
    assert runtime.risk.open_intent_count == 0
    assert runtime.risk.net_exposure_usd == 0.0


@pytest.mark.parametrize(
    "reason",
    ["submission_exception", "invalid_acknowledgement", "inconsistent_acknowledgement"],
)
def test_uncertain_submission_retains_risk_and_blocks_further_orders(tmp_path, monkeypatch, reason):
    path = tmp_path / "events.db"
    migrate(path)
    exchange = SimulatedExchange()
    submitted = []

    def uncertain(plan):
        submitted.append(plan.plan_id)
        if reason == "submission_exception":
            raise TimeoutError("connection lost")
        if reason == "invalid_acknowledgement":
            return SubmissionAck("different-plan", "venue-id")
        return SubmissionAck(
            plan.plan_id, "venue-id", OrderStatus.REJECTED, VenueError.PARTIAL_FILL
        )

    monkeypatch.setattr(exchange, "submit", uncertain)
    with EventStore(path) as store:
        runtime = BacktestRuntime(
            bars=[bar("EURUSD", 100.0)],
            strategy=lambda state, event: [intent(), intent()],
            exchange=exchange,
            persistence=store,
            run_id="run.uncertain",
        )
        with pytest.raises(SubmissionUncertainError):
            runtime.run()
        with pytest.raises(SubmissionUncertainError):
            runtime.step(bar("EURUSD", 101.0))
        event = store.events_by_run(runtime.run_id)[-1]

    assert event.event_type == "order.submission_uncertain"
    assert event.payload["reason"] == reason
    assert submitted == [event.payload["plan_id"]]
    assert runtime.risk.open_intent_count == 1
    assert runtime.risk.net_exposure_usd == intent().notional_usd
