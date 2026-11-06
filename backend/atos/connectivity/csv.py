"""Strict historical CSV provider for offline data import and backtests."""

from __future__ import annotations

import csv
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from atos.connectivity.models import InstrumentMapping, MarketBar


class CsvDataError(ValueError):
    """Malformed or inconsistent historical CSV input."""


class CsvHistoricalDataProvider:
    """Read completed bars from a documented CSV schema.

    Required columns: ``timestamp,open,high,low,close``. Optional columns:
    ``symbol,volume``. Naive timestamps are interpreted as UTC; timezone-aware
    timestamps are converted to UTC. A file may contain exactly one provider
    symbol (the mapping's symbol if no ``symbol`` column is present).
    """

    provider_name = "csv"

    def __init__(self, path: Path | str, *, source_name: str | None = None) -> None:
        self.path = Path(path)
        self.source_name = source_name or self.path.name

    def fetch_bars(
        self,
        mapping: InstrumentMapping,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> Iterable[MarketBar]:
        if start is not None and (start.tzinfo is None or start.utcoffset() is None):
            raise ValueError("start must be timezone-aware")
        if end is not None and (end.tzinfo is None or end.utcoffset() is None):
            raise ValueError("end must be timezone-aware")
        if start and end and start > end:
            raise ValueError("start must not be later than end")

        try:
            with self.path.open("r", encoding="utf-8-sig", newline="") as stream:
                yield from self._read(stream, mapping, start, end)
        except OSError as exc:
            raise CsvDataError(f"could not read CSV file: {self.path.name}") from exc

    def _read(
        self,
        stream: TextIO,
        mapping: InstrumentMapping,
        start: datetime | None,
        end: datetime | None,
    ) -> Iterable[MarketBar]:
        reader = csv.DictReader(stream)
        fields = {name.strip().lower() for name in (reader.fieldnames or [])}
        required = {"timestamp", "open", "high", "low", "close"}
        missing = required - fields
        if missing:
            raise CsvDataError(f"missing required CSV columns: {', '.join(sorted(missing))}")

        previous: datetime | None = None
        found = 0
        for line_number, raw in enumerate(reader, start=2):
            row = {(key or "").strip().lower(): (value or "").strip() for key, value in raw.items()}
            try:
                timestamp = _parse_timestamp(row["timestamp"])
                provider_symbol = row.get("symbol") or mapping.provider_symbol
                if provider_symbol != mapping.provider_symbol:
                    raise CsvDataError(
                        f"line {line_number}: symbol '{provider_symbol}' does not match configured "
                        f"provider symbol '{mapping.provider_symbol}'"
                    )
                values = {name: float(row[name]) for name in ("open", "high", "low", "close")}
                volume = float(row.get("volume") or 0.0)
                bar = MarketBar(
                    timestamp=timestamp,
                    instrument_id=mapping.instrument.canonical_id,
                    provider_symbol=provider_symbol,
                    volume=volume,
                    provenance={
                        "ingestion_connector": self.provider_name,
                        "source_name": self.source_name,
                    },
                    **values,
                )
            except (KeyError, TypeError, ValueError) as exc:
                if isinstance(exc, CsvDataError):
                    raise
                raise CsvDataError(f"invalid OHLCV data on line {line_number}") from exc
            if previous is not None and timestamp <= previous:
                raise CsvDataError(f"timestamps must be strictly increasing (line {line_number})")
            previous = timestamp
            if start and timestamp < start.astimezone(UTC):
                continue
            if end and timestamp > end.astimezone(UTC):
                continue
            found += 1
            yield bar
        if found == 0:
            raise CsvDataError("CSV contains no bars in the requested time range")


def _parse_timestamp(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CsvDataError("timestamp must be ISO-8601") from exc
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


__all__ = ["CsvDataError", "CsvHistoricalDataProvider"]
