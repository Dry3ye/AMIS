"""Independent order-timing, source round-trip and research-boundary checks."""

from datetime import UTC, datetime, timedelta

import pytest
from atos.api.deps import get_db_path
from atos.api.pine_lab import Research
from atos.db.connection import managed_connection
from atos.db.migrate import migrate
from atos.errors import ValidationError
from atos.main import app
from atos.research.pine.language import compile_pine
from atos.research.pine.runtime import Runtime
from atos.research.session_sim import SessionBar
from atos.services.pine_lab import export_source, research
from fastapi.testclient import TestClient

# Independent scheduled-order fixture. No user-supplied strategy source is published.
SOURCE = """//@version=6
strategy("Pine Lab test fixture", margin_long=1)
target = input.float(110.0, "Target price", minval=101.0)
length = input.int(5, "Warmup bars", minval=1)
window = input.session("1200-1205", "Test window")
active(string s) => not na(time(timeframe.period, s, "UTC"))
inside = active(window)
var int visits = 0
if inside and not inside[1] and bar_index >= length
    visits := visits + 1
    strategy.entry("Test", strategy.long, qty=2, limit=100)
    strategy.exit("Bracket", from_entry="Test", stop=95, limit=target)
"""


def bar(i, o, h, low, c):
    return SessionBar(datetime(2025, 1, 1, tzinfo=UTC) + timedelta(minutes=5 * i), o, h, low, c)


def run(source, bars, **kwargs):
    return Runtime(
        compile_pine(source), tick_size=0.01, point_value=1, timeframe="5", **kwargs
    ).run(bars)


def test_next_bar_limit_and_linked_exit_hand_calculation():
    source = """//@version=6
strategy("Timing", margin_long=1)
if bar_index == 0
    strategy.entry("L", strategy.long, qty=2, limit=100)
    strategy.exit("X", from_entry="L", stop=95, limit=110)
"""
    # Signal candle touches the target but cannot fill its newly created order.
    result = run(
        source,
        [bar(0, 102, 120, 98, 105), bar(1, 105, 108, 99, 104), bar(2, 104, 112, 103, 111)],
        spread=1,
        fee=2,
    )
    assert result["trade_count"] == 1
    trade = result["trades"][0]
    assert trade["entry_price"] == 100
    assert trade["exit_price"] == 110
    assert trade["net_pnl"] == 14  # 20 gross, 2 spread, 4 fees.
    assert trade["entry_time"] == bar(1, 105, 108, 99, 104).timestamp.isoformat()


def test_gap_limit_improves_price_and_stop_slippage_is_adverse():
    source = """//@version=6
strategy("Gap", margin_long=1, slippage=2)
if bar_index == 0
    strategy.entry("L", strategy.long, qty=1, limit=100)
    strategy.exit("X", from_entry="L", stop=95, limit=110)
"""
    result = run(
        source, [bar(0, 105, 106, 104, 105), bar(1, 98, 99, 97, 98), bar(2, 93, 94, 92, 93)]
    )
    assert result["trades"][0]["entry_price"] == 98
    assert result["trades"][0]["exit_price"] == pytest.approx(92.98)


def test_cancel_before_next_bar_prevents_fill():
    source = """//@version=6
strategy("Cancel")
if bar_index == 0
    strategy.entry("L", strategy.long, qty=1, limit=90)
if bar_index == 1
    strategy.cancel("L")
"""
    result = run(
        source, [bar(0, 100, 101, 99, 100), bar(1, 100, 101, 95, 100), bar(2, 100, 101, 80, 100)]
    )
    assert result["open_position"] is None
    assert result["pending_orders"] == 0


def test_state_history_ternary_and_else_if():
    source = """//@version=6
strategy("State")
var int count = 0
if close > 100
    count := count + 1
else if close < 90
    count := 0
else
    count := count
always = count == 1 ? 5 : 7
if bar_index == 2 and count == 2 and count[1] == 1 and always == 7
    strategy.entry("L", strategy.long)
"""
    result = run(
        source,
        [
            bar(0, 95, 96, 94, 95),
            bar(1, 101, 102, 100, 101),
            bar(2, 102, 103, 101, 102),
            bar(3, 103, 104, 102, 103),
        ],
    )
    assert result["open_position"]["quantity"] == 1


