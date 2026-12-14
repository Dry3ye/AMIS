"""Daily UTC M1 bid and ask downloads. Never infer prices across missing minutes."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import shutil
import statistics
import subprocess
import tempfile
import zlib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from atos.data.aggregation import aggregate
from atos.db.connection import managed_connection
from atos.errors import ConflictError, ValidationError
from pydantic import BaseModel, ConfigDict

SYMBOLS = {
    "GBPUSD": "gbpusd",
    "EURUSD": "eurusd",
    "XAUUSD": "xauusd",
    "US30": "usa30idxusd",
    "US100": "usatechidxusd",
}
VERSION = "1.52.0"
CLI = Path(__file__).resolve().parents[3] / "frontend/node_modules/dukascopy-node"
Price = tuple[float, float, float, float]


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instrument: Literal["XAUUSD", "US30", "US100", "GBPUSD", "EURUSD"]
    start: date
    end: date

    def chunks(self) -> list[tuple[date, date]]:
        days = (self.end - self.start).days
        if not 1 <= days <= 366 or self.end > datetime.now(UTC).date() or self.start.year < 2014:
            raise ValidationError(
                "Select 1–366 complete UTC days from 2014 onwards. End is exclusive."
            )
        # Evenly distribute the tail to avoid a final weekend-only request.
        count = (days + 13) // 14
        cuts = [self.start + timedelta(days=i * days // count) for i in range(count + 1)]
        return list(zip(cuts, cuts[1:], strict=False))


def fetch(symbol: str, start: date, end: date, side: str) -> bytes:
    node = shutil.which("node")
    if (
        not node
        or not (CLI / "package.json").is_file()
        or json.loads((CLI / "package.json").read_text()).get("version") != VERSION
    ):
        raise ValidationError("Install Node and run npm ci in frontend, then restart the API.")
    with tempfile.TemporaryDirectory(prefix="amis-history-") as folder:
        try:
            subprocess.run(
                [
                    node,
                    str(CLI / "dist/cli/index.js"),
                    "-i",
                    symbol,
                    "-from",
                    start.isoformat(),
                    "-to",
                    end.isoformat(),
                    "-t",
                    "m1",
                    "-p",
                    side,
                    "-v",
                    "-vu",
                    "units",
                    "-f",
                    "csv",
                    "-df",
                    "iso",
                    "-dir",
                    folder,
                    "--waf-mode",
                    "off",
                    "-r",
                    "1",
                ],
                cwd=folder,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=150,
                check=True,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValidationError(
                f"Provider unavailable for {symbol} {side} from {start}. Retry to resume."
            ) from exc
        path = Path(folder) / f"{symbol}-m1-{side}-{start}-{end}.csv"
        if not path.is_file() or not 0 < path.stat().st_size < 5_000_000:
            raise ValidationError(
                f"No usable {side} file for {start} to {end}. Check market dates."
            )
        return path.read_bytes()


def parse(raw: bytes, start: date, end: date) -> dict[datetime, Price]:
    result: dict[datetime, Price] = {}
    last = None
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        if reader.fieldnames != ["timestamp", "open", "high", "low", "close", "volume"]:
            raise ValueError
        for row in reader:
            stamp = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
            if (
                stamp.utcoffset() != timedelta(0)
                or stamp.second
                or stamp.microsecond
                or not start <= stamp.date() < end
                or (last is not None and stamp <= last)
            ):
                raise ValueError
            last = stamp
            o, h, low, c, v = (float(row[k]) for k in ("open", "high", "low", "close", "volume"))
            if (
                None in row
                or not all(math.isfinite(x) for x in (o, h, low, c, v))
                or v < 0
                or not 0 < low <= min(o, c) <= max(o, c) <= h
            ):
                raise ValueError
            if v > 0:
                result[stamp] = (o, h, low, c)
    except (TypeError, ValueError, csv.Error) as exc:
        raise ValidationError(f"Invalid UTC M1 candle or ordering from {start}") from exc
    if not result:
        raise ValidationError(f"No positive-volume minutes for {start} to {end}.")
    return result


def step(db: Path, window: Window, *, allow_fetch: bool) -> dict[str, Any]:
    chunks = window.chunks()
    symbol = SYMBOLS[window.instrument]
    parts = [
        (f"{VERSION}/{symbol}/{a}/{b}/{side}", a, b, side)
        for a, b in chunks
        for side in ("bid", "ask")
    ]
    with managed_connection(db) as conn:
        known = {
            p[0]
            for p in parts
            if conn.execute("SELECT 1 FROM history_parts WHERE part_id=?", (p[0],)).fetchone()
        }
    for key, start, end, side in parts:
        if key in known:
            continue
        if not allow_fetch:
            raise ConflictError("Incomplete history. Resume the download.")
        raw = fetch(symbol, start, end, side)
        parse(raw, start, end)
        with managed_connection(db) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO history_parts(part_id,checksum,payload) VALUES(?,?,?)",
                (key, hashlib.sha256(raw).hexdigest(), zlib.compress(raw)),
            )
        return {
            "ready": False,
            "completed": len(known) + 1,
            "total": len(parts),
            "through": end.isoformat(),
            "side": side,
        }

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["timestamp", "open", "high", "low", "close"])
    spreads: list[float] = []
    observed: set[date] = set()
    unmatched = crossed = partial = rows = 0
    hashes = {}
    for start, end in chunks:
        quotes = []
        for side in ("bid", "ask"):
            key = f"{VERSION}/{symbol}/{start}/{end}/{side}"
            with managed_connection(db) as conn:
                digest, payload = conn.execute(
                    "SELECT checksum,payload FROM history_parts WHERE part_id=?", (key,)
                ).fetchone()
            try:
                raw = zlib.decompress(payload)
            except zlib.error as exc:
                raise ConflictError("Corrupt history cache") from exc
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ConflictError("History checksum mismatch")
            hashes[key] = digest
            quotes.append(parse(raw, start, end))
        bid, ask = quotes
        unmatched += len(bid.keys() ^ ask.keys())
        minutes = []
        for ts, prices in bid.items():
            if ts not in ask:
                continue
            pairs = list(zip(prices, ask[ts], strict=True))
            if any(a < b for b, a in pairs):
                crossed += 1
                continue
            spreads.append(ask[ts][3] - prices[3])
            minutes.append((ts, *(round((b + a) / 2, 9) for b, a in pairs), 0.0))
        bars, report = aggregate(minutes, source_timeframe="1m", target_timeframe="5m")
        partial += report.rejected_buckets
        for bar in bars:
            writer.writerow([bar.timestamp.isoformat(), bar.open, bar.high, bar.low, bar.close])
            observed.add(bar.timestamp.date())
        rows += len(bars)
    if not 0 < rows <= 100000:
        raise ValidationError("Expected 1–100,000 complete M5 bars. Change the date range.")
    empty = []
    day = window.start
    while day < window.end:
        if day.weekday() < 5 and day not in observed:
            empty.append(day.isoformat())
        day += timedelta(days=1)
    data = out.getvalue().encode()
    revision = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode() + data).hexdigest()
    return {
        "ready": True,
        "data": data,
        "rows": rows,
        "matched_minutes": len(spreads),
        "median_spread": round(statistics.median(spreads), 6),
        "unmatched": unmatched,
        "crossed": crossed,
        "partial": partial,
        "empty_weekdays": empty,
        "revision": revision,
        "dataset_id": f"duk.{symbol}.{window.start}.{window.end}.{revision[:12]}",
        "parts": hashes,
    }
