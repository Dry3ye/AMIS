"""Determinism contract tests (ADR-006).

These assert the property the whole audit trail rests on: given identical
inputs and identical run identity, the recorded event stream — identity, time,
payload and order — is byte-for-byte reproducible. The previous suite only
compared fills, which let uuid4-based ids and wall-clock timestamps through.
"""

from __future__ import annotations

from datetime import UTC, datetime

from atos.db.event_store import EventStore
from atos.db.migrate import migrate
from atos.research.synthetic import synthetic_bars
from atos.runtime.backtest import BacktestRuntime
from atos.runtime.replay import ReplayRuntime
from atos.strat.statarb.pairs import PairsConfig, StatArbPairs

RUN_ID = "run.deterministic.1"
START = datetime(2020, 1, 1, tzinfo=UTC)


def _record_backtest(db_path, n_flat: int = 180) -> list[dict]:
    migrate(db_path)
    with EventStore(db_path) as store:
        runtime = BacktestRuntime(
            bars=synthetic_bars(seed=42, n_flat=n_flat),
            strategy=StatArbPairs(PairsConfig()),
            strategy_name="strat.statarb.pairs",
            persistence=store,
            run_id=RUN_ID,
            start=START,
        )
        runtime.run()
        return [event.model_dump(mode="json") for event in store.events_by_run(RUN_ID)]


def test_event_stream_is_reproducible_across_databases(tmp_path):
    first = _record_backtest(tmp_path / "a.db")
    second = _record_backtest(tmp_path / "b.db")
    assert first == second


def test_event_stream_carries_run_scoped_identity_and_time(tmp_path):
    events = _record_backtest(tmp_path / "a.db")  # >= lookback bars, so the strategy trades
    assert events
    for event in events:
        assert event["event_id"].startswith(f"evt.{RUN_ID}.")
        assert event["occurred_at"] >= START.isoformat()

    intent_ids = [
        e["payload"].get("intent_id") for e in events if e["event_type"] == "intent.created"
    ]
    assert intent_ids
    assert all(intent_id.startswith(f"int.{RUN_ID}.") for intent_id in intent_ids)


def test_replay_reproduces_backtest_fills(tmp_path):
    """Replaying the recorded bars must reproduce the decisions exactly."""
    migrate(tmp_path / "bt.db")
    migrate(tmp_path / "rp.db")
    with EventStore(tmp_path / "bt.db") as store:
        backtest = BacktestRuntime(
            bars=synthetic_bars(seed=42, n_flat=180),
            strategy=StatArbPairs(PairsConfig()),
            strategy_name="strat.statarb.pairs",
            persistence=store,
            run_id=RUN_ID,
            start=START,
        )
        backtest.run()
        recorded = store.events_by_run(RUN_ID)

    with EventStore(tmp_path / "rp.db") as store:
        replay = ReplayRuntime(
            recorded_events=recorded,
            strategy=StatArbPairs(PairsConfig()),
            strategy_name="strat.statarb.pairs",
            persistence=store,
            run_id="run.replay.1",
            start=START,
        )
        replay.run()

    assert [fill[1:] for fill in backtest.fills] == [fill[1:] for fill in replay.fills]


def test_plan_ids_are_deterministic(tmp_path):
    first = _record_backtest(tmp_path / "a.db")
    plan_ids = [e["payload"]["plan_id"] for e in first if e["event_type"] == "order.submitted"]
    assert plan_ids
    assert all(plan_id.startswith(f"plan.int.{RUN_ID}.") for plan_id in plan_ids)
