"""Provider adapter registry (brief §1 "After first use" item 1).

The brief asks for "a free or user-authorized historical provider through
existing connectivity contracts", with resumable pulls, deduplication and
immutable revisions, keeping futures proxies separate from cash instruments.

Design constraints honoured here:

* **Port, not framework.** Adapters implement the existing
  :class:`connectivity.ports.HistoricalMarketDataProvider` protocol. Nothing
  here imports a vendor SDK into the domain or kernel.
* **Explicit unavailability.** A provider that needs the network raises
  :class:`ProviderUnavailable` naming what is missing. It never returns an
  empty list, because "no bars" and "no connection" look identical downstream
  and that is how a fixture quietly becomes a data gap.
* **Identity is ours.** An adapter reports the exact symbol string it answered
  for; mapping that to a canonical instrument id happens in this layer.
* **Cash is not futures.** ``US30`` (cash CFD) and ``US30_FUT`` (YM futures) are
  separate canonical ids. The brief is explicit that merging them manufactures
  a fake edge, so the registry refuses cross-asset substitutions.
"""

from __future__ import annotations

import csv
import hashlib
import io
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol, runtime_checkable

from atos.connectivity.models import InstrumentMapping, MarketBar
from atos.errors import ValidationError


class ProviderUnavailable(RuntimeError):
    """A provider cannot serve this request right now (network, credentials...).

    Deliberately distinct from "no data". Callers must not retry this as if it
    were an empty result.
    """


class ProviderError(RuntimeError):
    """A provider answered, but the answer was unusable."""


@dataclass(frozen=True)
class ProviderCapability:
    """What one adapter can actually be asked for."""

    provider_name: str
    instrument_ids: tuple[str, ...]
    timeframes: tuple[str, ...]
    requires_network: bool
    requires_credentials: bool
    licence: str
    notes: str = ""

    def supports(self, instrument_id: str, timeframe: str) -> bool:
        return instrument_id in self.instrument_ids and timeframe in self.timeframes

    def to_dict(self) -> dict[str, object]:
        return {
            "provider_name": self.provider_name,
            "instrument_ids": list(self.instrument_ids),
            "timeframes": list(self.timeframes),
            "requires_network": self.requires_network,
            "requires_credentials": self.requires_credentials,
            "licence": self.licence,
            "notes": self.notes,
        }


@dataclass(frozen=True)
class DownloadRequest:
    """One bounded pull: provider + symbol + interval + half-open window."""

    provider_name: str
    instrument_id: str
    timeframe: str
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValidationError("download window must be timezone-aware")
        if self.start >= self.end:
            raise ValidationError("download start must precede end")

    def to_dict(self) -> dict[str, object]:
        return {
            "provider_name": self.provider_name,
            "instrument_id": self.instrument_id,
            "timeframe": self.timeframe,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
        }


@dataclass
class DownloadCursor:
    """Resume state for an incremental download.

    Persisted per ``(provider, instrument, timeframe)``. A resume continues from
    ``last_bar`` (exclusive) and keeps the provider's ETag so an unchanged
    remote object is not re-fetched.
    """

    provider_name: str
    instrument_id: str
    timeframe: str
    last_bar: datetime | None = None
    etag: str | None = None
    pages: int = 0
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def resume_from(self, requested_start: datetime) -> datetime:
        """The later of the requested start and the cursor's next bar."""
        if self.last_bar is None:
            return requested_start
        return max(requested_start, self.last_bar)

    def advance(self, bars: Sequence[MarketBar]) -> None:
        if not bars:
            return
        latest = max(bar.timestamp for bar in bars)
        self.last_bar = latest if self.last_bar is None else max(self.last_bar, latest)
        self.pages += 1
        self.updated_at = datetime.now(UTC)

    def to_dict(self) -> dict[str, object]:
        return {
            "provider_name": self.provider_name,
            "instrument_id": self.instrument_id,
            "timeframe": self.timeframe,
            "last_bar": None if self.last_bar is None else self.last_bar.isoformat(),
            "etag": self.etag,
            "pages": self.pages,
            "updated_at": self.updated_at.isoformat(),
        }


@runtime_checkable
class ProviderAdapter(Protocol):
    """An interchangeable historical feed."""

    capability: ProviderCapability

    def fetch(self, request: DownloadRequest) -> list[MarketBar]: ...


