"""Shared historical-import orchestration used by the CLI and the API.

The CLI and the HTTP layer both call this service so "import" means exactly one
thing: validate bytes → resolve an instrument spec → write metadata, bars and
the versioned spec in a single transaction. A failure leaves zero partial rows.

Limits are enforced before parsing so a hostile upload cannot exhaust memory.
Client-supplied file paths are ignored: only the basename is recorded.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

from atos.connectivity.models import InstrumentMapping
from atos.db.connection import managed_connection
from atos.db.migrate import migrate
from atos.db.spec_repository import SpecRepository
from atos.domain.bar_validation import (
    BarValidationError,
    ParsedBar,
    ValidationReport,
    parse_timeframe,
    validate_bars,
)
from atos.domain.research_instruments import research_mapping
from atos.errors import ConflictError, NotFoundError, ValidationError
from atos.services.dataset_spec import DatasetSpec, build_spec

MAX_IMPORT_BYTES = 32 * 1024 * 1024  # 32 MiB of CSV text
MAX_IMPORT_ROWS = 300_000  # ~3 years of M5 bars across both sessions
PREVIEW_ROW_LIMIT = 200

REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close")
OPTIONAL_COLUMNS = ("symbol", "volume")


@dataclass
class PreviewResult:
    """Bounded, read-only view of a candidate import."""

    filename: str
    checksum: str
    size_bytes: int
    timeframe: str
    instrument_id: str
    rows: int
    first_ts: str | None
    last_ts: str | None
    validation: dict[str, Any]
    preview: list[dict[str, Any]] = field(default_factory=list)
    spec: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "checksum": self.checksum,
            "size_bytes": self.size_bytes,
            "timeframe": self.timeframe,
            "instrument_id": self.instrument_id,
            "rows": self.rows,
            "first_ts": self.first_ts,
            "last_ts": self.last_ts,
            "validation": self.validation,
            "preview": self.preview,
            "spec": self.spec,
        }


@dataclass
class ImportResult:
    """Outcome of a committed import."""

    dataset_id: str
    instrument_id: str
    provider_symbol: str
    timeframe: str
    rows: int
    checksum: str
    first_ts: str | None
    last_ts: str | None
    validation: dict[str, Any]
    spec: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "instrument_id": self.instrument_id,
            "provider_symbol": self.provider_symbol,
            "timeframe": self.timeframe,
            "rows": self.rows,
            "checksum": self.checksum,
            "first_ts": self.first_ts,
            "last_ts": self.last_ts,
            "validation": self.validation,
            "spec": self.spec,
        }


class ImportService:
    """Validate, preview and atomically persist historical CSV bars."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    # ---- parsing ----------------------------------------------------------
    def parse(
        self,
        data: bytes,
        *,
        filename: str,
        instrument_id: str,
        timeframe: str,
        acknowledge_naive_utc: bool,
        sessions: list[dict[str, object]] | None = None,
        now: datetime | None = None,
        origin: str = "imported",
    ) -> tuple[list[ParsedBar], ValidationReport, DatasetSpec]:
        """Parse and validate CSV bytes; raises on blocking, whole-file problems."""
        if not filename.strip():
            raise ValidationError("a source filename is required")
        if len(data) > MAX_IMPORT_BYTES:
            raise ValidationError(f"file exceeds the {MAX_IMPORT_BYTES} byte import limit")
        try:
            parse_timeframe(timeframe)
        except BarValidationError as exc:
            raise ValidationError(str(exc)) from exc
        mapping = research_mapping(instrument_id)

        header, records = _read_csv(_decode(data))
        if any(len(record) > len(header) for record in records):
            raise ValidationError("CSV rows contain more fields than the header declares")
        if len(records) > MAX_IMPORT_ROWS:
            raise ValidationError(f"file exceeds the {MAX_IMPORT_ROWS} row import limit")

        columns = [name.strip().lower() for name in header]
        missing = [name for name in REQUIRED_COLUMNS if name not in columns]
        if missing:
            raise ValidationError(f"missing required CSV columns: {', '.join(missing)}")

        bars = _parse_rows(records, columns, mapping, acknowledge_naive_utc)
        report = validate_bars(
            bars, timeframe=timeframe, sessions=sessions, now=now or datetime.now(UTC)
        )
        spec = build_spec(
            dataset_id="",
            instrument_id=instrument_id,
            provider_symbol=mapping.provider_symbol,
            source="csv",
            source_checksum=hashlib.sha256(data).hexdigest(),
            source_name=Path(filename).name,
            timeframe=timeframe,
            origin=origin,
        )
        return bars, report, spec

    # ---- preview ----------------------------------------------------------
    def preview(
        self,
        data: bytes,
        *,
        filename: str,
        instrument_id: str,
        timeframe: str,
        acknowledge_naive_utc: bool,
        sessions: list[dict[str, object]] | None = None,
        now: datetime | None = None,
        origin: str = "imported",
    ) -> PreviewResult:
        """Return a bounded preview without writing anything to the database."""
        bars, report, spec = self.parse(
            data,
            filename=filename,
            instrument_id=instrument_id,
            timeframe=timeframe,
            acknowledge_naive_utc=acknowledge_naive_utc,
            sessions=sessions,
            now=now,
            origin=origin,
        )
        ordered = sorted(bars, key=lambda bar: bar.timestamp)
        return PreviewResult(
            filename=spec.source_name,
            checksum=spec.source_checksum,
            size_bytes=len(data),
            timeframe=timeframe,
            instrument_id=instrument_id,
            rows=report.rows,
            first_ts=report.first_ts,
            last_ts=report.last_ts,
            validation=report.to_dict(),
            preview=[
                {
                    "timestamp": bar.timestamp.isoformat(),
                    "open": bar.open,
                    "high": bar.high,
                    "low": bar.low,
                    "close": bar.close,
                    "volume": bar.volume,
                }
                for bar in ordered[:PREVIEW_ROW_LIMIT]
            ],
            spec=spec.to_dict(),
        )

    # ---- import -----------------------------------------------------------
    def import_csv(
        self,
        data: bytes,
        *,
        dataset_id: str,
        filename: str,
        instrument_id: str,
        timeframe: str,
        acknowledge_naive_utc: bool,
        sessions: list[dict[str, object]] | None = None,
        now: datetime | None = None,
        origin: str = "imported",
        history_symbol: str | None = None,
    ) -> ImportResult:
        """Atomically persist one dataset. Duplicate ids produce a 409."""
        dataset_id = dataset_id.strip()
        if not dataset_id:
            raise ValidationError("dataset_id must not be blank")
        bars, report, spec = self.parse(
            data,
            filename=filename,
            instrument_id=instrument_id,
            timeframe=timeframe,
            acknowledge_naive_utc=acknowledge_naive_utc,
            sessions=sessions,
            now=now,
            origin=origin,
        )
        if report.errors:
            raise ValidationError(_first_error_message(report))

        migrate(self.db_path)
        spec = build_spec(
            dataset_id=dataset_id,
            instrument_id=instrument_id,
            provider_symbol=history_symbol or spec.provider_symbol,
            source="dukascopy_mid_estimate" if history_symbol else spec.source,
            timestamp_convention="offset_required" if history_symbol else spec.timestamp_convention,
            source_checksum=spec.source_checksum,
            source_name=spec.source_name,
            timeframe=timeframe,
            origin=origin,
        )
        mapping = research_mapping(
            instrument_id, provider=spec.source, provider_symbol=spec.provider_symbol
        )
        ordered = sorted(bars, key=lambda bar: bar.timestamp)
        with managed_connection(self.db_path) as conn:
            _insert_dataset(conn, dataset_id, timeframe, mapping, ordered, spec, report)
        row = {
            "first_ts": ordered[0].timestamp.isoformat(),
            "last_ts": ordered[-1].timestamp.isoformat(),
        }
        return ImportResult(
            dataset_id=dataset_id,
            instrument_id=mapping.instrument.canonical_id,
            provider_symbol=mapping.provider_symbol,
            timeframe=timeframe,
            rows=len(ordered),
            checksum=spec.source_checksum,
            first_ts=row["first_ts"],
            last_ts=row["last_ts"],
            validation=report.to_dict(),
            spec=spec.to_dict(),
        )

    def datasets(self) -> list[dict[str, Any]]:
        """Every imported dataset with its spec, newest first (empty if none)."""
        migrate(self.db_path)
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            rows = conn.execute(
                "SELECT dataset_id, symbol, timeframe, source, rows, first_ts, last_ts, "
                "checksum FROM datasets ORDER BY dataset_id ASC"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_spec(self, dataset_id: str) -> dict[str, Any] | None:
        """The persisted spec for ``dataset_id`` (``None`` when absent).

        Reads through the shared repository so the shape matches the run-manifest
        path: ``{"dataset_id", "spec_version", "spec", "validation", ...}``.
        """
        return SpecRepository(self.db_path).get_spec(dataset_id)

    def delete_dataset(self, dataset_id: str) -> None:
        """Remove a dataset and every row that belongs to it (single transaction)."""
        with managed_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM datasets WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Dataset not found: {dataset_id}")
            conn.execute("DELETE FROM dataset_specs WHERE dataset_id = ?", (dataset_id,))
            conn.execute("DELETE FROM market_bars WHERE dataset_id = ?", (dataset_id,))
            conn.execute("DELETE FROM datasets WHERE dataset_id = ?", (dataset_id,))


def _insert_dataset(
    conn: sqlite3.Connection,
    dataset_id: str,
    timeframe: str,
    mapping: InstrumentMapping,
    ordered: list[ParsedBar],
    spec: DatasetSpec,
    report: ValidationReport,
) -> None:
    """Insert metadata, bars and spec on one caller-owned connection.

    ``managed_connection`` wraps this in a single transaction, so any failure —
    including a duplicate dataset id — rolls back to zero rows.
    """
    try:
        conn.execute(
            "INSERT INTO datasets (dataset_id, symbol, timeframe, source, rows, first_ts, "
            "last_ts, checksum, canonical_instrument_id, provider_symbol, provenance) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                dataset_id,
                mapping.instrument.canonical_id,
                timeframe,
                spec.source,
                len(ordered),
                ordered[0].timestamp.isoformat(),
                ordered[-1].timestamp.isoformat(),
                spec.source_checksum,
                mapping.instrument.canonical_id,
                mapping.provider_symbol,
                json.dumps(
                    {
                        "provider": mapping.provider,
                        "source_name": spec.source_name,
                        "spec_version": spec.spec_version,
                    },
                    sort_keys=True,
                ),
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
                    mapping.provider_symbol,
                    bar.open,
                    bar.high,
                    bar.low,
                    bar.close,
                    bar.volume,
                    json.dumps({"source_name": spec.source_name}, sort_keys=True),
                )
                for index, bar in enumerate(ordered)
            ],
        )
        conn.execute(
            "INSERT INTO dataset_specs (dataset_id, spec_version, spec, validation, imported_at) "
            "VALUES (?, ?, ?, ?, datetime('now'))",
            (
                dataset_id,
                spec.spec_version,
                json.dumps(spec.to_dict(), sort_keys=True),
                json.dumps(report.to_dict(), sort_keys=True),
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise ConflictError(
            f"Dataset '{dataset_id}' already exists; import under a new dataset id"
        ) from exc


def _parse_rows(
    records: list[list[str]],
    columns: list[str],
    mapping: InstrumentMapping,
    acknowledge_naive_utc: bool,
) -> list[ParsedBar]:
    bars: list[ParsedBar] = []
    for line_number, record in enumerate(records, start=2):
        if not any(cell.strip() for cell in record):
            continue
        row = {
            columns[index]: value.strip()
            for index, value in enumerate(record)
            if index < len(columns)
        }
        symbol = row.get("symbol") or ""
        if symbol and symbol != mapping.provider_symbol:
            raise ValidationError(
                f"line {line_number}: symbol '{symbol}' does not match the configured "
                f"provider symbol '{mapping.provider_symbol}'"
            )
        try:
            timestamp = _parse_timestamp(row["timestamp"], acknowledge_naive_utc)
        except ValidationError as exc:
            raise ValidationError(f"line {line_number}: {exc.message}") from exc
        try:
            values = {key: float(row[key]) for key in ("open", "high", "low", "close")}
        except (KeyError, ValueError) as exc:
            raise ValidationError(f"line {line_number}: invalid OHLC price") from exc
        volume_text = row.get("volume", "")
        try:
            volume = float(volume_text) if volume_text else 0.0
        except ValueError as exc:
            raise ValidationError(f"line {line_number}: invalid volume") from exc
        bars.append(
            ParsedBar(
                timestamp=timestamp,
                volume=volume,
                symbol=symbol or None,
                provider=mapping.provider,
                **values,
            )
        )
    return bars


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError("file must be UTF-8 encoded text") from exc


def _read_csv(text: str) -> tuple[list[str], list[list[str]]]:
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except StopIteration as exc:
        raise ValidationError("file is empty") from exc
    return header, list(reader)


def _parse_timestamp(value: str, acknowledge_naive_utc: bool) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError("timestamp must be ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        if not acknowledge_naive_utc:
            raise ValidationError(
                "naive timestamp; confirm that the export is UTC or supply an offset"
            )
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _first_error_message(report: ValidationReport) -> str:
    first = report.errors[0]
    code = first.get("code", "invalid_dataset")
    samples = first.get("samples") or []
    sample = f"; first at {samples[0]}" if samples and isinstance(samples[0], str) else ""
    return f"dataset rejected: {code} (count {first.get('count', '?')}){sample}"


def read_upload(stream: BinaryIO) -> bytes:
    """Read at most the import limit plus one byte (oversize is rejected later)."""
    return stream.read(MAX_IMPORT_BYTES + 1)


__all__ = [
    "ImportResult",
    "ImportService",
    "MAX_IMPORT_BYTES",
    "MAX_IMPORT_ROWS",
    "OPTIONAL_COLUMNS",
    "PREVIEW_ROW_LIMIT",
    "PreviewResult",
    "REQUIRED_COLUMNS",
    "read_upload",
]
