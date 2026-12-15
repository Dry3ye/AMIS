"""Portable experiment bundles. Run: python -m atos.research.pine.reproduce study.zip."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import zipfile
from bisect import bisect_right
from pathlib import Path
from typing import Any

from atos.errors import ValidationError
from atos.research.pine import data
from atos.research.pine.language import compile_pine
from atos.research.pine.metrics import summarize
from atos.research.pine.runtime import Runtime
from atos.services.pine_workbench import VERSION, get


def bar_csv(bars: list[Any]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["timestamp", "open", "high", "low", "close"])
    writer.writerows((b.timestamp.isoformat(), b.open, b.high, b.low, b.close) for b in bars)
    return output.getvalue()


def bundle(db: Path, key: str) -> bytes:
    job = get(db, key)
    if job["status"] != "completed":
        raise ValidationError("Only completed studies have reproducible bundles")
    plan, report = job["plan"], job["report"]
    bars, meta = data.load(db, plan["dataset_id"], plan.get("start"), plan.get("end"), 250000)
    if data.digest(bars) != report["dataset_hash"]:
        raise ValidationError("Historical data changed since this experiment")
    members = {
        "original.pine": report["original_source"],
        "selected.pine": report["exported_source"],
        "bars.csv": bar_csv(bars),
        "report.json": json.dumps(report, indent=2),
        "plan.json": json.dumps(plan, indent=2),
        "README.txt": (
            "Replay with: python -m atos.research.pine.reproduce "
            "experiment.zip\nLocal research only. Contains strategy source and "
            "market data; share deliberately.\n"
        ),
    }
    if plan.get("lower_dataset_id"):
        mapped = data.intrabars(
            db, bars, meta, plan["lower_dataset_id"], report["costs"]["tick_size"]
        )
        children = [b for group in mapped.values() for b in group]
        if data.digest(children) != job["checkpoint"]["intrabar_hash"]:
            raise ValidationError("Intrabar data changed since this experiment")
        members["intrabar.csv"] = bar_csv(children)
    manifest = {
        "runtime_version": VERSION,
        "files": {
            name: hashlib.sha256(text.encode()).hexdigest() for name, text in members.items()
        },
    }
    members["manifest.json"] = json.dumps(manifest, indent=2)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in members.items():
            archive.writestr(name, text)
    return output.getvalue()


def replay(payload: bytes) -> dict[str, Any]:
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        if (
            len(archive.infolist()) > 12
            or sum(i.file_size for i in archive.infolist()) > 150_000_000
        ):
            raise ValidationError("Experiment archive exceeds safety limits")
        if len({i.filename for i in archive.infolist()}) != len(archive.infolist()):
            raise ValidationError("Duplicate archive members")
        allowed = {
            "original.pine",
            "selected.pine",
            "bars.csv",
            "intrabar.csv",
            "report.json",
            "plan.json",
            "README.txt",
            "manifest.json",
        }
        if set(archive.namelist()) - allowed:
            raise ValidationError("Unexpected experiment archive members")
        members = {name: archive.read(name).decode("utf-8") for name in archive.namelist()}
    manifest = json.loads(members["manifest.json"])
    if manifest["runtime_version"] != VERSION:
        raise ValidationError("Install the exact runtime version recorded in this experiment")
    for name, checksum in manifest["files"].items():
        if name not in members or hashlib.sha256(members[name].encode()).hexdigest() != checksum:
            raise ValidationError("Experiment file checksum mismatch")
    report = json.loads(members["report.json"])
    bars = [b for b, _ in data.read_csv(members["bars.csv"])]
    if data.digest(bars) != report["dataset_hash"]:
        raise ValidationError("Historical OHLC hash mismatch")
    final = [b for b in bars if b.timestamp.date().isoformat() >= report["split"]["final_start"]]
    execution: dict[str, list[Any]] = {}
    if "intrabar.csv" in members:
        children = [b for b, _ in data.read_csv(members["intrabar.csv"])]
        seconds = int(report["costs"]["timeframe"]) * 60
        # Input bundles are never extracted or executed; intrabars are data only.
        times = [parent.timestamp for parent in final]
        execution = {parent.timestamp.isoformat(): [] for parent in final}
        for child in children:
            index = bisect_right(times, child.timestamp) - 1
            if index >= 0 and (child.timestamp - times[index]).total_seconds() < seconds:
                execution[times[index].isoformat()].append(child)
        if any(not group for group in execution.values()):
            raise ValidationError("Missing replay intrabars")
    result = summarize(
        Runtime(
            compile_pine(members["selected.pine"]),
            **report["costs"],
            record_curve=True,
            max_seconds=600,
            instruction_limit=100_000_000,
            execution_bars=execution,
        ).run(final),
        detail=True,
    )
    expected = report["selected_final"]
    differences = {
        k: {"expected": expected[k], "actual": result[k]}
        for k in ("trade_count", "net_pnl", "max_close_drawdown", "rejected_orders")
        if result[k] != expected[k]
    }
    return {
        "runtime_version": VERSION,
        "reproduced": not differences,
        "differences": differences,
        "result": result,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    result = replay(args.archive.read_bytes())
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["reproduced"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
