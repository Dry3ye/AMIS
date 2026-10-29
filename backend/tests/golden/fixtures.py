"""Golden fixtures for deterministic testing (Phase 11)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

FIXTURES_DIR = Path(__file__).parent / "golden"


def load_fixture(name: str) -> dict[str, Any]:
    """Load a golden fixture by name."""
    path = FIXTURES_DIR / f"{name}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Golden fixture not found: {path}")
    return yaml.safe_load(path.read_text())


def save_fixture(name: str, data: dict[str, Any]) -> None:
    """Save a golden fixture (for initial generation)."""
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIXTURES_DIR / f"{name}.yaml"
    path.write_text(yaml.dump(data, sort_keys=False, default_flow_style=False))


# Pre-defined golden fixtures for the P0 stat arb pipeline
# These match the ACTUAL deterministic output from the current implementation
GOLDEN_BACKTEST_RESULTS = {
    "name": "statarb_pairs_golden",
    "description": "Deterministic backtest result for strat.statarb.pairs on synthetic data",
    "config": {
        "strategy": "strat.statarb.pairs",
        "seed": 42,
        "n_flat": 180,
        "pairs": [["XAUUSD", "XAGUSD"]],
        "beta_mode": "fixed",
        "lookback": 100,
        "z_entry": 2.0,
        "z_exit": 0.5,
        "z_kill": 6.0,
        "qty_rule": "fixed_100",
        "notional_usd": 100.0,
    },
    "expected": {
        "bars": 390,
        "fills": 12,
        "trade_count": 6,
        "total_pnl": 101.45,
        "expectancy": 16.908333,
        "win_rate": 0.166667,
        "payoff_ratio": 11.173178,
        "profit_factor": 2.234636,
        "sharpe": 0.207028,
        "max_drawdown": 82.17,
        "turnover": 600.0,
    },
    "fill_sequence": [
        {
            "plan_id": "plan.int.63e6a6ca.0",
            "symbol": "XAGUSD",
            "side": "buy",
            "price": 181.08145000000002,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.a4db08b3.0",
            "symbol": "XAUUSD",
            "side": "sell",
            "price": 184.91675,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.073b7c7b.0",
            "symbol": "XAUUSD",
            "side": "buy",
            "price": 185.08325,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.4d974999.0",
            "symbol": "XAGUSD",
            "side": "sell",
            "price": 180.91854999999998,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.23a5c75d.0",
            "symbol": "XAGUSD",
            "side": "buy",
            "price": 181.08145000000002,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.1285e463.0",
            "symbol": "XAUUSD",
            "side": "sell",
            "price": 184.91675,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.87af29c5.0",
            "symbol": "XAUUSD",
            "side": "buy",
            "price": 185.08325,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.c172da08.0",
            "symbol": "XAGUSD",
            "side": "sell",
            "price": 180.91854999999998,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.39dcaee6.0",
            "symbol": "XAGUSD",
            "side": "buy",
            "price": 181.08145000000002,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.6bef3f89.0",
            "symbol": "XAUUSD",
            "side": "sell",
            "price": 182.91765,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.6997c06e.0",
            "symbol": "XAGUSD",
            "side": "sell",
            "price": 180.91854999999998,
            "qty": 100.0,
        },
        {
            "plan_id": "plan.int.cf90929f.0",
            "symbol": "XAUUSD",
            "side": "buy",
            "price": 181.08145000000002,
            "qty": 100.0,
        },
    ],
}


def get_golden_backtest() -> dict[str, Any]:
    """Get the golden backtest fixture."""
    return GOLDEN_BACKTEST_RESULTS