def research_bars(days=14):
    bars = []
    for i in range(288 * days):
        minute = (i % 288) * 5
        values = (95, 100, 90, 95)
        if minute == 720:
            values = (105, 110, 104, 105)
        elif minute == 725:
            values = (105, 108, 99, 105)
        elif minute == 730:
            values = (105, 130, 103, 125)
        bars.append(bar(i, *values))
    return bars


def test_session_strategy_executes_limit_trade_and_round_trips():
    source = SOURCE
    result = run(source, research_bars(2))
    assert result["trade_count"] == 2
    assert result["trades"][0]["entry_price"] == 100
    assert result["trades"][0]["reason"] == "target"
    assert result["trades"][0]["net_pnl"] == pytest.approx(20)
    program = compile_pine(source)
    changed = export_source(program, {"target": 115.0, "length": 24})
    assert "target = input.float(115.0," in changed
    assert "length = input.int(24," in changed
    assert changed.count("strategy.entry(") == 1
    assert "strategy.exit(" in changed
    values = {i["name"]: i["default"] for i in compile_pine(changed).inputs}
    assert values["target"] == 115
    assert run(changed, research_bars(2))["trade_count"] == 2
    assert export_source(program, {}) == source


@pytest.mark.parametrize(
    "code",
    [
        'x = request.security("X", "60", close)',
        'x = __import__("os")',
        "while true\n    x = 1",
        "x = strategy.unknown",
    ],
)
def test_unsupported_source_fails_closed(code):
    with pytest.raises(ValidationError):
        compile_pine('//@version=6\nstrategy("Reject")\n' + code)


def test_unsupported_broker_mode_fails():
    with pytest.raises(ValidationError, match="process_orders_on_close"):
        run(
            '//@version=6\nstrategy("Reject", process_orders_on_close=true)',
            [bar(0, 100, 101, 99, 100)],
        )


def seed_dataset(db_path):
    migrate(db_path)
    bars = research_bars()
    with managed_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO datasets(dataset_id,symbol,timeframe,source,canonical_instrument_id,rows) "
            "VALUES('msg','TEST','5m','test','TEST',?)",
            (len(bars),),
        )
        conn.executemany(
            "INSERT INTO market_bars(dataset_id,sequence,occurred_at,provider_symbol,"
            "open,high,low,close) VALUES('msg',?,?,'TEST',?,?,?,?)",
            [
                (i, b.timestamp.isoformat(), b.open, b.high, b.low, b.close)
                for i, b in enumerate(bars)
            ],
        )
    return bars


def test_research_persistence_and_training_only_selection(tmp_path):
    db = tmp_path / "pine.db"
    seed_dataset(db)
    body = Research(
        source=SOURCE,
        dataset_id="msg",
        tick_size=0.01,
        point_value=1,
        search={"target": [105, 110, 115]},
        candidates=4,
        minimum_trades=2,
    )
    result = research(db, body)
    assert result["split"]["training_bars"] == 9 * 288
    assert result["split"]["later_bars"] == 5 * 288
    assert result["status"] == "training_candidate"
    assert result["selected_overrides"]["target"] == 115
    assert result["selected_later"]["trade_count"] == 5
    with managed_connection(db) as conn:
        assert conn.execute("SELECT count(*) FROM pine_research").fetchone()[0] == 1
    with pytest.raises(ValidationError, match="sizing fixed"):
        research(db, body.model_copy(update={"search": {"riskPct": [1, 2]}}))


