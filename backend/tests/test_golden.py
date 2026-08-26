"""Tests for golden fixtures and parity (Phase 11)."""

from __future__ import annotations

import pytest

from atos.research.metrics import compute_metrics
from atos.research.synthetic import synthetic_bars
from atos.runtime.backtest import BacktestRuntime
from atos.strat.statarb.pairs import PairsConfig, StatArbPairs
from tests.golden.fixtures import get_golden_backtest


def test_golden_backtest_deterministic():
    """Verify the backtest produces exactly the golden fixture results."""
    golden = get_golden_backtest()
    config = golden["config"]
    expected = golden["expected"]

    bars = synthetic_bars(seed=config["seed"], n_flat=config["n_flat"])
    rt = BacktestRuntime(
        bars=bars,
        strategy=StatArbPairs(PairsConfig()),
        strategy_name=config["strategy"],
    )
    rt.run()
    metrics = compute_metrics(rt.fills)

    # Check exact match for all metrics
    actual = metrics.as_dict()
    
    # Metrics.as_dict() returns: trade_count, total_pnl, expectancy, win_rate, payoff_ratio, profit_factor, sharpe, max_drawdown, turnover
    metric_keys = [
        "trade_count", "total_pnl", "expectancy", "win_rate", "payoff_ratio",
        "profit_factor", "sharpe", "max_drawdown", "turnover"
    ]
    for key in metric_keys:
        expected_value = expected[key]
        actual_value = actual[key]
        if isinstance(expected_value, float):
            # Allow tiny floating point differences
            assert abs(actual_value - expected_value) < 0.0001, \
                f"{key}: expected {expected_value}, got {actual_value}"
        else:
            assert actual_value == expected_value, \
                f"{key}: expected {expected_value}, got {actual_value}"

    # Verify bars and fills from runtime
    assert len(bars) == expected["bars"]
    assert len(rt.fills) == expected["fills"]

    # Verify fill sequence matches exactly (excluding plan_id which is UUID-based)
    for i, (actual_fill, expected_fill) in enumerate(zip(rt.fills, golden["fill_sequence"])):
        # Skip plan_id comparison (UUID-based)
        assert actual_fill[1] == expected_fill["symbol"], f"Fill {i} symbol mismatch"
        assert actual_fill[2] == expected_fill["side"], f"Fill {i} side mismatch"
        assert abs(actual_fill[3] - expected_fill["price"]) < 0.0001, f"Fill {i} price mismatch"
        assert abs(actual_fill[4] - expected_fill["qty"]) < 0.0001, f"Fill {i} qty mismatch"


def _normalize_fills(fills: list[tuple[str, str, str, float, float]]) -> tuple:
    """Strip plan_id (UUID-based, intentionally non-deterministic)."""
    return tuple((s, side, round(p, 6), q) for _, s, side, p, q in fills)


def test_golden_backtest_reproducibility():
    """Run the same backtest multiple times - must produce identical results.

    plan_id fields are UUID-based and intentionally unique per run, so
    determinism is asserted on the executable content of fills (symbol,
    side, price, qty) plus the full metrics stack.
    """
    config = get_golden_backtest()["config"]
    
    results = []
    for _ in range(5):
        bars = synthetic_bars(seed=config["seed"], n_flat=config["n_flat"])
        rt = BacktestRuntime(
            bars=bars,
            strategy=StatArbPairs(PairsConfig()),
            strategy_name=config["strategy"],
        )
        rt.run()
        metrics = compute_metrics(rt.fills)
        results.append((
            _normalize_fills(rt.fills),
            metrics.as_dict(),
        ))
    
    # All runs must be identical
    first_fills, first_metrics = results[0]
    for fills, metrics in results[1:]:
        assert fills == first_fills, "Fill sequence not deterministic"
        assert metrics == first_metrics, "Metrics not deterministic"


def test_golden_config_variations():
    """Test that config changes produce expected different results."""
    golden = get_golden_backtest()
    base_config = golden["config"]
    
    # Change seed - should produce different results
    bars1 = synthetic_bars(seed=42, n_flat=180)
    bars2 = synthetic_bars(seed=123, n_flat=180)
    
    rt1 = BacktestRuntime(bars=bars1, strategy=StatArbPairs(PairsConfig()), strategy_name="test")
    rt2 = BacktestRuntime(bars=bars2, strategy=StatArbPairs(PairsConfig()), strategy_name="test")
    rt1.run()
    rt2.run()
    
    metrics1 = compute_metrics(rt1.fills)
    metrics2 = compute_metrics(rt2.fills)
    
    # Different seeds should produce different fills (at minimum different sequence)
    assert rt1.fills != rt2.fills, "Different seeds produced identical fills"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])