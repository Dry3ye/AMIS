"""The one-command demo must stay runnable and must not overclaim."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from atos.research.demo import run_demo
from atos.research.export import write_trades_csv


def test_demo_produces_every_artefact(tmp_path: Path) -> None:
    summary = run_demo(tmp_path)
    for key in ("db_path", "csv_path", "trades_path", "report_path", "manifest_path"):
        assert Path(summary[key]).exists(), key
    assert summary["status"] == "completed"
    assert summary["trades"] > 0


def test_demo_reports_are_self_describing_as_fixture(tmp_path: Path) -> None:
    summary = run_demo(tmp_path)
    manifest = json.loads(Path(summary["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest["demo"]["fixture_source"] == "fixture"
    assert "not a profitability result" in manifest["demo"]["note"].lower()
    assert manifest["demo"]["dataset_checksum"] == summary["checksum"]
    # The artefact must name its own run; otherwise it is an orphan file.
    assert manifest["run_id"] == summary["run_id"]


def test_demo_is_deterministic_across_isolated_databases(tmp_path: Path) -> None:
    first = run_demo(tmp_path / "a")
    second = run_demo(tmp_path / "b")
    assert first["run_id"] == second["run_id"]
    assert first["net_pnl"] == second["net_pnl"]
    assert Path(first["trades_path"]).read_text(encoding="utf-8") == Path(
        second["trades_path"]
    ).read_text(encoding="utf-8")


def test_demo_export_matches_the_persisted_trade_count(tmp_path: Path) -> None:
    summary = run_demo(tmp_path / "c")
    with Path(summary["trades_path"]).open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == summary["trades"]
    # Export is read back from SQLite, so R multiples must be internally consistent.
    for row in rows:
        entry, stop = float(row["entry_price"]), float(row["stop_price"])
        target = float(row["target_price"])
        assert abs(target - entry) / abs(entry - stop) > 1.0


def test_trades_csv_escapes_flags_and_blank_net_r(tmp_path: Path) -> None:
    path = tmp_path / "trades.csv"
    write_trades_csv(
        path,
        [
            {
                "trade_index": 1,
                "instrument_id": "XAUUSD",
                "model": "opening_break",
                "side": "long",
                "flags": ["a", "b"],
                "net_r": None,
            }
        ],
    )
    row = next(csv.DictReader(path.open(encoding="utf-8")))
    assert row["flags"] == "a|b"
    assert row["net_r"] == ""