def test_api_inspect_run_reload_and_header(tmp_path):
    db = tmp_path / "api.db"
    seed_dataset(db)
    app.dependency_overrides[get_db_path] = lambda: db
    try:
        client = TestClient(app)
        headers = {"X-AMIS-Research": "1"}
        assert client.post("/api/v1/pine/inspect", json={"source": SOURCE}).status_code == 403
        response = client.post("/api/v1/pine/inspect", headers=headers, json={"source": SOURCE})
        assert response.status_code == 200
        assert len(response.json()["inputs"]) == 3
        result = client.post(
            "/api/v1/pine/research",
            headers=headers,
            json={
                "source": SOURCE,
                "dataset_id": "msg",
                "tick_size": 0.01,
                "point_value": 1,
                "candidates": 1,
            },
        )
        assert result.status_code == 200, result.text
        report = result.json()
        assert report["status"] == "no_improvement_found"
        assert client.get("/api/v1/pine/runs/" + report["run_id"], headers=headers).json() == report
        assert len(client.get("/api/v1/pine/runs", headers=headers).json()) == 1
    finally:
        app.dependency_overrides.clear()


def test_drawing_derived_orders_are_rejected_even_in_dead_branch():
    with pytest.raises(ValidationError, match="drawing-derived"):
        compile_pine("""//@version=6
strategy("Reject")
x = line.get_price(1, bar_index)
y = x + 2
if false
    strategy.entry("L", strategy.long, limit=y)
""")


def test_recursive_helpers_are_rejected():
    with pytest.raises(ValidationError, match="Recursive"):
        compile_pine("""//@version=6
strategy("Reject")
f(float x) => f(x)
y = f(close)
""")


def test_indicator_history_and_ema_seed():
    program = compile_pine("""//@version=6
strategy("Indicators")
s = ta.sma(close, 2)
e = ta.ema(close, 3)
cross = ta.crossover(close, s)
""")
    runtime = Runtime(program, tick_size=0.01, point_value=1, timeframe="5")
    runtime.run([bar(0, 100, 101, 99, 100), bar(1, 102, 103, 101, 102), bar(2, 104, 105, 103, 104)])
    assert list(runtime.history["s"]) == [None, 101, 103]
    assert list(runtime.history["e"]) == [100, 101, 102.5]


def test_future_bars_do_not_change_prefix_trades():
    source = SOURCE
    prefix = research_bars(2)
    before = run(source, prefix)["trades"]
    suffix = [bar(i, 1000, 1100, 900, 1050) for i in range(len(prefix), len(prefix) + 288)]
    after = run(source, prefix + suffix)["trades"]
    assert after[: len(before)] == before


def test_short_gap_and_same_bar_path():
    source = """//@version=6
strategy("Short", margin_short=1)
if bar_index == 0
    strategy.entry("S", strategy.short, qty=2, limit=100)
    strategy.exit("X", from_entry="S", stop=110, limit=90)
"""
    result = run(source, [bar(0, 95, 96, 94, 95), bar(1, 98, 105, 89, 91)])
    assert result["trade_count"] == 1
    assert result["trades"][0]["net_pnl"] == pytest.approx(20)


def test_unseen_data_cannot_change_selected_parameters(tmp_path):
    db = tmp_path / "split.db"
    seed_dataset(db)
    body = Research(
        source=SOURCE,
        dataset_id="msg",
        tick_size=0.01,
        point_value=1,
        search={"target": [105, 110, 115]},
        candidates=4,
        minimum_trades=2,
    )
    first = research(db, body)
    with managed_connection(db) as conn:
        conn.execute(
            "UPDATE market_bars SET open=open*2,high=high*2,low=low*2,close=close*2 "
            "WHERE sequence >= ?",
            (9 * 288,),
        )
    second = research(db, body)
    assert first["selected_overrides"] == second["selected_overrides"]
    assert first["baseline_training"] == second["baseline_training"]
    assert first["dataset_sha256"] != second["dataset_sha256"]


def test_default_percent_commission_reconciles_to_both_fill_notionals():
    source = """//@version=6
strategy("Commission", margin_long=1, commission_value=0.1)
if bar_index == 0
    strategy.entry("L", strategy.long, qty=2, limit=100)
    strategy.exit("X", from_entry="L", stop=95, limit=110)
"""
    result = run(source, [bar(0, 105, 106, 104, 105), bar(1, 100, 111, 99, 110)])
    # 20 gross minus 0.1% of the 200 entry and 220 exit notionals.
    assert result["trades"][0]["net_pnl"] == pytest.approx(19.58)
