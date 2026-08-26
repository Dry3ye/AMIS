"""Tests for ATOS API routes (Phase 7)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from atos.main import app


client = TestClient(app)


def test_health():
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.json()["service"] == "atos"


def test_list_strategies():
    resp = client.get("/api/v1/strategies")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["name"] == "strat.statarb.pairs"
    assert "parameters" in data[0]


def test_backtest_endpoint():
    req = {"strategy": "strat.statarb.pairs", "seed": 42, "n_flat": 180}
    resp = client.post("/api/v1/backtest", json=req)
    assert resp.status_code == 200
    data = resp.json()
    assert data["strategy"] == "strat.statarb.pairs"
    assert data["bars"] == 390
    assert data["fills"] == 12
    assert "metrics" in data
    metrics = data["metrics"]
    assert metrics["trade_count"] == 6
    assert metrics["total_pnl"] > 0


def test_backtest_with_custom_config():
    req = {
        "strategy": "strat.statarb.pairs",
        "seed": 123,
        "n_flat": 100,
        "config": {"beta_mode": "ols", "lookback": 50, "z_entry": 1.5},
    }
    resp = client.post("/api/v1/backtest", json=req)
    assert resp.status_code == 200
    data = resp.json()
    assert data["strategy"] == "strat.statarb.pairs"


def test_list_datasets():
    resp = client.get("/api/v1/datasets")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_list_runs():
    resp = client.get("/api/v1/runs")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_get_nonexistent_run():
    resp = client.get("/api/v1/runs/nonexistent-id")
    assert resp.status_code == 404


if __name__ == "__main__":
    pytest.main([__file__, "-v"])