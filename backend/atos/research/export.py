"""Run export: turn a persisted experiment into files an analyst can keep.

Everything is read back from SQLite, so an export is a faithful record of what the
run stored — never a re-computation from memory. The three artefacts are:

``trades.csv``
    One row per trade with every cost separated, so a spreadsheet total equals
    the report. ISO-8601 UTC timestamps, ``|``-joined flags, blank ``net_r`` when
    a trade had no planned risk.
``report.json``
    The aggregated metrics exactly as persisted.
``manifest.json``
    Provenance: dataset checksum, config, cost model, versions. This is what makes
    a result reproducible months later.

Exports are deliberately boring and stable: deterministic column order, sorted
JSON keys, no wall-clock timestamps inside the *metrics* (the export time is
recorded separately so re-exporting the same run yields identical numbers).
"""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atos.db.spec_repository import ResearchRunRepository
from atos.errors import NotFoundError

TRADE_COLUMNS = (
    "trade_index",
    "instrument_id",
    "model",
    "side",
    "session_name",
    "session_date",
    "signal_time",
    "entry_time",
    "exit_time",
    "entry_price",
    "exit_price",
    "stop_price",
    "target_price",
    "quantity",
    "multiplier",
    "gross_pnl_usd",
    "spread_cost_usd",
    "slippage_cost_usd",
    "fees_usd",
    "net_pnl_usd",
    "planned_risk_usd",
    "realised_risk_usd",
    "net_r",
    "exit_reason",
    "flags",
)

ARTEFACTS = ("trades.csv", "report.json", "manifest.json")


def write_trades_csv(path: Path, trades: list[dict[str, Any]]) -> None:
    """Write the trade ledger with a fixed column order and explicit units."""
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(TRADE_COLUMNS)
        for trade in trades:
            row: list[Any] = []
            for column in TRADE_COLUMNS:
                key = column[: -len("_usd")] if column.endswith("_usd") else column
                value = trade.get(key)
                if column == "flags":
                    value = "|".join(str(item) for item in (value or []))
                if column == "net_r" and value is None:
                    value = ""
                if column.endswith("_usd") and value is None:
                    value = ""
                row.append(value)
            writer.writerow(row)


def write_json(path: Path, payload: Any) -> None:
    """Stable JSON: sorted keys, trailing newline, UTF-8."""
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def export_run(db_path: Path, run_id: str, output_dir: Path) -> dict[str, Any]:
    """Export a persisted run to ``output_dir`` and return an artefact index."""
    repository = ResearchRunRepository(db_path)
    repository.require_run(run_id)  # raises NotFoundError when the run is unknown
    report = repository.get_report(run_id)
    manifest = repository.get_manifest(run_id)
    trades = repository.list_trades(run_id)
    if report is None or manifest is None:
        raise NotFoundError(f"run '{run_id}' has no persisted report or manifest")

    output_dir.mkdir(parents=True, exist_ok=True)
    trades_path = output_dir / "trades.csv"
    report_path = output_dir / "report.json"
    manifest_path = output_dir / "manifest.json"

    write_trades_csv(trades_path, trades)
    write_json(report_path, report)
    write_json(manifest_path, manifest)

    return {
        "run_id": run_id,
        "output_dir": str(output_dir),
        "trades_path": str(trades_path),
        "report_path": str(report_path),
        "manifest_path": str(manifest_path),
        "trade_count": len(trades),
        "exported_at": datetime.now(UTC).isoformat(),
    }


__all__ = [
    "ARTEFACTS",
    "TRADE_COLUMNS",
    "export_run",
    "write_json",
    "write_trades_csv",
]
