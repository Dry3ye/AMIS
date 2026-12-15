"""Explicit market-data identity, chart CSV import and intrabar coverage validation."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atos.connectivity.repository import MarketDataRepository
from atos.db.connection import managed_connection
from atos.db.spec_repository import SpecRepository
from atos.domain.bar_validation import parse_timeframe
from atos.errors import ConflictError, NotFoundError, ValidationError
from atos.research.session_sim import SessionBar


def stamp(value: str, timezone: str = "UTC") -> datetime:
    try:
        if value.replace(".", "", 1).isdigit():
            number = float(value)
            return datetime.fromtimestamp(number / (1000 if number > 1e11 else 1), UTC)
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo(timezone))
        return parsed.astimezone(UTC)
    except (ValueError, OverflowError, ZoneInfoNotFoundError, OSError) as exc:
        raise ValidationError(f"Invalid timestamp or timezone: {value[:50]}") from exc


def read_csv(text: str, timezone: str = "UTC") -> list[tuple[SessionBar, float]]:
    if len(text) > 50_000_000:
        raise ValidationError("CSV exceeds 50 MB")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise ValidationError("CSV is empty")
    names = {name.strip().lower(): name for name in reader.fieldnames}
    time_name = names.get("timestamp") or names.get("time") or names.get("date/time")
    if not time_name or any(k not in names for k in ("open", "high", "low", "close")):
        raise ValidationError("CSV needs timestamp/time,open,high,low,close; volume is optional")
    result: list[tuple[SessionBar, float]] = []
    for index, row in enumerate(reader, 2):
        try:
            prices = [float(row[names[k]]) for k in ("open", "high", "low", "close")]
            volume = (
                float(row[names["volume"]])
                if names.get("volume") and row.get(names["volume"])
                else 0
            )
            if not all(math.isfinite(v) for v in [*prices, volume]) or volume < 0:
                raise ValueError("Non-finite or negative volume")
            bar = SessionBar(stamp(row[time_name], timezone), *prices)
        except (ValueError, TypeError, KeyError, ValidationError) as exc:
            raise ValidationError(f"CSV row {index}: invalid OHLCV or time: {exc}") from exc
        if result and bar.timestamp <= result[-1][0].timestamp:
            raise ValidationError(f"CSV row {index}: timestamps must be strictly increasing")
        result.append((bar, volume))
        if len(result) > 250000:
            raise ValidationError("CSV exceeds 250,000 bars")
    if not result:
        raise ValidationError("CSV contains no bars")
    return result


def digest(bars: list[SessionBar]) -> str:
    return hashlib.sha256(
        "\n".join(
            f"{b.timestamp.isoformat()},{b.open},{b.high},{b.low},{b.close}" for b in bars
        ).encode()
    ).hexdigest()


def audit(bars: list[SessionBar], timeframe: str) -> dict[str, Any]:
    seconds = parse_timeframe(timeframe)
    if seconds < 60 or seconds >= 86400 or seconds % 60:
        raise ValidationError("Use intraday whole-minute/hour bars")
    gaps: list[dict[str, Any]] = []
    for left, right in zip(bars, bars[1:], strict=False):
        difference = (right.timestamp - left.timestamp).total_seconds()
        if difference < seconds or difference % seconds:
            raise ValidationError("Bars overlap or do not align with the declared timeframe")
        if difference > seconds and len(gaps) < 100:
            gaps.append(
                {
                    "after": left.timestamp.isoformat(),
                    "before": right.timestamp.isoformat(),
                    "missing_intervals": int(difference // seconds) - 1,
                }
            )
    return {
        "bars": len(bars),
        "dates": len({b.timestamp.date() for b in bars}),
        "first": bars[0].timestamp.isoformat(),
        "last": bars[-1].timestamp.isoformat(),
        "gaps_first_100": gaps,
        "note": "Gaps include weekends and closures; inspect provider coverage.",
        "sha256": digest(bars),
        "timeframe_seconds": seconds,
    }


def import_chart(db: Path, body: Any) -> dict[str, Any]:
    parsed = read_csv(body.csv, body.timezone)
    bars = [b for b, _ in parsed]
    details = audit(bars, body.timeframe)
    if bars[-1].timestamp + timedelta(seconds=details["timeframe_seconds"]) > datetime.now(UTC):
        raise ValidationError("Import completed historical bars only")
    if body.quote_currency != body.account_currency:
        raise ValidationError("Account and quote currency must match; no FX conversion is inferred")
    spec = {
        "spec_version": 1,
        "instrument_id": body.instrument_id,
        "timeframe": body.timeframe,
        "tick_size": body.tick_size,
        "multiplier": body.point_value,
        "quantity_step": body.quantity_step,
        "minimum_quantity": body.minimum_quantity,
        "quote_currency": body.quote_currency,
        "account_currency": body.account_currency,
        "price_basis": "last",
        "source": "tradingview_csv",
        "economics_source": "operator-confirmed; verify against the exact broker contract",
    }
    checksum = hashlib.sha256((json.dumps(spec, sort_keys=True) + body.csv).encode()).hexdigest()
    key = "pine.data." + checksum[:20]
    with managed_connection(db) as conn:
        if conn.execute("SELECT 1 FROM datasets WHERE dataset_id=?", (key,)).fetchone():
            return {"dataset_id": key, "audit": details, "spec": spec, "existing": True}
        try:
            conn.execute(
                (
                    "INSERT INTO datasets(dataset_id,symbol,timeframe,source,rows,first_t"
                    "s,last_ts,checksum,canonical_instrument_id,provider_symbol,provenanc"
                    "e) VALUES(?,?,?,?,?,?,?,?,?,?,?)"
                ),
                (
                    key,
                    body.instrument_id,
                    body.timeframe,
                    "tradingview_csv",
                    len(bars),
                    details["first"],
                    details["last"],
                    checksum,
                    body.instrument_id,
                    body.instrument_id,
                    json.dumps({"timezone": body.timezone}),
                ),
            )
            conn.executemany(
                (
                    "INSERT INTO market_bars(dataset_id,sequence,occurred_at,provider_sym"
                    "bol,open,high,low,close,volume) VALUES(?,?,?,?,?,?,?,?,?)"
                ),
                [
                    (
                        key,
                        i,
                        b.timestamp.isoformat(),
                        body.instrument_id,
                        b.open,
                        b.high,
                        b.low,
                        b.close,
                        volume,
                    )
                    for i, (b, volume) in enumerate(parsed)
                ],
            )
            conn.execute(
                (
                    "INSERT INTO dataset_specs(dataset_id,spec_version,spec,validation,im"
                    "ported_at) VALUES(?,1,?,?,datetime('now'))"
                ),
                (key, json.dumps(spec), json.dumps(details)),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("Dataset import conflicted; refresh the dataset list") from exc
    return {"dataset_id": key, "audit": details, "spec": spec, "existing": False}


def load(
    db: Path, dataset_id: str, start: str | None = None, end: str | None = None, limit: int = 250000
) -> tuple[list[SessionBar], dict[str, Any]]:
    store = MarketDataRepository(db)
    dataset = store.get_dataset(dataset_id)
    if not dataset:
        raise NotFoundError("Unknown historical dataset")
    if (dataset.get("rows") or 0) > 1_000_000:
        raise ValidationError(
            "Dataset exceeds one million stored rows; import a smaller date range"
        )
    rows = store.load_bars([dataset_id])
    lower, upper = stamp(start) if start else None, stamp(end) if end else None
    if lower and upper and lower >= upper:
        raise ValidationError("Start must precede end")
    selected = [
        r
        for r in rows
        if (lower is None or r.timestamp >= lower) and (upper is None or r.timestamp < upper)
    ]
    if not selected or len(selected) > limit:
        raise ValidationError(f"Select 1–{limit:,} actual historical bars")
    if len({r.instrument_id for r in selected}) != 1:
        raise ValidationError("One instrument per dataset is required")
    bars = [SessionBar(r.timestamp, r.open, r.high, r.low, r.close) for r in selected]
    spec = SpecRepository(db).get_spec(dataset_id)
    return bars, {
        **dataset,
        "spec": spec["spec"] if spec else {},
        "audit": audit(bars, dataset["timeframe"]),
    }


def intrabars(
    db: Path, parent: list[SessionBar], parent_meta: dict[str, Any], child_id: str, tick: float
) -> dict[str, list[SessionBar]]:
    seconds = parent_meta["audit"]["timeframe_seconds"]
    children, meta = load(
        db,
        child_id,
        parent[0].timestamp.isoformat(),
        (parent[-1].timestamp + timedelta(seconds=seconds)).isoformat(),
        limit=1_000_000,
    )
    child_seconds = meta["audit"]["timeframe_seconds"]
    if (
        meta["symbol"] != parent_meta["symbol"]
        or child_seconds >= seconds
        or seconds % child_seconds
    ):
        raise ValidationError("Intrabars must be the same instrument at a dividing lower timeframe")
    by_time = {b.timestamp: b for b in children}
    mapped = {}
    for bar in parent:
        group = [
            by_time.get(bar.timestamp + timedelta(seconds=i))
            for i in range(0, seconds, child_seconds)
        ]
        if any(b is None for b in group):
            raise ValidationError(
                f"Missing intrabars at {bar.timestamp.isoformat()}; no silent fallback"
            )
        complete = [b for b in group if b is not None]
        values = [
            complete[0].open,
            max(b.high for b in complete),
            min(b.low for b in complete),
            complete[-1].close,
        ]
        if any(
            abs(a - b) > tick * 0.51
            for a, b in zip(values, (bar.open, bar.high, bar.low, bar.close), strict=True)
        ):
            raise ValidationError("Intrabar aggregation does not match parent OHLC")
        mapped[bar.timestamp.isoformat()] = complete
    return mapped
