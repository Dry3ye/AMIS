"""Export artefacts must be faithful, stable and safe to open in a spreadsheet."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest
from atos.errors import NotFoundError
from atos.research.demo import _fixture_csv, run_demo
from atos.research.execution_costs import ResearchCosts
from atos.research.export import TRADE_COLUMNS, export_run
from atos.research.session_fixtures import mixed_fixture
from atos.research.session_sim import ExecutionPolicy, SizingPolicy
from atos.services.imports import ImportService
from atos.services.session_backtest import SessionRunRequest, SessionRunService
from atos.strat.session import SessionConfig


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> dict:
    """Import once and run once; export is exercised from that single run."""
    directory = tmp_path_factory.mktemp("export")
    db_path = directory / "atos.db"
    payload = _fixture_csv(mixed_fixture())
    ImportService(db_path).import_csv(
        payload,
        dataset_id="ds.export",
        filename="xau.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
    )
    result = SessionRunService(db_path).run(
        SessionRunRequest(
            instrument_id="XAUUSD",
            dataset_id="ds.export",
            config=SessionConfig(instrument_id="XAUUSD"),
            costs=ResearchCosts(spread_price=0.30, slippage_price=0.05, fee_per_fill_usd=0.05),
            sizing=SizingPolicy(mode="fixed_units", units=1.0),
            execution=ExecutionPolicy(mode="next_open"),
            model="auto",
        )
    )
    return {"db_path": db_path, "run_id": result.run_id, "report": result.report}


def test_export_writes_all_three_artefacts(tmp_path: Path, prepared: dict) -> None:
    summary = export_run(prepared["db_path"], prepared["run_id"], tmp_path / "out")
    for key in ("trades_path", "report_path", "manifest_path"):
        assert Path(summary[key]).exists(), key
    assert summary["trade_count"] == prepared["report"]["trade_count"]


def test_export_trade_csv_matches_the_report(tmp_path: Path, prepared: dict) -> None:
    summary = export_run(prepared["db_path"], prepared["run_id"], tmp_path / "out")
    with Path(summary["trades_path"]).open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == list(TRADE_COLUMNS)
    assert len(rows) == prepared["report"]["trade_count"]
    # Costs add up: the CSV total must equal the persisted report total.
    net = sum(float(row["net_pnl_usd"]) for row in rows)
    assert net == pytest.approx(prepared["report"]["net_pnl"], abs=1e-9)
    gross = sum(float(row["gross_pnl_usd"]) for row in rows)
    assert gross == pytest.approx(prepared["report"]["gross_pnl"], abs=1e-9)
    costs = sum(
        float(row["spread_cost_usd"]) + float(row["slippage_cost_usd"]) + float(row["fees_usd"])
        for row in rows
    )
    assert costs == pytest.approx(prepared["report"]["total_costs"], abs=1e-9)


def test_export_json_is_stable_across_repeats(tmp_path: Path, prepared: dict) -> None:
    first = export_run(prepared["db_path"], prepared["run_id"], tmp_path / "a")
    second = export_run(prepared["db_path"], prepared["run_id"], tmp_path / "b")
    for key in ("trades_path", "report_path", "manifest_path"):
        assert Path(first[key]).read_bytes() == Path(second[key]).read_bytes()


def test_export_manifest_carries_provenance(tmp_path: Path, prepared: dict) -> None:
    summary = export_run(prepared["db_path"], prepared["run_id"], tmp_path / "out")
    stored = json.loads(Path(summary["manifest_path"]).read_text(encoding="utf-8"))
    manifest = stored["manifest"]
    assert manifest["dataset"]["source_checksum"]
    assert stored["run_id"] == prepared["run_id"]
    assert manifest["costs"]["spread_price"] == pytest.approx(0.30)


def test_export_of_an_unknown_run_is_not_found(tmp_path: Path, prepared: dict) -> None:
    with pytest.raises(NotFoundError):
        export_run(prepared["db_path"], "run.deadbeef0000", tmp_path / "out")


def test_export_is_read_back_not_recomputed(tmp_path: Path) -> None:
    """Deleting the bars must not change the export: it comes from the run tables."""
    summary = run_demo(tmp_path)
    db_path = Path(str(summary["db_path"]))

    connection = sqlite3.connect(db_path)
    connection.execute("DELETE FROM market_bars")
    connection.commit()
    connection.close()
    exported = export_run(db_path, str(summary["run_id"]), tmp_path / "again")
    assert exported["trade_count"] == summary["trades"]
