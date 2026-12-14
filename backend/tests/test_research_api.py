"""Session-research API tests: import, run, read back and export over HTTP.

These exercise the same services the CLI uses, so a run created here must be
byte-identical to a run created from the command line for the same inputs.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from typing import Any

import pytest
from atos.research.demo import _fixture_csv
from atos.research.session_fixtures import mixed_fixture

API = "/api/v1/research"


def fixture_csv() -> str:
    """The labelled fixture rendered as CSV text, exactly as an operator export."""
    return _fixture_csv(mixed_fixture()).decode()


def _import(client: Any, dataset_id: str = "ds.api") -> dict:
    payload = {
        "dataset_id": dataset_id,
        "filename": "xauusd_5m.csv",
        "instrument_id": "XAUUSD",
        "timeframe": "5m",
        "content": fixture_csv(),
    }
    response = client.post(f"{API}/datasets", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _run(client: Any, **overrides: Any) -> dict:
    payload: dict[str, Any] = {
        "instrument_id": "XAUUSD",
        "dataset_id": "ds.api",
        "costs": {"spread_price": 0.30, "slippage_price": 0.05, "fee_per_fill_usd": 0.05},
    }
    payload.update(overrides)
    response = client.post(f"{API}/runs", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


# --------------------------------------------------------------------------- #
# Datasets
# --------------------------------------------------------------------------- #


def test_preview_validates_without_writing(client) -> None:
    response = client.post(
        f"{API}/datasets/preview",
        json={"filename": "xau.csv", "instrument_id": "XAUUSD", "content": fixture_csv()},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rows"] == 4536
    assert body["validation"]["status"] == "valid"
    # Preview must not create the dataset.
    assert client.get(f"{API}/datasets").json() == []


def test_import_persists_the_dataset_and_spec(client) -> None:
    body = _import(client)
    assert body["dataset_id"] == "ds.api"
    assert body["rows"] == 4536
    assert body["validation"]["missing_bars"] == 0

    listing = client.get(f"{API}/datasets").json()
    assert [row["dataset_id"] for row in listing] == ["ds.api"]
    assert listing[0]["timeframe"] == "5m"

    spec = client.get(f"{API}/datasets/ds.api").json()["spec"]
    assert spec["instrument_id"] == "XAUUSD"
    assert spec["source_checksum"] == body["checksum"]


def test_duplicate_dataset_id_is_a_conflict(client) -> None:
    _import(client)
    payload = {
        "dataset_id": "ds.api",
        "filename": "xau.csv",
        "instrument_id": "XAUUSD",
        "content": fixture_csv(),
    }
    response = client.post(f"{API}/datasets", json=payload)
    assert response.status_code == 409


def test_naive_timestamps_require_acknowledgement(client) -> None:
    naive = "timestamp,open,high,low,close\n2026-01-05 08:00:00,1,2,0.5,1.5\n"
    payload = {
        "dataset_id": "ds.naive",
        "filename": "naive.csv",
        "instrument_id": "XAUUSD",
        "content": naive,
    }
    response = client.post(f"{API}/datasets", json=payload)
    assert response.status_code == 422

    payload["acknowledge_naive_utc"] = True
    # Two bars only, so validation rejects it for insufficient data — but the
    # timestamp objection itself is gone.
    response = client.post(f"{API}/datasets", json=payload)
    assert response.status_code != 422 or "naive" not in response.text.lower()


def test_malformed_csv_is_rejected(client) -> None:
    payload = {
        "dataset_id": "ds.bad",
        "filename": "bad.csv",
        "instrument_id": "XAUUSD",
        "content": "timestamp,open,high\n2026-01-05T08:00:00Z,1,2\n",
    }
    response = client.post(f"{API}/datasets", json=payload)
    assert response.status_code == 422
    assert client.get(f"{API}/datasets").json() == []


def test_unknown_instrument_is_a_validation_error(client) -> None:
    payload = {
        "dataset_id": "ds.x",
        "filename": "x.csv",
        "instrument_id": "UNKNOWN",
        "content": "timestamp,open,high,low,close\n",
    }
    response = client.post(f"{API}/datasets", json=payload)
    assert response.status_code == 422


def test_delete_dataset_removes_it(client) -> None:
    _import(client, "ds.temp")
    assert client.delete(f"{API}/datasets/ds.temp").status_code == 204
    assert client.get(f"{API}/datasets").json() == []
    assert client.get(f"{API}/datasets/ds.temp").status_code == 404


def test_get_unknown_dataset_is_404(client) -> None:
    assert client.get(f"{API}/datasets/ds.nope").status_code == 404


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #


def test_run_from_imported_dataset(client) -> None:
    _import(client)
    body = _run(client)
    assert body["status"] == "completed"
    assert body["bars"] == 4536
    assert body["trades"] == 10
    assert body["report"]["net_pnl"] == pytest.approx(-1.12284)
    assert body["report"]["coverage"] == pytest.approx(10 / 54, abs=1e-6)


def test_run_is_deterministic_across_calls(client) -> None:
    _import(client)
    first = _run(client)
    second = _run(client)
    # Same inputs => same run_id. Repeating a run is a replay, not a new experiment.
    assert first["run_id"] == second["run_id"]
    assert first["report"] == second["report"]


def test_fixture_run_matches_dataset_run(client) -> None:
    """The fixture is imported through the same service, so results must agree."""
    _import(client)
    from_dataset = _run(client)
    from_fixture = _run(client, dataset_id=None, use_fixture=True)
    assert from_fixture["report"]["net_pnl"] == pytest.approx(
        from_dataset["report"]["net_pnl"], abs=1e-9
    )
    assert from_fixture["trades"] == from_dataset["trades"]


def test_run_requires_a_dataset_or_the_fixture(client) -> None:
    response = client.post(f"{API}/runs", json={"instrument_id": "XAUUSD"})
    assert response.status_code == 422


def test_run_against_missing_dataset_is_404(client) -> None:
    response = client.post(f"{API}/runs", json={"dataset_id": "ds.missing"})
    assert response.status_code == 404


def test_run_rejects_unknown_model(client) -> None:
    _import(client)
    response = client.post(f"{API}/runs", json={"dataset_id": "ds.api", "models": ["moon_phase"]})
    assert response.status_code == 422


def test_run_rejects_negative_costs(client) -> None:
    _import(client)
    response = client.post(
        f"{API}/runs",
        json={"dataset_id": "ds.api", "costs": {"spread_price": -1.0}},
    )
    assert response.status_code == 422


def test_run_rejects_extra_fields(client) -> None:
    """Unknown keys are a client bug, not something to ignore silently."""
    _import(client)
    response = client.post(f"{API}/runs", json={"dataset_id": "ds.api", "leverage": 1000})
    assert response.status_code == 422


def test_single_model_run_isolates_one_model(client) -> None:
    _import(client)
    auto = _run(client)
    sweep = _run(client, model="sweep_reclaim", models=["sweep_reclaim"], auto=False)
    assert sweep["report"]["by_model"].keys() == {"sweep_reclaim"}
    assert sweep["trades"] == auto["report"]["by_model"]["sweep_reclaim"]["trades"]


# --------------------------------------------------------------------------- #
# Read-back and export
# --------------------------------------------------------------------------- #


def test_list_runs_and_get_detail(client) -> None:
    _import(client)
    created = _run(client)
    listing = client.get(f"{API}/runs").json()
    assert any(row["run_id"] == created["run_id"] for row in listing)

    detail = client.get(f"{API}/runs/{created['run_id']}").json()
    # Read-back payloads are the stored envelopes: {run_id, status, report, created_at}.
    assert detail["report"]["report"]["trade_count"] == created["trades"]
    assert detail["report"]["status"] == "completed"
    assert len(detail["trades"]) == created["trades"]
    assert detail["manifest"]["manifest"]["dataset"]["dataset_id"] == "ds.api"


def test_unknown_run_is_404(client) -> None:
    for path in ("", "/report", "/manifest", "/trades", "/export"):
        assert client.get(f"{API}/runs/run.000000000000{path}").status_code == 404


def test_trades_as_csv_reconciles_with_the_report(client) -> None:
    _import(client)
    created = _run(client)
    response = client.get(f"{API}/runs/{created['run_id']}/trades?format=csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]

    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert len(rows) == created["trades"]
    net = sum(float(row["net_pnl_usd"]) for row in rows)
    assert net == pytest.approx(created["report"]["net_pnl"], abs=1e-9)


def test_trades_as_json(client) -> None:
    _import(client)
    created = _run(client)
    response = client.get(f"{API}/runs/{created['run_id']}/trades")
    assert response.status_code == 200
    assert len(response.json()) == created["trades"]


def test_export_returns_a_zip_with_all_artefacts(client) -> None:
    _import(client)
    created = _run(client)
    response = client.get(f"{API}/runs/{created['run_id']}/export")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = set(archive.namelist())
        assert names == {"trades.csv", "report.json", "manifest.json"}
        report = json.loads(archive.read("report.json"))
        assert report["report"]["trade_count"] == created["trades"]
        assert len(archive.read("trades.csv").splitlines()) == created["trades"] + 1


def test_report_and_manifest_endpoints(client) -> None:
    _import(client)
    created = _run(client)
    report = client.get(f"{API}/runs/{created['run_id']}/report").json()
    manifest = client.get(f"{API}/runs/{created['run_id']}/manifest").json()
    assert report["report"]["net_pnl"] == created["report"]["net_pnl"]
    assert report["run_id"] == created["run_id"]
    assert manifest["run_id"] == created["run_id"]
    assert manifest["config_hash"]


# --------------------------------------------------------------------------- #
# Target selection
# --------------------------------------------------------------------------- #


def test_target_selection_compares_all_multiples(client) -> None:
    _import(client)
    response = client.post(
        f"{API}/target-selection",
        json={"dataset_id": "ds.api", "training_end": "2026-01-20T00:00:00Z"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [row["model"] for row in body["models"]] == [
        "opening_break",
        "trend_pullback",
        "sweep_reclaim",
    ]
    for row in body["models"]:
        assert [c["target_r"] for c in row["candidates"]] == [1.0, 1.5, 2.0, 2.5]
        assert row["selected"] is False
        assert row["reason"] == "insufficient_samples"


def test_target_selection_requires_a_source(client) -> None:
    response = client.post(f"{API}/target-selection", json={"instrument_id": "XAUUSD"})
    assert response.status_code == 422


def test_target_selection_does_not_create_a_run(client) -> None:
    _import(client)
    client.post(f"{API}/target-selection", json={"dataset_id": "ds.api"})
    assert client.get(f"{API}/runs").json() == []


# --------------------------------------------------------------------------- #
# Session calendar
# --------------------------------------------------------------------------- #


def test_sessions_are_reported_in_exchange_and_display_time(client) -> None:
    response = client.get(f"{API}/sessions?reference=2026-01-05")
    assert response.status_code == 200, response.text
    rows = {row["name"]: row for row in response.json()}
    assert rows["London"]["start_local"] == "08:00"
    assert rows["London"]["end_local"] == "16:30"
    assert rows["London"]["duration_minutes"] == 510
    assert rows["NewYork"]["start_local"] == "09:30"
    assert rows["NewYork"]["end_local"] == "16:00"
    assert rows["NewYork"]["duration_minutes"] == 390
    assert rows["London"]["display_timezone"] == "Africa/Johannesburg"


def test_session_offsets_follow_daylight_saving(client) -> None:
    """Never hardcode a UTC offset: London is +2h from SAST in winter, +1h in summer."""
    winter = {r["name"]: r for r in client.get(f"{API}/sessions?reference=2026-01-05").json()}
    summer = {r["name"]: r for r in client.get(f"{API}/sessions?reference=2026-07-06").json()}
    assert winter["London"]["display_example"] == "10:00–18:30"
    assert summer["London"]["display_example"] == "09:00–17:30"
    # New York sits 7h behind SAST in January and 6h in July.
    assert winter["NewYork"]["display_example"] == "16:30–23:00"
    assert summer["NewYork"]["display_example"] == "15:30–22:00"


def test_sessions_reject_a_weekend_reference(client) -> None:
    assert client.get(f"{API}/sessions?reference=2026-01-03").status_code == 422


def test_sessions_reject_a_malformed_reference(client) -> None:
    assert client.get(f"{API}/sessions?reference=not-a-date").status_code == 422


def test_session_durations_do_not_change_with_dst(client) -> None:
    """A session is a wall-clock window; its length is constant even when the offset moves."""
    for day in ("2026-01-05", "2026-07-06"):
        rows = {r["name"]: r for r in client.get(f"{API}/sessions?reference={day}").json()}
        assert rows["London"]["duration_minutes"] == 510
        assert rows["NewYork"]["duration_minutes"] == 390
