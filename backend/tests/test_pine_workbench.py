"""Major-release acceptance tests using independent synthetic prices, never user source."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from atos.api.deps import get_db_path
from atos.db.connection import managed_connection
from atos.db.migrate import migrate
from atos.errors import ConflictError, ValidationError
from atos.main import app
from atos.research.pine import data, reproduce, tradingview
from atos.research.pine.language import compile_pine
from atos.research.pine.models import ChartImport, Plan
from atos.research.pine.runtime import Runtime
from atos.research.pine.variants import apply_edits, guard_variant
from atos.research.session_sim import SessionBar
from atos.services import pine_ai, pine_paper
from atos.services import pine_workbench as wb
from fastapi.testclient import TestClient

SOURCE = """//@version=6
strategy("Independent workbench fixture", initial_capital=10000, margin_long=1)
target = input.float(110.0, "Target", minval=101.0, maxval=125.0)
window = input.session("1200-1205", "Window")
active(string s) => not na(time(timeframe.period, s, "UTC"))
inside = active(window)
if inside and not inside[1]
    strategy.entry("Fixture", strategy.long, qty=2, limit=100)
    strategy.exit("Bracket", from_entry="Fixture", stop=95, limit=target)
"""


def rows(days=20):
    result = []
    for i in range(288 * days):
        minute = i % 288 * 5
        prices = {
            720: (105, 110, 104, 105),
            725: (105, 108, 99, 105),
            730: (105, 130, 103, 125),
        }.get(minute, (95, 100, 90, 95))
        result.append(
            SessionBar(datetime(2025, 1, 1, tzinfo=UTC) + timedelta(minutes=5 * i), *prices)
        )
    return result


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "workbench.db"
    migrate(path)
    return path


def seed(db):
    return data.import_chart(
        db,
        ChartImport(
            csv=reproduce.bar_csv(rows()),
            instrument_id="TEST",
            timeframe="5m",
            tick_size=0.01,
            point_value=1,
            quantity_step=1,
            minimum_quantity=1,
        ),
    )["dataset_id"]


def plan(db, **kwargs):
    return Plan(
        source=SOURCE,
        dataset_id=seed(db),
        candidates=5,
        minimum_trades=2,
        validation_min_trades=1,
        folds=1,
        search={"target": [110, 115]},
        **kwargs,
    )


def complete(db, **kwargs):
    key = wb.submit(db, plan(db, **kwargs))
    wb.work(db, key)
    job = wb.get(db, key)
    assert job["status"] == "completed", job.get("error")
    return key, job


def test_logic_variants_change_conditions_preserve_sizing_and_execute():
    for mode in ("trend", "momentum", "candle"):
        candidate = guard_variant(SOURCE, mode)
        assert candidate["diff"] and candidate["source"] != SOURCE
        result = Runtime(
            compile_pine(candidate["source"]), tick_size=0.01, point_value=1, timeframe="5"
        ).run(rows(2))
        assert result["rejected_orders"] == 0
    with pytest.raises(ValidationError, match="position-sizing"):
        apply_edits(
            SOURCE, [{"find": "qty=2", "replace": "qty=200"}], "Risk change", "Disallowed", "test"
        )


def test_chart_csv_identity_economics_and_no_duplicate_mutation(db):
    key = seed(db)
    bars, meta = data.load(db, key, "2025-01-02", "2025-01-04")
    assert len(bars) == 576
    assert meta["spec"]["quantity_step"] == 1
    assert meta["audit"]["dates"] == 2
    assert seed(db) == key
    with pytest.raises(ValidationError):
        data.read_csv("time,open,high,low,close\n1,1,2,0,1\n1,1,2,1,1")


def test_three_way_selection_stress_walk_forward_and_bundle_replay(db):
    key, job = complete(db)
    report = job["report"]
    assert report["selected"]["overrides"] == {"target": 115}
    assert report["split"]["training_bars"] == 12 * 288
    assert report["split"]["validation_bars"] == 4 * 288
    assert report["split"]["final_bars"] == 4 * 288
    assert report["selected_final"]["trade_count"] == 4
    assert len(report["walk_forward"]) == 1
    assert report["diff"]
    assert report["final_passed_exploratory_screen"]
    assert reproduce.replay(reproduce.bundle(db, key))["reproduced"]
    with pytest.raises(ConflictError, match="reserved/exposed"):
        wb.submit(db, plan(db))
    repeat = wb.submit(db, plan(db, allow_reused_final=True))
    assert wb.get(db, repeat)["checkpoint"]["reused_final"]


def test_final_price_changes_cannot_change_selected_source(db):
    _, first = complete(db)
    with managed_connection(db) as conn:
        conn.execute(
            "UPDATE market_bars SET open=open*2,high=high*2,low=low*2,close=close*2 "
            "WHERE sequence>=?",
            (16 * 288,),
        )
    _, second = complete(db)
    assert first["report"]["selected"]["sha256"] == second["report"]["selected"]["sha256"]
    assert first["report"]["baseline_training"] == second["report"]["baseline_training"]
    assert (
        first["report"]["selected_final"]["net_pnl"]
        != second["report"]["selected_final"]["net_pnl"]
    )


def test_restart_resume_preserves_completed_trials(db):
    key = wb.submit(db, plan(db))
    with managed_connection(db) as conn:
        conn.execute("UPDATE pine_jobs SET status='running' WHERE job_id=?", (key,))
    wb.recover(db)
    assert wb.get(db, key)["status"] == "interrupted"
    wb.resume(db, key)
    wb.work(db, key)
    job = wb.get(db, key)
    assert job["status"] == "completed", job.get("error")
    evaluations = job["checkpoint"]["evaluations"]
    wb.work(db, key)
    assert wb.get(db, key)["checkpoint"]["evaluations"] == evaluations


def test_cancel_queue_releases_unexposed_final_and_runtime_cancels(db):
    key = wb.submit(db, plan(db))
    wb.cancel(db, key)
    assert wb.get(db, key)["status"] == "cancelled"
    wb.submit(db, plan(db))
    with pytest.raises(ValidationError, match="cancelled"):
        Runtime(
            compile_pine(SOURCE),
            tick_size=0.01,
            point_value=1,
            timeframe="5",
            cancelled=lambda: True,
        ).run(rows(1))


def test_paper_only_accepts_new_completed_bars_and_duplicates_are_idempotent(db):
    key, _ = complete(db)
    started = datetime(2025, 2, 1, tzinfo=UTC)
    session = pine_paper.create(db, key, started)
    bars = [SessionBar(started + timedelta(minutes=5 * i), 100, 101, 99, 100) for i in range(3)]
    csv = reproduce.bar_csv(bars)
    result = pine_paper.append(db, session, csv, clock=started + timedelta(hours=1))
    assert result["accepted"] == 3
    assert pine_paper.append(db, session, csv, clock=started + timedelta(hours=1))["accepted"] == 0
    with pytest.raises(ValidationError, match="predating"):
        pine_paper.append(
            db, session, reproduce.bar_csv(rows(1)), clock=started + timedelta(hours=1)
        )
    pine_paper.stop(db, session)
    with pytest.raises(ConflictError, match="stopped"):
        pine_paper.append(db, session, csv, clock=started + timedelta(hours=1))


def test_tradingview_pair_csv_and_mismatch_detection():
    text = (
        "Trade #,Type,Date and time,Signal,Price USD,Position size (qty),Net P&L USD\n"
        "1,Entry long,2025-01-01 12:05,Buy,100,2,0\n"
        "1,Exit long,2025-01-01 12:10,Exit,110,2,20\n"
    )
    trades = tradingview.parse(text, "UTC")
    assert trades[0]["quantity"] == 2
    assert tradingview.compare(trades, trades, price=0.01, seconds=0, quantity=0.01, pnl=0.01)[
        "closed_trade_parity"
    ]
    wrong = [{**trades[0], "exit_price": 90}]
    comparison = tradingview.compare(trades, wrong, price=0.01, seconds=0, quantity=0.01, pnl=0.01)
    assert not comparison["closed_trade_parity"]
    assert "exit_price" in comparison["differences_first_200"][0]["fields"]


def test_ai_edits_validated_and_cloud_needs_explicit_consent(monkeypatch):
    monkeypatch.setenv("ATOS_OLLAMA_MODEL", "fixture-model")
    content = json.dumps(
        {
            "interpretation": "Independent entry condition test",
            "candidates": [
                {
                    "label": "Candle",
                    "hypothesis": "Direction agreement reduces false entries.",
                    "edits": [
                        {
                            "find": "if inside and not inside[1]",
                            "replace": "if inside and not inside[1] and close > open",
                        }
                    ],
                }
            ],
        }
    )

    def post(self, url, **kwargs):
        assert url.startswith("http://127.0.0.1:11434")
        assert "final" not in kwargs["json"]["messages"][-1]["content"].lower()
        return httpx.Response(
            200, json={"message": {"content": content}}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx.Client, "post", post)
    result = pine_ai.propose(SOURCE, "Reduce false entries", "ollama")
    assert len(result["candidates"]) == 1 and not result["rejected"]
    monkeypatch.setenv("ATOS_OPENAI_MODEL", "fixture-cloud")
    monkeypatch.setenv("OPENAI_API_KEY", "private-test-key")
    with pytest.raises(ValidationError, match="consent"):
        pine_ai.propose(SOURCE, "Test", "openai", False)


def test_api_queues_and_reports_without_blocking(monkeypatch, db):
    monkeypatch.setattr(wb, "start_worker", lambda _: None)
    app.dependency_overrides[get_db_path] = lambda: db
    try:
        client = TestClient(app)
        headers = {"X-AMIS-Research": "1"}
        assert client.get("/api/v1/pine-workbench/capabilities").status_code == 403
        assert (
            client.get("/api/v1/pine-workbench/capabilities", headers=headers).json()["version"]
            == wb.VERSION
        )
        request = plan(db).model_dump()
        queued = client.post("/api/v1/pine-workbench/jobs", headers=headers, json=request)
        assert queued.status_code == 202, queued.text
        key = queued.json()["job_id"]
        assert (
            client.get("/api/v1/pine-workbench/jobs/" + key, headers=headers).json()["status"]
            == "queued"
        )
        assert (
            client.post(
                "/api/v1/pine-workbench/jobs/" + key + "/cancel", headers=headers
            ).status_code
            == 200
        )
    finally:
        app.dependency_overrides.clear()


def test_sizing_helper_cannot_be_rewritten_to_inflate_results():
    original = SOURCE.replace("target =", "f() => 2\ntarget =").replace("qty=2", "qty=f()")
    with pytest.raises(ValidationError, match="position-sizing"):
        apply_edits(
            original,
            [{"find": "f() => 2", "replace": "f() => 200"}],
            "Inflation",
            "Disallowed",
            "test",
        )


def test_extended_indicators_have_hand_checked_seeds_and_values():
    source = """//@version=6
