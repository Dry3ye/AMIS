from datetime import UTC, datetime, timedelta

import pytest
from atos.research.execution_costs import ResearchCosts
from atos.research.session_sim import (
    ExecutionPolicy,
    InstrumentEconomics,
    SessionBar,
    SessionSimulator,
    Signal,
    SizingPolicy,
)
from atos.strat.session.context import aligned, bias
from atos.strat.session.studio import Rule

T = datetime(2025, 1, 6, 8, tzinfo=UTC)


def bar(i, o=100, h=101, low=99, c=100):
    return SessionBar(T + timedelta(minutes=5 * i), o, h, low, c)


@pytest.mark.parametrize("minutes", [15, 60])
def test_completed(minutes):
    n = minutes // 5
    history = [bar(i, c=101) for i in range(n)]
    assert bias(history, bar(n - 1).timestamp, minutes) == 0
    assert bias(history + [bar(n, c=99)], bar(n + 1).timestamp, minutes) == 1
    assert bias(history[1:], bar(n).timestamp, minutes) == 0


def test_context():
    history = [bar(i) for i in range(5)] + [bar(5, 100, 101, 97, 98), bar(6, 98, 103, 98, 102)]

    def check(b, kind):
        return aligned(history, b.timestamp, b, True, "off", kind, True)

    assert check(bar(7), "choch")
    assert not check(bar(7), "bos")
    assert not check(bar(7, 100, 101, 95, 96), "choch")
    assert not check(bar(8), "choch")
    history.append(bar(7, 102, 105, 102, 104))
    assert check(bar(8), "bos")
    assert not check(bar(8), "choch")


def simulate(rows, mode="half_be", short=False, step=0.01):
    bars = [bar(0)] + [bar(i + 1, *row) for i, row in enumerate(rows)]
    if short:
        bars = [
            bar(i, 200 - b.open, 200 - b.low, 200 - b.high, 200 - b.close)
            for i, b in enumerate(bars)
        ]
    signal = Signal(
        side="short" if short else "long",
        model="s",
        session_name="London",
        session_date="2025-01-06",
        signal_time=T,
        signal_close=100,
        stop_price=102 if short else 98,
        target_price=96 if short else 104,
        metadata={"management": mode},
    )
    return SessionSimulator(
        economics=InstrumentEconomics("XAUUSD", 0.01, step, step, 1),
        costs=ResearchCosts(fee_per_fill_usd=0.1),
        sizing=SizingPolicy(mode="fixed_units", units=1),
        execution=ExecutionPolicy(),
        timeframe="5m",
    ).run(bars, lambda i, _: [signal] if i == 0 else [])


@pytest.mark.parametrize("short", [True, False])
def test_partial(short):
    result = simulate([(100, 103, 99, 102), (102, 103, 99, 100)], short=short)
    (t,) = result.trades
    assert t.entry_time != t.exit_time
    assert t.planned_risk == 2 and t.gross_pnl == 1
    assert t.fees == pytest.approx(0.3) and t.net_pnl == pytest.approx(0.7)
    assert t.stop_price == (102 if short else 98)
    assert "half_exit" in t.flags
    assert "breakeven_armed" in t.flags


def test_ambiguity():
    result = simulate([(100, 105, 97, 101)])
    assert result.ambiguous_bars == 1 and result.trades[0].net_pnl == -2.2
    assert simulate([(100, 105, 99, 104)]).trades[0].net_pnl == 2.7
    assert (
        simulate([(100, 102, 99, 101), (101, 102, 99, 100)], "breakeven").trades[0].net_pnl == -0.2
    )
    assert simulate([(100, 102, 99, 101), (101, 102, 98, 100)], "half").trades[0].net_pnl == -0.3
    assert (
        simulate([(100, 102, 99, 101)], step=1).rejections[0]["reason"] == "unsplittable_quantity"
    )
    with pytest.raises(ValueError):
        Rule(management="half", target_r=1)


def test_studio(client):
    headers = {"X-AMIS-Research": "1"}
    root = "/api/v1/studio/"
    rule = Rule(stop_mode="candle", management="half_be", threshold=0, target_r=2)
    assert client.post(
        root + "rules", headers=headers, json={"label": "Managed", "rule": rule.model_dump()}
    ).json() == [rule.key]
    response = client.post(root + "trial", headers=headers, json={"rule_id": rule.key})
    assert response.status_code == 200, response.text
    assert response.json()["trade_count"] > 0


def test_context_search():
    from atos.research.discovery import propose

    rows = []
    for _ in range(128):
        rule, parent = propose(42, None, rows, explore_context=True)
        assert (rule, parent) == propose(42, None, rows, explore_context=True)
        assert any(v != "off" for v in (rule.bias, rule.zone, rule.structure))
        assert rule.management == "fixed" or rule.target_r > 1
        rows.append(dict(rule=rule.model_dump(), rule_id=rule.key, score=0.1, reason="eligible"))
    assert len({r["rule_id"] for r in rows}) == 128
    assert {r["rule"]["version"] for r in rows} == {"v1", "v2"}
    assert any(r["rule"].get("management") == "half_be" for r in rows)
