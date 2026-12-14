import pytest
from atos.research.evaluation import bootstrap, evaluate

HISTORY = dict(
    fixture=False,
    baseline=dict(trades=80, pnl=45),
    gated_pnl=20,
    windows=[{}, dict(decision="include", pnl=10), dict(decision="include", pnl=10)],
)


def trades(values, cost=0):
    return [
        dict(net_pnl=x, spread_cost=cost, slippage_cost=0, fees=0, exit_time=str(i))
        for i, x in enumerate(values)
    ]


def test_paths():
    assert bootstrap([-2] * 30) == dict(paths=500, loss_fraction=1, p05_net=-60, p95_drawdown=60)
    assert bootstrap([2] * 30) == dict(paths=500, loss_fraction=0, p05_net=60, p95_drawdown=0)
    values = [-4, 2, 3, 1, -1, 1] * 5
    assert bootstrap(values) == bootstrap(values)


def test_catchup_and_terminal_retirement():
    ledger = trades([2] * 30 + [-1] * 20 + [10] * 70)
    whole = evaluate(HISTORY, ledger)
    result = None
    for n in [1, 29, 30, 39, 45, 50, 120]:
        result = evaluate(HISTORY, ledger[:n], result)
        if n < 30:
            assert result["stage"] == "observing"
        if n == 39:
            assert result["checked"] == 30
    assert result == whole
    assert whole["stage"] == "retired"
    assert [(e["after"], e["closed"]) for e in whole["events"]] == [
        ("promoted", 30),
        ("watch", 40),
        ("retired", 50),
    ]
    assert whole["metrics"]["sample"] == 60


@pytest.mark.parametrize(
    ("history", "ledger", "reason"),
    [
        (dict(HISTORY, fixture=True), trades([10] * 30), "Synthetic"),
        (dict(HISTORY, gated_pnl=-1), trades([10] * 30), "Historical"),
        (HISTORY, trades([1] * 30, 1), "Doubling"),
        (HISTORY, trades([0] * 29 + [5]), "best trade"),
        (HISTORY, trades([-2] * 10 + [1] * 10 + [2] * 10), "Bootstrap"),
    ],
)
def test_gates(history, ledger, reason):
    result = evaluate(history, ledger)
    assert result["stage"] != "promoted"
    assert reason in result["reason"]


def test_can_recover_from_watch():
    result = evaluate(HISTORY, trades([5] * 30 + [-1] * 10 + [5] * 10))
    assert [e["after"] for e in result["events"]] == ["promoted", "watch", "promoted"]
