"""Tests for ATOS API routes: happy paths and the error contract."""

from __future__ import annotations


def test_health(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "atos"
    assert body["database"].endswith("atos.db")


def test_legacy_health_alias(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_list_strategies(client):
    resp = client.get("/api/v1/strategies")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    assert data[0]["name"] == "strat.statarb.pairs"
    assert data[0]["parameters"]["lookback"] == 100
    assert data[1]["name"] == "research.data_validation"
    assert data[1]["parameters"]["emits_orders"] is False


def test_backtest_endpoint(client):
    req = {"strategy": "strat.statarb.pairs", "seed": 42, "n_flat": 180}
    resp = client.post("/api/v1/backtest", json=req)
    assert resp.status_code == 201
    data = resp.json()
    assert data["strategy"] == "strat.statarb.pairs"
    assert data["bars"] == 390
    assert data["fills"] == 12
    assert data["metrics"]["trade_count"] == 6
    assert data["metrics"]["total_pnl"] > 0
    assert data["run_id"].startswith("run.")


def test_backtest_is_persisted_and_journalled(client):
    """A run returned over HTTP must be retrievable, with events and journal."""
    created = client.post("/api/v1/backtest", json={"n_flat": 180}).json()
    run_id = created["run_id"]

    runs = client.get("/api/v1/runs").json()
    assert [r["run_id"] for r in runs] == [run_id]
    assert runs[0]["status"] == "completed"

    detail = client.get(f"/api/v1/runs/{run_id}").json()
    assert detail["run_id"] == run_id
    # market.bar per bar + intent/order events
    assert len(detail["events"]) > created["bars"]
    event_types = {e["event_type"] for e in detail["events"]}
    assert {"market.bar", "intent.created", "intent.admitted", "order.filled"} <= event_types
    # Deterministic, run-scoped identity (ADR-006)
    assert all(e["event_id"].startswith(f"evt.{run_id}.") for e in detail["events"])

    journal = client.get(f"/api/v1/journal/run/{run_id}").json()
    kinds = sorted(entry["entry_type"] for entry in journal)
    assert kinds.count("run_summary") == 1
    assert kinds.count("trade_review") == created["metrics"]["trade_count"]


def test_backtest_with_custom_config(client):
    req = {
        "strategy": "strat.statarb.pairs",
        "seed": 123,
        "n_flat": 100,
        "config": {"beta_mode": "ols", "lookback": 50, "z_entry": 1.5},
    }
    resp = client.post("/api/v1/backtest", json=req)
    assert resp.status_code == 201
    assert resp.json()["strategy"] == "strat.statarb.pairs"


def test_backtest_rejects_unknown_config_key(client):
    resp = client.post("/api/v1/backtest", json={"config": {"nope": 1}})
    assert resp.status_code == 422


def test_backtest_rejects_out_of_bounds_bar_count(client):
    assert client.post("/api/v1/backtest", json={"n_flat": -1}).status_code == 422
    assert client.post("/api/v1/backtest", json={"n_flat": 2_000_000}).status_code == 422


def test_backtest_rejects_inconsistent_config(client):
    resp = client.post("/api/v1/backtest", json={"config": {"z_entry": 5.0, "z_kill": 4.0}})
    assert resp.status_code == 422
    assert "z_kill" in resp.json()["detail"]


def test_backtest_rejects_unknown_strategy(client):
    assert client.post("/api/v1/backtest", json={"strategy": "strat.nope"}).status_code == 422


def test_list_datasets(client):
    resp = client.get("/api/v1/datasets")
    assert resp.status_code == 200
    assert resp.json() == []


def test_register_dataset(client):
    payload = {
        "dataset_id": "ds.1",
        "symbol": "XAUUSD",
        "timeframe": "1h",
        "source": "csv",
        "rows": 10,
    }
    resp = client.post("/api/v1/datasets", json=payload)
    assert resp.status_code == 201
    assert resp.json()["dataset_id"] == "ds.1"
    assert [d["dataset_id"] for d in client.get("/api/v1/datasets").json()] == ["ds.1"]


def test_duplicate_dataset_is_conflict_not_500(client):
    payload = {"dataset_id": "ds.dup", "symbol": "XAUUSD", "timeframe": "1h", "source": "csv"}
    assert client.post("/api/v1/datasets", json=payload).status_code == 201
    resp = client.post("/api/v1/datasets", json=payload)
    assert resp.status_code == 409
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert "already exists" in resp.json()["detail"]


def test_list_runs(client):
    resp = client.get("/api/v1/runs")
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_nonexistent_run(client):
    resp = client.get("/api/v1/runs/nonexistent-id")
    assert resp.status_code == 404


def test_journal_for_unknown_run_is_404(client):
    assert client.get("/api/v1/journal/run/nope").status_code == 404


def test_unknown_api_path_is_not_masked_by_spa(client):
    assert client.get("/api/v1/does-not-exist").status_code == 404
