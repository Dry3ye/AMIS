"""One-command offline demo: import -> validate -> strategy -> fills -> report -> export.

Runs against an **isolated temporary database**, so the operator's own database is
never touched. Nothing here is a performance claim: the data is the labelled
deterministic fixture, and every artefact records ``source: fixture``.

Usage::

    make demo-session
    python -m atos.research.demo --output-dir /tmp/amis-demo

The script prints every artefact path so the run can be inspected afterwards.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atos.research.execution_costs import ResearchCosts
from atos.research.export import export_run, write_json
from atos.research.session_fixtures import FIXTURE_SOURCE, FixtureBar, mixed_fixture
from atos.research.session_sim import ExecutionPolicy, SizingPolicy
from atos.services.imports import ImportService
from atos.services.session_backtest import SessionRunRequest, SessionRunService
from atos.strat.session import SessionConfig

CSV_HEADER = "timestamp,open,high,low,close\n"


def _fixture_csv(bars: list[FixtureBar]) -> bytes:
    """Serialise the fixture exactly as an operator export would arrive."""
    lines = [CSV_HEADER]
    for bar in bars:
        lines.append(f"{bar.timestamp.isoformat()},{bar.open},{bar.high},{bar.low},{bar.close}\n")
    return "".join(lines).encode()


def run_demo(output_dir: Path | None = None) -> dict[str, Any]:
    """Execute the whole offline path and return the artefact index."""
    bars = mixed_fixture()
    payload = _fixture_csv(bars)
    checksum = hashlib.sha256(payload).hexdigest()

    directory = output_dir or Path(tempfile.mkdtemp(prefix="amis-demo-"))
    directory.mkdir(parents=True, exist_ok=True)
    db_path = directory / "demo.db"
    csv_path = directory / "fixture_xauusd_5m.csv"
    csv_path.write_bytes(payload)

    print("AMIS offline session demo")
    print(f"  data: fixture (source={FIXTURE_SOURCE}) — not a live feed, not a performance claim")
    print(f"  bars: {len(bars)}  checksum: {checksum[:16]}…")
    print(f"  workdir: {directory}")

    # 1. Import through the same service the API uses.
    service = ImportService(db_path)
    preview = service.preview(
        payload,
        filename=csv_path.name,
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
    )
    print(f"  preview: rows={preview.rows} status={preview.validation['status']}")
    imported = service.import_csv(
        payload,
        dataset_id="ds.fixture.xauusd.5m",
        filename=csv_path.name,
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
        # Marked synthetic at import so it can never be promoted to 'verified'
        # by a self-comparison. Verified provenance is reserved for real feeds.
        origin="synthetic",
    )
    print(
        f"  import: dataset={imported.dataset_id} rows={imported.rows} "
        f"missing_bars={imported.validation['missing_bars']} "
        f"scheduled_closures={imported.validation['scheduled_closures']}"
    )

    # 2. Run the session experiment on the imported dataset (not the in-memory fixture).
    request = SessionRunRequest(
        instrument_id="XAUUSD",
        dataset_id=imported.dataset_id,
        config=SessionConfig(instrument_id="XAUUSD"),
        costs=ResearchCosts(spread_price=0.30, slippage_price=0.05, fee_per_fill_usd=0.05),
        sizing=SizingPolicy(mode="fixed_units", units=1.0),
        execution=ExecutionPolicy(mode="next_open"),
        model="auto",
    )
    result = SessionRunService(db_path).run(request)
    report = result.report
    print(
        f"  run: {result.run_id} status={result.status} trades={result.trades} bars={result.bars}"
    )

    # 3. Persisted artefacts + export. Everything is read back from SQLite, so the
    #    files prove what was *stored*, not what was held in memory.
    exported = export_run(db_path, result.run_id, directory)
    trades_path = Path(str(exported["trades_path"]))
    manifest = dict(result.manifest)
    # The standalone export writes the stored envelope (run_id, config_hash,
    # manifest). The demo adds its own labelling, so keep the identity at the top
    # level too: an artefact that cannot name its run is not evidence.
    manifest["run_id"] = result.run_id
    manifest["demo"] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset_checksum": checksum,
        "fixture_source": FIXTURE_SOURCE,
        "note": (
            "Deterministic offline fixture. Proves determinism, model coverage, "
            "accounting and reporting only; it is not a profitability result."
        ),
    }
    write_json(directory / "manifest.json", manifest)

    print()
    print(f"  net_pnl_usd={report['net_pnl']}  gross_pnl_usd={report['gross_pnl']}")
    print(
        f"  sessions: eligible={report['sessions']['eligible']} "
        f"traded={report['sessions']['traded']} "
        f"skipped={report['sessions']['skipped']} "
        f"invalid={report['sessions']['invalid']} coverage={report['coverage']}"
    )
    for name, stats in report["sessions"]["by_name"].items():
        print(
            f"    {name}: eligible={stats['eligible']} traded={stats['traded']} "
            f"coverage={stats['coverage']}"
        )
    print()
    print("  artefacts:")
    for name in ("demo.db", "fixture_xauusd_5m.csv", "trades.csv", "report.json", "manifest.json"):
        path = directory / name
        print(f"    {path}  ({path.stat().st_size} bytes)")
    print()
    print("  Everything above came from the labelled fixture. Replace the CSV with a")
    print("  verified broker export and run the same commands for real data.")

    return {
        "directory": str(directory),
        "db_path": str(db_path),
        "csv_path": str(csv_path),
        "trades_path": str(trades_path),
        "report_path": str(directory / "report.json"),
        "manifest_path": str(directory / "manifest.json"),
        "run_id": result.run_id,
        "status": result.status,
        "checksum": checksum,
        "trades": result.trades,
        "net_pnl": report["net_pnl"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="atos.research.demo")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Where to write artefacts (default: a fresh temporary directory)",
    )
    args = parser.parse_args(argv)
    summary = run_demo(args.output_dir)
    return 0 if summary["status"] == "completed" else 2


if __name__ == "__main__":
    sys.exit(main())
