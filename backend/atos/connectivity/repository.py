"""Durable market-data import and read repository."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atos.connectivity.models import InstrumentMapping, MarketBar
from atos.db.connection import managed_connection
from atos.errors import ConflictError, NotFoundError, ValidationError


class MarketDataRepository:
    """Persist bars and their provider/instrument provenance in SQLite."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def import_bars(
        self,
        *,
        dataset_id: str,
        timeframe: str,
        mapping: InstrumentMapping,
        source: str,
        bars: list[MarketBar],
        checksum: str,
        provenance: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not bars:
            raise ValueError("at least one historical bar is required")
        if not dataset_id.strip() or not timeframe.strip() or not source.strip():
            raise ValueError("dataset_id, timeframe, and source are required")
        if any(bar.instrument_id != mapping.instrument.canonical_id for bar in bars):
            raise ValueError("bar instrument identity does not match configured mapping")
        if any(bar.provider_symbol != mapping.provider_symbol for bar in bars):
            raise ValueError("bar provider symbol does not match configured mapping")
        ordered = sorted(bars, key=lambda bar: bar.timestamp)
        if len({bar.timestamp for bar in ordered}) != len(ordered):
            raise ValueError("duplicate timestamps are not allowed in one dataset")
        details = {
            "provider": mapping.provider,
            "provider_symbol": mapping.provider_symbol,
            "broker": mapping.broker,
            "broker_symbol": mapping.broker_symbol,
            **(provenance or {}),
        }
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            try:
                conn.execute(
                    "INSERT INTO datasets (dataset_id, symbol, timeframe, source, rows, first_ts, "
                    "last_ts, checksum, canonical_instrument_id, provider_symbol, provenance) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        dataset_id,
                        mapping.instrument.canonical_id,
                        timeframe,
                        source,
                        len(ordered),
                        ordered[0].timestamp.isoformat(),
                        ordered[-1].timestamp.isoformat(),
                        checksum,
                        mapping.instrument.canonical_id,
                        mapping.provider_symbol,
                        json.dumps(details, sort_keys=True),
                    ),
                )
                conn.executemany(
                    "INSERT INTO market_bars (dataset_id, sequence, occurred_at, provider_symbol, "
                    "open, high, low, close, volume, provenance) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            dataset_id,
                            index,
                            bar.timestamp.isoformat(),
                            bar.provider_symbol,
                            bar.open,
                            bar.high,
                            bar.low,
                            bar.close,
                            bar.volume,
                            json.dumps(bar.provenance, sort_keys=True),
                        )
                        for index, bar in enumerate(ordered)
                    ],
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError(f"Dataset '{dataset_id}' already exists") from exc
            row = conn.execute(
                "SELECT * FROM datasets WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
        return dict(row)

    def get_dataset(self, dataset_id: str) -> dict[str, Any] | None:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            row = conn.execute(
                "SELECT * FROM datasets WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["provenance"] = json.loads(result["provenance"])
        return result

    def load_bars(self, dataset_ids: list[str]) -> list[MarketBar]:
        if not dataset_ids or len(set(dataset_ids)) != len(dataset_ids):
            raise ValidationError("one or more distinct dataset_ids are required")
        placeholders = ",".join("?" for _ in dataset_ids)
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            rows = conn.execute(
                "SELECT b.occurred_at, d.canonical_instrument_id, b.provider_symbol, b.open, "
                "b.high, b.low, b.close, b.volume, b.provenance, b.dataset_id "
                "FROM market_bars b JOIN datasets d USING (dataset_id) "
                f"WHERE b.dataset_id IN ({placeholders}) "
                "ORDER BY b.occurred_at, d.canonical_instrument_id, b.sequence",
                tuple(dataset_ids),
            ).fetchall()
            present = {row["dataset_id"] for row in rows}
            datasets = conn.execute(
                f"SELECT dataset_id FROM datasets WHERE dataset_id IN ({placeholders})",
                tuple(dataset_ids),
            ).fetchall()
            known = {row["dataset_id"] for row in datasets}
        missing = set(dataset_ids) - known
        if missing:
            raise NotFoundError(f"Unknown datasets: {', '.join(sorted(missing))}")
        if len(present) != len(dataset_ids):
            empty = set(dataset_ids) - present
            raise ValidationError(f"Datasets contain no imported bars: {', '.join(sorted(empty))}")
        bars = [
            MarketBar(
                timestamp=_parse_db_timestamp(row["occurred_at"]),
                instrument_id=row["canonical_instrument_id"],
                provider_symbol=row["provider_symbol"],
                open=row["open"],
                high=row["high"],
                low=row["low"],
                close=row["close"],
                volume=row["volume"],
                provenance={**json.loads(row["provenance"]), "dataset_id": row["dataset_id"]},
            )
            for row in rows
        ]
        identities = [(bar.instrument_id, bar.timestamp) for bar in bars]
        if len(identities) != len(set(identities)):
            raise ValidationError("selected datasets overlap for the same canonical instrument")
        return bars


def checksum_file(path: Path | str) -> str:
    """Return the SHA-256 digest of the exact imported bytes."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_db_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


__all__ = ["MarketDataRepository", "checksum_file"]