# ---------------------------------------------------------------------------
# CSV adapter: the offline path. Always available, never pretends to be a feed.
# ---------------------------------------------------------------------------
class CsvFileAdapter:
    """Read a broker CSV export from disk.

    The contract is the same one ``ImportService`` accepts:
    ``timestamp,open,high,low,close[,volume]``. Timestamps must carry an offset
    or be explicitly declared UTC by the caller; a naive timestamp is refused
    here because a file adapter has no user to ask.
    """

    def __init__(
        self,
        path: Path | str,
        *,
        instrument_id: str,
        provider_symbol: str | None = None,
        timeframe: str = "1m",
        assume_utc: bool = True,
    ) -> None:
        self.path = Path(path)
        self.instrument_id = instrument_id
        self.provider_symbol = provider_symbol or instrument_id
        self._timeframe = timeframe
        self.assume_utc = assume_utc
        self.capability = ProviderCapability(
            provider_name="csv",
            instrument_ids=(instrument_id,),
            timeframes=(timeframe,),
            requires_network=False,
            requires_credentials=False,
            licence="operator-supplied file; the operator is responsible for its terms",
            notes="offline path; the only adapter guaranteed to work in CI",
        )

    def mapping(self) -> InstrumentMapping:
        from atos.domain.research_instruments import research_mapping

        return research_mapping(
            self.instrument_id, provider="csv", provider_symbol=self.provider_symbol
        )

    def fetch(self, request: DownloadRequest) -> list[MarketBar]:
        if not self.path.exists():
            raise ProviderUnavailable(f"CSV file not found: {self.path}")
        data = self.path.read_bytes()
        return parse_csv_bars(
            data,
            instrument_id=request.instrument_id,
            provider_symbol=self.provider_symbol,
            start=request.start,
            end=request.end,
            assume_utc=self.assume_utc,
            provider="csv",
        )

    def checksum(self) -> str:
        return hashlib.sha256(self.path.read_bytes()).hexdigest()


def parse_csv_bars(
    data: bytes,
    *,
    instrument_id: str,
    provider_symbol: str,
    start: datetime,
    end: datetime,
    assume_utc: bool = True,
    provider: str = "csv",
) -> list[MarketBar]:
    """Parse OHLCV CSV bytes into canonical bars inside a half-open window."""
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ProviderError("CSV has no header row")
    fields = {name.strip().lower(): name for name in reader.fieldnames}
    missing = [name for name in ("timestamp", "open", "high", "low", "close") if name not in fields]
    if missing:
        raise ProviderError(f"CSV is missing required columns: {', '.join(missing)}")
    bars: list[MarketBar] = []
    for line, row in enumerate(reader, start=2):
        raw = (row.get(fields["timestamp"]) or "").strip()
        if not raw:
            continue
        timestamp = _parse_timestamp(raw, assume_utc, line)
        if not (start <= timestamp < end):
            continue
        try:
            bars.append(
                MarketBar(
                    timestamp=timestamp,
                    instrument_id=instrument_id,
                    provider_symbol=provider_symbol,
                    open=float(row[fields["open"]]),
                    high=float(row[fields["high"]]),
                    low=float(row[fields["low"]]),
                    close=float(row[fields["close"]]),
                    volume=float(row[fields["volume"]]) if "volume" in fields else 0.0,
                    provenance={"provider": provider, "source_row": line},
                )
            )
        except (TypeError, ValueError) as exc:
            raise ProviderError(f"CSV row {line} is not a valid bar: {exc}") from exc
    return sorted(bars, key=lambda bar: bar.timestamp)


def _parse_timestamp(raw: str, assume_utc: bool, line: int) -> datetime:
    text = raw.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ProviderError(f"CSV row {line} has an unparseable timestamp: {raw!r}") from exc
    if parsed.tzinfo is None:
        if not assume_utc:
            raise ProviderError(
                f"CSV row {line} has a naive timestamp and assume_utc is off; "
                "ambiguous local times are refused rather than guessed"
            )
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