strategy("Indicators")
r = ta.rsi(close, 3)
w = ta.wma(close, 3)
s = ta.stdev(close, 3)
a = ta.rma(close, 3)
"""
    prices = [1, 2, 3, 2, 4]
    bars = [
        SessionBar(
            datetime(2025, 1, 1, tzinfo=UTC) + timedelta(minutes=5 * i), v, v + 0.1, v - 0.1, v
        )
        for i, v in enumerate(prices)
    ]
    runtime = Runtime(compile_pine(source), tick_size=0.01, point_value=1, timeframe="5")
    runtime.run(bars)
    assert runtime.history["r"][3] == pytest.approx(100 * 2 / 3)
    assert runtime.history["r"][4] == pytest.approx(100 * 5 / 6)
    assert runtime.history["w"][2] == pytest.approx(14 / 6)
    assert runtime.history["s"][2] == pytest.approx((2 / 3) ** 0.5)
    assert runtime.history["a"][4] == pytest.approx(8 / 3)


def test_intrabar_coverage_changes_only_fill_path_and_rejects_mismatch(db):
    t = datetime(2025, 1, 1, tzinfo=UTC)
    parent = [
        SessionBar(t, 100, 101, 99, 100),
        SessionBar(t + timedelta(minutes=5), 100, 111, 94, 100),
    ]
    children = []
    values = [
        (100, 101, 99, 100),
        *([(100, 100, 100, 100)] * 4),
        (100, 111, 100, 110),
        (110, 110, 94, 95),
        (95, 100, 95, 100),
        (100, 100, 100, 100),
        (100, 100, 100, 100),
    ]
    for i, v in enumerate(values):
        children.append(SessionBar(t + timedelta(minutes=i), *v))

    def register(bars, timeframe):
        return data.import_chart(
            db,
            ChartImport(
                csv=reproduce.bar_csv(bars),
                instrument_id="INTRA",
                timeframe=timeframe,
                tick_size=0.01,
                point_value=1,
                quantity_step=1,
                minimum_quantity=1,
            ),
        )["dataset_id"]

    parent_id = register(parent, "5m")
    child_id = register(children, "1m")
    stored, meta = data.load(db, parent_id)
    mapped = data.intrabars(db, stored, meta, child_id, 0.01)
    source = """//@version=6
