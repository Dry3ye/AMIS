"""Phase 6: research metrics + deterministic synthetic harness + CLI backtest."""

import pytest
from atos.cli import main
from atos.research.metrics import (
    Metrics,
    Trade,
    compute_metrics,
    pair_fills,
)
from atos.research.synthetic import cointegrated_pairs, synthetic_bars
from atos.strat.statarb.pairs import PairsConfig, StatArbPairs


def _fill(symbol: str, side: str, price: float, qty: float = 100.0):
    return (f"plan.{side}.{symbol}", symbol, side, price, qty)


def test_pair_fills_short_round_trip():
    trades = pair_fills(
        [
            _fill("XAUUSD", "sell", 102.0),
            _fill("XAUUSD", "buy", 100.0),
        ]
    )
    assert trades == [
        Trade(
            symbol="XAUUSD", entry_side="sell", entry_price=102.0, exit_price=100.0, quantity=100.0
        )
    ]
    assert trades[0].pnl == pytest.approx(200.0)


def test_pair_fills_long_round_trip():
    trades = pair_fills(
        [
            _fill("EURUSD", "buy", 1.1000),
            _fill("EURUSD", "sell", 1.1050),
        ]
    )
    assert trades[0].pnl == pytest.approx(0.5)


def test_pair_fills_drops_unclosed_leg():
    trades = pair_fills(
        [
            _fill("XAUUSD", "sell", 102.0),
            _fill("XAUUSD", "buy", 100.0),
            _fill("XAUUSD", "buy", 98.0),  # unclosed second leg -> no trade
        ]
    )
    assert len(trades) == 1
    assert trades[0].pnl == pytest.approx(200.0)


def test_compute_metrics_stack():
    fills = [
        _fill("A", "sell", 102.0),
        _fill("A", "buy", 100.0),  # +200
        _fill("B", "buy", 50.0),
        _fill("B", "sell", 49.0),  # -100
    ]
    m = compute_metrics(fills)
    assert isinstance(m, Metrics)
    assert m.trade_count == 2
    assert m.total_pnl == pytest.approx(100.0)
    assert m.expectancy == pytest.approx(50.0)
    assert m.win_rate == pytest.approx(0.5)
    assert m.payoff_ratio == pytest.approx(2.0)
    assert m.profit_factor == pytest.approx(2.0)
    # Equity sequence [200, 100]: peak 200, max drawdown 100 after the loss
    assert m.max_drawdown == pytest.approx(100.0)
    assert m.turnover == pytest.approx(200.0)


def test_metrics_rounds_to_schema_safe_dict():
    m = compute_metrics(
        [
            _fill("A", "buy", 1.0, qty=1.0),
            _fill("A", "sell", 1.1, qty=1.0),
        ]
    )
    d = m.as_dict()
    assert set(d) == {
        "trade_count",
        "total_pnl",
        "expectancy",
        "win_rate",
        "payoff_ratio",
        "profit_factor",
        "sharpe",
        "max_drawdown",
        "turnover",
    }
    assert d["trade_count"] == 1
    assert d["total_pnl"] == pytest.approx(0.1, abs=1e-6)


def test_synthetic_data_is_deterministic_and_shaped():
    a = cointegrated_pairs(seed=7)
    b = cointegrated_pairs(seed=7)
    assert a == b
    flat = sum(1 for pa, pb in a if abs(pa - pb) < 0.1)
    assert flat > len(a) * 0.9
    # Spike section exists (leg A far above joint)
    assert any(pa - pb > 3.0 for pa, pb in a)


def test_synthetic_bars_interleave_both_legs():
    bars = synthetic_bars(seed=1, n_flat=10)
    ids = [b.aggregate_id for b in bars]
    assert ids[:2] == ["XAUUSD", "XAGUSD"]
    assert len(bars) % 2 == 0


def test_golden_backtest_produces_round_trips():
    bars = synthetic_bars(seed=42, n_flat=180)
    from atos.runtime.backtest import BacktestRuntime

    rt = BacktestRuntime(bars=bars, strategy=StatArbPairs(PairsConfig()))
    rt.run()
    assert len(rt.fills) >= 4 and len(rt.fills) % 2 == 0
    metrics = compute_metrics(rt.fills)
    # Synthetic spike->reversion must yield a profitable short on leg A
    assert metrics.trade_count >= 2
    assert metrics.total_pnl > 0


def test_cli_backtest_runs_to_completion(capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "cli.db"))
    code = main(["backtest", "--seed", "42", "--n-flat", "120"])
    out = capsys.readouterr().out
    assert code == 0
    assert "run_id=run." in out
    assert "bars=" in out
    assert "fills=" in out
    assert "trade_count=" in out and "sharpe=" in out
    assert "profit_factor=" in out


def test_cli_backtest_persists_the_run(capsys, tmp_path, monkeypatch):
    """`atos backtest` must produce a run visible to `atos run list`."""
    db = tmp_path / "cli.db"
    monkeypatch.setenv("ATOS_DB_PATH", str(db))
    assert main(["backtest", "--n-flat", "120"]) == 0
    run_id = [
        line.split("=", 1)[1]
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("run_id=")
    ][0]

    assert main(["run", "list"]) == 0
    assert run_id in capsys.readouterr().out


def test_cli_unknown_command_exits_nonzero():
    with pytest.raises(SystemExit):
        main(["does-not-exist"])