# ---------------------------------------------------------------------------
# Stooq adapter: a free CSV endpoint for index *futures proxies*.
# ---------------------------------------------------------------------------
class StooqAdapter:
    """Daily/intraday CSV from stooq.com.

    Stooq serves index futures such as ``ym.f`` (Dow) and ``nq.f`` (Nasdaq).
    Those are **proxies with their own roll schedule**, not the cash CFD an
    operator trades. They are registered under separate canonical ids
    (``US30_FUT``, ``US100_FUT``) on purpose; :func:`substitute` refuses to
    treat one as the other.

    The network call is injected (``fetch_bytes``) so the URL construction and
    parsing are testable offline, which is the only way they are tested here:
    the build environment has no route to stooq.com.
    """

    BASE_URL = "https://stooq.com/q/d/l/"

    def __init__(
        self,
        *,
        fetch_bytes: object | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._fetch_bytes = fetch_bytes
        self.timeout_seconds = timeout_seconds
        self.capability = ProviderCapability(
            provider_name="stooq",
            instrument_ids=("US30_FUT", "US100_FUT", "XAUUSD"),
            timeframes=("1m",),
            requires_network=True,
            requires_credentials=False,
            licence="stooq.com free tier; check their terms before redistribution",
            notes=(
                "index symbols are FUTURES PROXIES (ym.f / nq.f) with roll gaps, "
                "not cash CFDs; daily data only"
            ),
        )

    def url(self, symbol: str, start: datetime, end: datetime) -> str:
        params = f"?s={symbol.lower()}&d1={start:%Y%m%d}&d2={end:%Y%m%d}&i=d"
        return self.BASE_URL + params

    def fetch(self, request: DownloadRequest) -> list[MarketBar]:
        if self._fetch_bytes is None:
            raise ProviderUnavailable(
                "stooq adapter has no transport configured; the build environment "
                "has no route to stooq.com. Use the csv adapter or inject a fetcher."
            )
        symbol = _stooq_symbol(request.instrument_id)
        url = self.url(symbol, request.start, request.end)
        try:
            payload = self._fetch_bytes(url, self.timeout_seconds)  # type: ignore[operator]
        except ProviderUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 - vendor errors are opaque
            raise ProviderUnavailable(f"stooq request failed: {exc}") from exc
        if not payload:
            raise ProviderError("stooq returned an empty body")
        return parse_csv_bars(
            payload,
            instrument_id=request.instrument_id,
            provider_symbol=symbol,
            start=request.start,
            end=request.end,
            assume_utc=True,
            provider="stooq",
        )


_STOOQ_SYMBOLS = {"US30_FUT": "ym.f", "US100_FUT": "nq.f", "XAUUSD": "xauusd"}


def _stooq_symbol(instrument_id: str) -> str:
    try:
        return _STOOQ_SYMBOLS[instrument_id]
    except KeyError as exc:
        raise ProviderError(
            f"stooq has no mapping for '{instrument_id}'; known: "
            f"{', '.join(sorted(_STOOQ_SYMBOLS))}"
        ) from exc


def substitute(requested: str, available: str) -> None:
    """Refuse to silently serve one instrument in place of another."""
    if requested != available:
        raise ValidationError(
            f"refusing to substitute '{available}' for requested instrument '{requested}'; "
            "cash CFDs and futures proxies are different instruments"
        )


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
class ProviderRegistry:
    """Lookup of interchangeable adapters, with capability negotiation."""

    def __init__(self, adapters: Iterable[ProviderAdapter] = ()) -> None:
        self._adapters: dict[str, ProviderAdapter] = {}
        for adapter in adapters:
            self.register(adapter)

    def register(self, adapter: ProviderAdapter) -> None:
        name = adapter.capability.provider_name
        if name in self._adapters:
            raise ValidationError(f"provider '{name}' is already registered")
        self._adapters[name] = adapter

    def names(self) -> list[str]:
        return sorted(self._adapters)

    def get(self, name: str) -> ProviderAdapter:
        try:
            return self._adapters[name]
        except KeyError as exc:
            raise ValidationError(
                f"unknown provider '{name}'; registered: {', '.join(self.names()) or 'none'}"
            ) from exc

    def capabilities(self) -> list[dict[str, object]]:
        return [self._adapters[name].capability.to_dict() for name in self.names()]

    def for_instrument(
        self, instrument_id: str, timeframe: str = "1m", *, offline_only: bool = False
    ) -> list[ProviderAdapter]:
        """Every adapter that can serve this instrument/timeframe, best first."""
        candidates = [
            adapter
            for adapter in self._adapters.values()
            if adapter.capability.supports(instrument_id, timeframe)
            and not (offline_only and adapter.capability.requires_network)
        ]
        # Offline adapters first: a request that can be answered from disk should
        # never depend on a network the operator may not have.
        candidates.sort(key=lambda a: (a.capability.requires_network, a.capability.provider_name))
        return candidates


def default_registry(
    csv_path: Path | str | None = None, instrument_id: str = "XAUUSD"
) -> ProviderRegistry:
    """The adapters available without network or credentials."""
    adapters: list[ProviderAdapter] = [StooqAdapter()]
    if csv_path is not None:
        adapters.append(CsvFileAdapter(csv_path, instrument_id=instrument_id))
    return ProviderRegistry(adapters)


def next_window(
    cursor: DownloadCursor, requested_end: datetime, step: timedelta
) -> DownloadRequest:
    """Build the next incremental request for a resumed download."""
    start = cursor.resume_from(requested_end - step)
    return DownloadRequest(
        provider_name=cursor.provider_name,
        instrument_id=cursor.instrument_id,
        timeframe=cursor.timeframe,
        start=start,
        end=requested_end,
    )


def dedupe(bars: Sequence[MarketBar]) -> list[MarketBar]:
    """Drop duplicate timestamps, keeping the later-arriving bar.

    Providers occasionally repeat a boundary bar between pages. Keeping the
    last occurrence matches "the most recent revision wins" and is documented
    rather than accidental.
    """
    by_ts: dict[datetime, MarketBar] = {}
    for bar in bars:
        by_ts[bar.timestamp] = bar
    return [by_ts[key] for key in sorted(by_ts)]


def content_hash(bars: Sequence[MarketBar]) -> str:
    """Stable checksum of the bar content, used for immutable dataset versions."""
    digest = hashlib.sha256()
    for bar in bars:
        digest.update(
            f"{bar.timestamp.isoformat()}|{bar.open}|{bar.high}|{bar.low}|{bar.close}|{bar.volume}\n".encode()
        )
    return digest.hexdigest()