strategy("Intrabar", initial_capital=1000, margin_long=1)
if bar_index == 0
    strategy.entry("L", strategy.long, qty=1, limit=100)
    strategy.exit("X", from_entry="L", stop=95, limit=110)
"""
    ordinary = Runtime(compile_pine(source), tick_size=0.01, point_value=1, timeframe="5").run(
        stored
    )
    detailed = Runtime(
        compile_pine(source), tick_size=0.01, point_value=1, timeframe="5", execution_bars=mapped
    ).run(stored)
    assert ordinary["trades"][0]["net_pnl"] == -5
    assert detailed["trades"][0]["net_pnl"] == 10
    assert detailed["trades"][0]["exit_time"] == (t + timedelta(minutes=5)).isoformat()
    broken = children.copy()
    broken[5] = SessionBar(broken[5].timestamp, 100, 112, 100, 110)
    with pytest.raises(ValidationError, match="aggregation"):
        data.intrabars(db, stored, meta, register(broken, "1m"), 0.01)


def test_live_cancel_and_interrupted_resume_checkpoint(db, monkeypatch):
    key = wb.submit(db, plan(db))
    original_run = Runtime.run
    stopping = threading.Event()
    calls = []

    def stop_after_one(self, bars):
        calls.append(self.program.source)
        if len(calls) == 2:
            stopping.set()
        return original_run(self, bars)

    monkeypatch.setattr(Runtime, "run", stop_after_one)
    wb.work(db, key, stopping)
    interrupted = wb.get(db, key)
    assert interrupted["status"] == "interrupted"
    assert interrupted["checkpoint"]["evaluations"] == 1
    monkeypatch.setattr(Runtime, "run", original_run)
    wb.resume(db, key)
    wb.work(db, key)
    assert wb.get(db, key)["status"] == "completed"
    other = wb.submit(db, plan(db, allow_reused_final=True))

    def cancel_during_run(self, bars):
        wb.cancel(db, other)
        return original_run(self, bars)

    monkeypatch.setattr(Runtime, "run", cancel_during_run)
    wb.work(db, other)
    assert wb.get(db, other)["status"] == "cancelled"


def test_stress_multiplier_charges_declared_commission_and_quantity_steps():
    source = """//@version=6
strategy("Costs", initial_capital=10000, margin_long=1, commission_value=0.1)
if bar_index == 0
    strategy.entry("L", strategy.long, 2.7, 100)
    strategy.exit("X", from_entry="L", stop=95, limit=110)
"""
    t = datetime(2025, 1, 1, tzinfo=UTC)
    bars = [
        SessionBar(t, 105, 106, 104, 105),
        SessionBar(t + timedelta(minutes=5), 100, 111, 99, 110),
    ]
    normal = Runtime(
        compile_pine(source),
        tick_size=0.01,
        point_value=1,
        timeframe="5",
        quantity_step=1,
        minimum_quantity=1,
    ).run(bars)
    stress = Runtime(
        compile_pine(source),
        tick_size=0.01,
        point_value=1,
        timeframe="5",
        quantity_step=1,
        minimum_quantity=1,
        cost_multiplier=2,
    ).run(bars)
    assert normal["trades"][0]["quantity"] == 2
    assert normal["net_pnl"] == pytest.approx(19.58)
    assert stress["net_pnl"] == pytest.approx(19.16)
