"""CSV import, bar validation and dataset-spec tests (milestone 1).

The contract under test: a valid file imports identically through preview and
import, an invalid file leaves **zero** partial rows, limits are enforced, and
the resolved dataset spec records the full source provenance.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from atos.domain.bar_validation import (
    BarValidationError,
    is_m5,
    parse_timeframe,
    validate_bars,
)
from atos.domain.research_instruments import (
    research_instrument,
    research_instruments,
    research_mapping,
)
from atos.errors import ConflictError, ValidationError
from atos.services.dataset_spec import build_spec
from atos.services.imports import (
    MAX_IMPORT_ROWS,
    ImportService,
    _decode,
    _parse_timestamp,
)

HEADER = "timestamp,open,high,low,close\n"


def _csv(rows: list[tuple[str, float, float, float, float]]) -> bytes:
    body = "".join(
        f"{stamp},{open_},{high},{low},{close}\n" for stamp, open_, high, low, close in rows
    )
    return (HEADER + body).encode()


def _bars_5m(count: int = 80, start: str = "2026-01-05T08:00:00+00:00") -> list[tuple]:
    anchor = datetime.fromisoformat(start)
    rows = []
    for index in range(count):
        stamp = (anchor + timedelta(minutes=5 * index)).isoformat()
        price = 2400.0 + (index % 5) * 0.1
        rows.append((stamp, price, price + 0.5, price - 0.5, price + 0.2))
    return rows


# ---------------------------------------------------------------------------
# Instrument registry
# ---------------------------------------------------------------------------


def test_research_instruments_cover_the_three_brief_markets() -> None:
    specs = research_instruments()
    assert {"XAUUSD", "US30", "US100"} <= set(specs)


@pytest.mark.parametrize(
    ("symbol", "tick", "multiplier"),
    [("XAUUSD", 0.01, 1.0), ("US30", 1.0, 1.0), ("US100", 0.25, 1.0)],
)
def test_instrument_economics_are_explicit(symbol: str, tick: float, multiplier: float) -> None:
    spec = research_instrument(symbol)
    assert spec.tick_size == pytest.approx(tick)
    assert spec.multiplier == pytest.approx(multiplier)
    assert spec.quote_currency == "USD"
    assert spec.quantity_step == pytest.approx(0.01)
    assert spec.venue == "OTC"


def test_unknown_instrument_is_rejected() -> None:
    with pytest.raises(ValidationError):
        research_instrument("BTCUSD")


def test_instrument_mapping_reports_the_provider_symbol() -> None:
    mapping = research_mapping("XAUUSD")
    assert mapping.provider_symbol == "XAUUSD"
    assert mapping.instrument.canonical_id == "XAUUSD"


# ---------------------------------------------------------------------------
# Timeframes
# ---------------------------------------------------------------------------


def test_timeframe_parsing_and_m5_check() -> None:
    assert parse_timeframe("5m") == 300
    assert parse_timeframe("1h") == 3600
    assert is_m5("5m")
    assert not is_m5("15m")
    with pytest.raises(BarValidationError):
        parse_timeframe("not-a-timeframe")


# ---------------------------------------------------------------------------
# Dataset spec


def test_dataset_spec_records_full_provenance() -> None:
    spec = build_spec(
        dataset_id="ds.test",
        instrument_id="XAUUSD",
        provider_symbol="XAUUSD",
        source="csv",
        source_checksum="abc123",
        source_name="bars.csv",
        timeframe="5m",
    )
    payload = spec.to_dict()
    for key in (
        "instrument_id",
        "provider_symbol",
        "venue",
        "product_type",
        "quote_currency",
        "multiplier",
        "tick_size",
        "quantity_step",
        "minimum_quantity",
        "price_basis",
        "timezone",
        "timestamp_convention",
        "source_checksum",
        "timeframe",
    ):
        assert key in payload, key
    assert payload["quote_currency"] == "USD"
    assert payload["timestamp_convention"] in ("naive_utc", "utc", "utc_bar_open")


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def test_naive_timestamp_is_rejected_without_acknowledgement() -> None:
    with pytest.raises(Exception, match="naive|offset|acknowledge"):
        _parse_timestamp("2026-01-05T08:00:00", acknowledge_naive_utc=False)


def test_naive_timestamp_is_accepted_with_acknowledgement() -> None:
    parsed = _parse_timestamp("2026-01-05T08:00:00", acknowledge_naive_utc=True)
    assert parsed == datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
    assert parsed.tzinfo is not None


def test_timestamp_offset_is_converted_to_utc() -> None:
    parsed = _parse_timestamp("2026-01-05T10:00:00+02:00", acknowledge_naive_utc=False)
    assert parsed == datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
    assert parsed.tzinfo == UTC


def test_decode_rejects_binary_content() -> None:
    with pytest.raises(ValidationError):
        _decode(b"\xff\xfe\x00\x00binary")


# ---------------------------------------------------------------------------
# Import service
# ---------------------------------------------------------------------------


def _service(tmp_path: Path) -> ImportService:
    return ImportService(tmp_path / "imports.db")


def test_valid_file_previews_and_imports_identically(tmp_path: Path) -> None:
    data = _csv(_bars_5m(80))
    service = _service(tmp_path)
    preview = service.preview(
        data,
        filename="xauusd.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
    )
    assert preview.preview
    assert preview.validation["status"] != "invalid"
    assert preview.rows == 80

    result = service.import_csv(
        data,
        dataset_id="ds.xauusd.20260105",
        filename="xauusd.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
    )
    assert result.rows == preview.rows
    # A restart (new service instance, same database) still sees the spec.
    reopened = _service(tmp_path)
    stored = reopened.get_spec(result.dataset_id)
    assert stored is not None
    assert stored["spec"]["source_checksum"] == result.checksum


def test_import_records_the_source_checksum(tmp_path: Path) -> None:
    data = _csv(_bars_5m(80))
    result = _service(tmp_path).import_csv(
        data,
        dataset_id="ds.checksum",
        filename="xauusd.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
    )
    assert result.spec["source_checksum"] == hashlib.sha256(data).hexdigest()
    assert result.spec["source_name"] == "xauusd.csv"


def test_invalid_import_leaves_zero_partial_rows(tmp_path: Path) -> None:
    # One inconsistent bar in an otherwise valid file.
    rows = _bars_5m(80)
    rows[40] = (rows[40][0], 2400.0, 2399.0, 2401.0, 2400.0)  # high < low
    data = _csv(rows)
    service = _service(tmp_path)
    with pytest.raises(ValidationError):
        service.import_csv(
            data,
            dataset_id="ds.bad",
            filename="bad.csv",
            instrument_id="XAUUSD",
            timeframe="5m",
            acknowledge_naive_utc=False,
        )
    # Nothing was persisted: no dataset row and no spec for the rejected id.
    assert service.datasets() == []


def test_duplicate_imports_are_rejected_without_extra_rows(tmp_path: Path) -> None:
    data = _csv(_bars_5m(80))
    service = _service(tmp_path)
    service.import_csv(
        data,
        dataset_id="ds.dup",
        filename="xauusd.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
    )
    # Duplicate ids are a state conflict (409), not a malformed request (422) —
    # the same taxonomy the legacy dataset repository uses.
    with pytest.raises(ConflictError):
        service.import_csv(
            data,
            dataset_id="ds.dup",
            filename="xauusd.csv",
            instrument_id="XAUUSD",
            timeframe="5m",
            acknowledge_naive_utc=False,
        )
    assert len(service.datasets()) == 1


def test_import_rejects_missing_required_columns(tmp_path: Path) -> None:
    data = b"timestamp,open,high,low\n2026-01-05T08:00:00+00:00,1,2,0.5\n"
    with pytest.raises(Exception, match="missing required CSV columns"):
        _service(tmp_path).preview(
            data,
            filename="bad.csv",
            instrument_id="XAUUSD",
            timeframe="5m",
            acknowledge_naive_utc=False,
        )


def test_import_rejects_a_row_limit(tmp_path: Path) -> None:
    header = b"timestamp,open,high,low,close\n"
    body = b"".join(
        f"2026-01-05T08:{index:02d}:00+00:00,1,2,0.5,1.5\n".encode()
        for index in range(min(MAX_IMPORT_ROWS + 10, 60))
    )
    # Exercise the guard directly with a lowered limit to stay fast.
    import atos.services.imports as imports_module

    original = imports_module.MAX_IMPORT_ROWS
    imports_module.MAX_IMPORT_ROWS = 10
    try:
        with pytest.raises(Exception, match="row import limit"):
            _service(tmp_path).preview(
                header + body,
                filename="big.csv",
                instrument_id="XAUUSD",
                timeframe="5m",
                acknowledge_naive_utc=False,
            )
    finally:
        imports_module.MAX_IMPORT_ROWS = original


def test_import_rejects_an_empty_filename(tmp_path: Path) -> None:
    with pytest.raises(Exception, match="filename"):
        _service(tmp_path).preview(
            _csv(_bars_5m(70)),
            filename="  ",
            instrument_id="XAUUSD",
            timeframe="5m",
            acknowledge_naive_utc=False,
        )


def test_import_rejects_an_unknown_instrument(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        _service(tmp_path).preview(
            _csv(_bars_5m(70)),
            filename="x.csv",
            instrument_id="NOPE",
            timeframe="5m",
            acknowledge_naive_utc=False,
        )


def test_import_accepts_any_supported_timeframe_but_the_run_gate_is_m5(tmp_path: Path) -> None:
    """Import is timeframe-agnostic; ``strat.session.m5`` rejects non-M5 at run
    selection. That split is deliberate: a 1h dataset is legitimate reference
    data even though the session workflow will refuse to run on it."""
    preview = _service(tmp_path).preview(
        _csv(_bars_5m(70)),
        filename="x.csv",
        instrument_id="XAUUSD",
        timeframe="1h",
        acknowledge_naive_utc=False,
    )
    assert preview.timeframe == "1h"
    assert is_m5(preview.timeframe) is False


def test_preview_is_bounded(tmp_path: Path) -> None:
    preview = _service(tmp_path).preview(
        _csv(_bars_5m(400)),
        filename="x.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
    )
    assert len(preview.preview) <= 200
    assert preview.rows == 400  # the total is still reported


def test_preview_writes_nothing(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.preview(
        _csv(_bars_5m(80)),
        filename="x.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
    )
    assert not (tmp_path / "imports.db").exists()


# ---------------------------------------------------------------------------
# Validation rules
# ---------------------------------------------------------------------------


def test_validation_flags_an_incomplete_last_bar() -> None:
    rows = _bars_5m(80)
    # The final bar's timestamp is not on the 5-minute grid.
    stamp = (datetime.fromisoformat(rows[-1][0]) + timedelta(minutes=2)).isoformat()
    rows[-1] = (stamp, *rows[-1][1:])
    from atos.domain.bar_validation import ParsedBar

    report = validate_bars(
        [
            ParsedBar(
                timestamp=datetime.fromisoformat(row[0]),
                open=row[1],
                high=row[2],
                low=row[3],
                close=row[4],
                volume=0.0,
            )
            for row in rows
        ],
        timeframe="5m",
        sessions=None,
        now=datetime(2026, 1, 6, tzinfo=UTC),
    )
    assert report.misaligned_intervals > 0 or not report.valid


def test_validation_detects_duplicate_timestamps() -> None:
    from atos.domain.bar_validation import ParsedBar

    rows = _bars_5m(5)
    bars = [
        ParsedBar(
            timestamp=datetime.fromisoformat(rows[0][0]),
            open=1.0,
            high=2.0,
            low=0.5,
            close=1.5,
            volume=0.0,
        )
        for _ in range(3)
    ]
    report = validate_bars(
        bars, timeframe="5m", sessions=None, now=datetime(2026, 1, 6, tzinfo=UTC)
    )
    assert not report.valid
    assert report.duplicates > 0


def test_validation_reports_an_empty_file_as_an_error() -> None:
    report = validate_bars([], timeframe="5m", sessions=None, now=datetime(2026, 1, 6, tzinfo=UTC))
    assert not report.valid
    assert any(error["code"] == "empty_dataset" for error in report.errors)


def test_validation_separates_scheduled_closures_from_missing_data() -> None:
    """A Friday-to-Monday gap is a weekend closure, not missing data."""
    from atos.domain.bar_validation import ParsedBar

    def session_bars(day: datetime, count: int) -> list[ParsedBar]:
        return [
            ParsedBar(
                timestamp=day + timedelta(minutes=5 * index),
                open=2400.0,
                high=2400.5,
                low=2399.5,
                close=2400.2,
                volume=0.0,
            )
            for index in range(count)
        ]

    # London 08:00-16:30 UTC in January = 102 five-minute bars per day.
    friday = datetime(2026, 1, 9, 8, 0, tzinfo=UTC)
    monday = datetime(2026, 1, 12, 8, 0, tzinfo=UTC)
    bars = session_bars(friday, 102) + session_bars(monday, 102)
    report = validate_bars(
        bars, timeframe="5m", sessions=None, now=datetime(2026, 1, 13, tzinfo=UTC)
    )
    assert report.valid
    # The 5-minute grid inside each day is complete, so no missing bars.
    assert report.missing_bars == 0


def test_import_result_reports_gaps_and_eligibility(tmp_path: Path) -> None:
    # 102 London bars, with an eight-bar hole carved out of the middle.
    rows = _bars_5m(102)
    del rows[40:48]
    result = _service(tmp_path).import_csv(
        _csv(rows),
        dataset_id="ds.gap",
        filename="gap.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
    )
    assert result.validation["missing_bars"] > 0
