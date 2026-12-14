"""Provider adapters: interchangeability, resumability, and honest unavailability."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from atos.data.providers import (
    CsvFileAdapter,
    DownloadCursor,
    DownloadRequest,
    ProviderError,
    ProviderRegistry,
    ProviderUnavailable,
    StooqAdapter,
    content_hash,
    dedupe,
    default_registry,
    next_window,
    parse_csv_bars,
    substitute,
)
from atos.domain.research_instruments import futures_proxies, research_instruments
from atos.errors import ValidationError

START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
END = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)


def _csv_bytes(count: int = 60, *, start: datetime = START, naive: bool = False) -> bytes:
    lines = ["timestamp,open,high,low,close,volume"]
    for index in range(count):
        ts = start + timedelta(minutes=index)
        stamp = ts.replace(tzinfo=None).isoformat() if naive else ts.isoformat()
        lines.append(f"{stamp},100.0,101.0,99.0,100.5,10")
    return "\n".join(lines).encode()


@pytest.fixture()
def csv_file(tmp_path: Path) -> Path:
    path = tmp_path / "bars.csv"
    path.write_bytes(_csv_bytes())
    return path


class TestCsvAdapter:
    def test_reads_bars_inside_the_window(self, csv_file: Path) -> None:
        adapter = CsvFileAdapter(csv_file, instrument_id="XAUUSD", timeframe="1m")
        bars = adapter.fetch(DownloadRequest("csv", "XAUUSD", "1m", START, END))
        assert len(bars) == 60
        assert bars[0].timestamp == START
        assert all(bar.instrument_id == "XAUUSD" for bar in bars)

    def test_window_is_half_open(self, csv_file: Path) -> None:
        adapter = CsvFileAdapter(csv_file, instrument_id="XAUUSD", timeframe="1m")
        bars = adapter.fetch(
            DownloadRequest("csv", "XAUUSD", "1m", START, START + timedelta(minutes=10))
        )
        assert len(bars) == 10
        assert bars[-1].timestamp == START + timedelta(minutes=9)

    def test_missing_file_is_unavailable_not_empty(self, tmp_path: Path) -> None:
        adapter = CsvFileAdapter(tmp_path / "nope.csv", instrument_id="XAUUSD")
        with pytest.raises(ProviderUnavailable, match="not found"):
            adapter.fetch(DownloadRequest("csv", "XAUUSD", "1m", START, END))

    def test_naive_timestamps_can_be_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "naive.csv"
        path.write_bytes(_csv_bytes(3, naive=True))
        adapter = CsvFileAdapter(path, instrument_id="XAUUSD", assume_utc=False)
        with pytest.raises(ProviderError, match="naive timestamp"):
            adapter.fetch(DownloadRequest("csv", "XAUUSD", "1m", START, END))

    def test_naive_timestamps_assumed_utc_by_explicit_flag(self, tmp_path: Path) -> None:
        path = tmp_path / "naive.csv"
        path.write_bytes(_csv_bytes(3, naive=True))
        adapter = CsvFileAdapter(path, instrument_id="XAUUSD", assume_utc=True)
        bars = adapter.fetch(DownloadRequest("csv", "XAUUSD", "1m", START, END))
        assert len(bars) == 3
        assert bars[0].timestamp.tzinfo is not None

    def test_checksum_matches_the_file_bytes(self, csv_file: Path) -> None:
        adapter = CsvFileAdapter(csv_file, instrument_id="XAUUSD")
        assert adapter.checksum() == hashlib.sha256(csv_file.read_bytes()).hexdigest()


class TestParseBars:
    def test_missing_columns_are_a_provider_error(self) -> None:
        with pytest.raises(ProviderError, match="missing required columns"):
            parse_csv_bars(
                b"timestamp,open\n2026-01-05T08:00:00Z,1\n",
                instrument_id="XAUUSD",
                provider_symbol="XAUUSD",
                start=START,
                end=END,
            )

    def test_unparseable_timestamp_names_the_row(self) -> None:
        with pytest.raises(ProviderError, match="row 2"):
            parse_csv_bars(
                b"timestamp,open,high,low,close\nnot-a-date,1,2,0.5,1.5\n",
                instrument_id="XAUUSD",
                provider_symbol="XAUUSD",
                start=START,
                end=END,
            )

    def test_invalid_ohlc_is_rejected(self) -> None:
        with pytest.raises(ProviderError, match="not a valid bar"):
            parse_csv_bars(
                b"timestamp,open,high,low,close\n2026-01-05T08:00:00Z,100,99,98,100\n",
                instrument_id="XAUUSD",
                provider_symbol="XAUUSD",
                start=START,
                end=END,
            )

    def test_z_suffix_and_offsets_normalise_to_utc(self) -> None:
        payload = (
            b"timestamp,open,high,low,close\n"
            b"2026-01-05T10:00:00+02:00,1,2,0.5,1.5\n"
            b"2026-01-05T08:01:00Z,1,2,0.5,1.5\n"
        )
        bars = parse_csv_bars(
            payload,
            instrument_id="XAUUSD",
            provider_symbol="XAUUSD",
            start=START,
            end=END,
        )
        assert [bar.timestamp.isoformat() for bar in bars] == [
            "2026-01-05T08:00:00+00:00",
            "2026-01-05T08:01:00+00:00",
        ]


class TestStooqAdapter:
    def test_symbols_are_futures_proxies(self) -> None:
        adapter = StooqAdapter()
        assert "US30_FUT" in adapter.capability.instrument_ids
        assert "US30" not in adapter.capability.instrument_ids
        assert "FUTURES PROXIES" in adapter.capability.notes

    def test_url_carries_symbol_and_dates(self) -> None:
        url = StooqAdapter().url("ym.f", datetime(2026, 1, 1, tzinfo=UTC), END)
        assert "s=ym.f" in url
        assert "d1=20260101" in url
        assert "d2=20260105" in url

    def test_without_transport_it_is_unavailable_not_empty(self) -> None:
        with pytest.raises(ProviderUnavailable, match="no transport"):
            StooqAdapter().fetch(DownloadRequest("stooq", "US30_FUT", "1m", START, END))

    def test_injected_transport_parses_a_real_payload(self) -> None:
        payload = _csv_bytes(5)

        def fake_fetch(url: str, timeout: float) -> bytes:
            assert "ym.f" in url
            return payload

        adapter = StooqAdapter(fetch_bytes=fake_fetch)
        bars = adapter.fetch(DownloadRequest("stooq", "US30_FUT", "1m", START, END))
        assert len(bars) == 5
        assert bars[0].provider_symbol == "ym.f"

    def test_transport_failure_becomes_unavailable(self) -> None:
        def boom(url: str, timeout: float) -> bytes:
            raise OSError("network unreachable")

        adapter = StooqAdapter(fetch_bytes=boom)
        with pytest.raises(ProviderUnavailable, match="request failed"):
            adapter.fetch(DownloadRequest("stooq", "US30_FUT", "1m", START, END))

    def test_empty_body_is_a_provider_error(self) -> None:
        adapter = StooqAdapter(fetch_bytes=lambda url, timeout: b"")
        with pytest.raises(ProviderError, match="empty body"):
            adapter.fetch(DownloadRequest("stooq", "US30_FUT", "1m", START, END))

    def test_unmapped_instrument_is_refused(self) -> None:
        adapter = StooqAdapter(fetch_bytes=lambda url, timeout: b"x")
        with pytest.raises(ProviderError, match="no mapping"):
            adapter.fetch(DownloadRequest("stooq", "US30", "1m", START, END))


class TestRegistry:
    def test_registry_lists_capabilities(self, csv_file: Path) -> None:
        registry = ProviderRegistry(
            [CsvFileAdapter(csv_file, instrument_id="XAUUSD"), StooqAdapter()]
        )
        assert registry.names() == ["csv", "stooq"]
        payload = registry.capabilities()
        assert {item["provider_name"] for item in payload} == {"csv", "stooq"}

    def test_offline_adapters_are_preferred(self, csv_file: Path) -> None:
        registry = ProviderRegistry(
            [StooqAdapter(), CsvFileAdapter(csv_file, instrument_id="XAUUSD")]
        )
        ordered = registry.for_instrument("XAUUSD", "1m")
        assert [item.capability.provider_name for item in ordered] == ["csv", "stooq"]

    def test_offline_only_filters_network_adapters(self, csv_file: Path) -> None:
        registry = ProviderRegistry(
            [StooqAdapter(), CsvFileAdapter(csv_file, instrument_id="XAUUSD")]
        )
        offline = registry.for_instrument("XAUUSD", "1m", offline_only=True)
        assert [item.capability.provider_name for item in offline] == ["csv"]

    def test_proxy_only_coverage_is_discovered(self) -> None:
        registry = ProviderRegistry([StooqAdapter()])
        assert registry.for_instrument("US30", "1m") == []
        assert len(registry.for_instrument("US30_FUT", "1m")) == 1

    def test_unknown_provider_names_the_alternatives(self) -> None:
        with pytest.raises(ValidationError, match="unknown provider"):
            ProviderRegistry([StooqAdapter()]).get("bloomberg")

    def test_duplicate_registration_is_refused(self) -> None:
        registry = ProviderRegistry([StooqAdapter()])
        with pytest.raises(ValidationError, match="already registered"):
            registry.register(StooqAdapter())

    def test_default_registry_is_usable_offline(self, tmp_path: Path) -> None:
        path = tmp_path / "bars.csv"
        path.write_bytes(_csv_bytes(10))
        registry = default_registry(path, instrument_id="XAUUSD")
        assert "csv" in registry.names()
        adapter = registry.get("csv")
        bars = adapter.fetch(DownloadRequest("csv", "XAUUSD", "1m", START, END))
        assert len(bars) == 10


class TestInstrumentSeparation:
    def test_cash_and_futures_are_distinct_registries(self) -> None:
        assert set(research_instruments()) == {"XAUUSD", "US30", "US100", "GBPUSD", "EURUSD"}
        assert set(futures_proxies()) == {"US30_FUT", "US100_FUT"}

    def test_futures_multiplier_differs_from_cash(self) -> None:
        # The economics are the reason the two must never be merged: 5x and 20x
        # multipliers would silently rescale every P&L figure.
        assert futures_proxies()["US30_FUT"].multiplier == 5.0
        assert futures_proxies()["US100_FUT"].multiplier == 20.0
        assert research_instruments()["US30"].multiplier == 1.0

    def test_substitution_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="refusing to substitute"):
            substitute("US30", "US30_FUT")

    def test_identical_substitution_is_a_no_op(self) -> None:
        substitute("US30", "US30")


class TestResumability:
    def test_cursor_starts_at_the_requested_start(self) -> None:
        cursor = DownloadCursor("csv", "XAUUSD", "1m")
        assert cursor.resume_from(START) == START

    def test_cursor_advances_past_completed_bars(self, csv_file: Path) -> None:
        adapter = CsvFileAdapter(csv_file, instrument_id="XAUUSD")
        bars = adapter.fetch(DownloadRequest("csv", "XAUUSD", "1m", START, END))
        cursor = DownloadCursor("csv", "XAUUSD", "1m")
        cursor.advance(bars[:20])
        assert cursor.last_bar == START + timedelta(minutes=19)
        assert cursor.pages == 1

    def test_resume_never_moves_backwards(self) -> None:
        cursor = DownloadCursor("csv", "XAUUSD", "1m", last_bar=END)
        assert cursor.resume_from(START) == END

    def test_advance_only_moves_forward(self) -> None:
        cursor = DownloadCursor("csv", "XAUUSD", "1m", last_bar=END)
        cursor.advance(
            [
                _bar(START),
            ]
        )
        assert cursor.last_bar == END

    def test_next_window_continues_from_the_cursor(self) -> None:
        cursor = DownloadCursor("csv", "XAUUSD", "1m", last_bar=START + timedelta(minutes=30))
        request = next_window(cursor, END, timedelta(hours=1))
        assert request.start == START + timedelta(minutes=30)
        assert request.end == END

    def test_cursor_serialises(self) -> None:
        payload = DownloadCursor("csv", "XAUUSD", "1m", last_bar=START).to_dict()
        assert payload["last_bar"] == START.isoformat()


class TestDeduplicationAndHash:
    def test_dedupe_keeps_one_bar_per_timestamp(self) -> None:
        bars = [_bar(START), _bar(START + timedelta(minutes=1)), _bar(START)]
        assert len(dedupe(bars)) == 2

    def test_dedupe_is_order_independent(self) -> None:
        first = _bar(START)
        second = _bar(START + timedelta(minutes=1))
        assert [b.timestamp for b in dedupe([second, first])] == [
            first.timestamp,
            second.timestamp,
        ]

    def test_hash_is_stable_and_content_sensitive(self) -> None:
        bars = [_bar(START), _bar(START + timedelta(minutes=1))]
        assert content_hash(bars) == content_hash(list(bars))
        changed = [_bar(START, close=100.75), bars[1]]
        assert content_hash(changed) != content_hash(bars)

    def test_hash_detects_reordering_of_market_data(self) -> None:
        # Order matters: the same bars in a different order are a different
        # dataset, and pretending otherwise would let a bad merge pass as equal.
        bars = [_bar(START), _bar(START + timedelta(minutes=1))]
        assert content_hash(bars) != content_hash(list(reversed(bars)))


def _bar(ts: datetime, *, close: float = 100.5):
    from atos.connectivity.models import MarketBar

    return MarketBar(
        timestamp=ts,
        instrument_id="XAUUSD",
        provider_symbol="XAUUSD",
        open=100.0,
        high=101.0,
        low=99.0,
        close=close,
        volume=10.0,
    )
