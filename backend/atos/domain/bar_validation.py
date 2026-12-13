"""Pure bar-validation rules for the five-minute session workflow.

The rules are deterministic functions of the parsed rows and their provenance;
they never read the wall clock unless the caller supplies ``now`` explicitly.
Separations follow ADR-009: scheduled closures are *not* gaps, and no price is
ever interpolated or repaired.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from atos.domain.sessions import DEFAULT_SESSIONS, SessionWindow, session_windows

TIMEFRAME_SECONDS: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
}

_TF_PATTERN = re.compile(r"^(\d+)(m|h)$")


class BarValidationError(ValueError):
    """Raised when a dataset cannot be admitted at all (not row-level)."""


def parse_timeframe(value: str) -> int:
    """Return a timeframe's length in seconds (raises on unsupported values)."""
    text = value.strip().lower()
    match = _TF_PATTERN.match(text)
    if not match:
        raise BarValidationError(f"unsupported timeframe '{value}'")
    amount, unit = int(match.group(1)), match.group(2)
    seconds = amount * (60 if unit == "m" else 3600)
    if seconds not in TIMEFRAME_SECONDS.values():
        raise BarValidationError(f"unsupported timeframe '{value}'")
    return seconds


def is_m5(timeframe: str) -> bool:
    """True when the timeframe is exactly five minutes."""
    try:
        return parse_timeframe(timeframe) == 300
    except BarValidationError:
        return False


@dataclass(frozen=True)
class ParsedBar:
    """One validated row before it becomes a canonical ``MarketBar``."""

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    symbol: str | None = None
    provider: str | None = None


@dataclass
class ValidationReport:
    """Structured validation outcome (counts, reasons, bounded samples)."""

    timeframe: str
    rows: int
    first_ts: str | None = None
    last_ts: str | None = None
    errors: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    missing_bars: int = 0
    scheduled_closures: int = 0
    misaligned_intervals: int = 0
    duplicates: int = 0
    gap_samples: list[dict[str, Any]] = field(default_factory=list)
    session_status: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def valid(self) -> bool:
        """True when no blocking errors were found."""
        return not self.errors

    @property
    def status(self) -> str:
        if self.errors:
            return "invalid"
        return "warning" if self.warnings else "valid"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "timeframe": self.timeframe,
            "rows": self.rows,
            "first_ts": self.first_ts,
            "last_ts": self.last_ts,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "missing_bars": self.missing_bars,
            "scheduled_closures": self.scheduled_closures,
            "misaligned_intervals": self.misaligned_intervals,
            "duplicates": self.duplicates,
            "gap_samples": list(self.gap_samples[:20]),
            "session_status": dict(self.session_status),
        }


def _finite(value: float) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value)


def validate_bars(
    bars: list[ParsedBar],
    *,
    timeframe: str,
    sessions: list[dict[str, object]] | None = None,
    now: datetime | None = None,
) -> ValidationReport:
    """Validate parsed bars; blocking problems land in ``errors``.

    Row-level problems are counted with a bounded sample so a hostile file
    cannot blow up the response or the logs.
    """
    seconds = parse_timeframe(timeframe)
    interval = timedelta(seconds=seconds)
    report = ValidationReport(timeframe=timeframe, rows=len(bars))
    if not bars:
        report.errors.append({"code": "empty_dataset", "count": 0, "samples": []})
        return report

    windows = _windows(sessions)
    seen: set[datetime] = set()
    previous: datetime | None = None
    bad_rows: list[dict[str, Any]] = []
    duplicate_rows: list[str] = []
    unsorted_rows = 0
    out_of_session = 0

    for index, bar in enumerate(bars):
        ts = bar.timestamp
        row_errors: list[str] = []
        if ts.tzinfo is None or ts.utcoffset() is None:
            row_errors.append("naive_timestamp")
        values = (bar.open, bar.high, bar.low, bar.close, bar.volume)
        if not all(_finite(value) for value in values):
            row_errors.append("non_finite_price")
        elif min(bar.open, bar.high, bar.low, bar.close) <= 0:
            row_errors.append("non_positive_price")
        elif bar.volume < 0:
            row_errors.append("negative_volume")
        elif bar.high < max(bar.open, bar.close, bar.low) or bar.low > min(
            bar.open, bar.close, bar.high
        ):
            row_errors.append("inconsistent_ohlc")
        if seconds and ts.timestamp() % seconds != 0:
            row_errors.append("misaligned_timestamp")
        if row_errors:
            if len(bad_rows) < 20:
                bad_rows.append({"index": index, "timestamp": ts.isoformat(), "codes": row_errors})
            continue
        if ts in seen:
            duplicate_rows.append(ts.isoformat())
            continue
        seen.add(ts)
        if previous is not None and ts < previous:
            unsorted_rows += 1
        previous = ts

    if bad_rows:
        report.errors.append(
            {"code": "malformed_rows", "count": _count_bad(bars), "samples": bad_rows}
        )
    if duplicate_rows:
        report.duplicates = len(duplicate_rows)
        report.errors.append(
            {
                "code": "duplicate_timestamps",
                "count": len(duplicate_rows),
                "samples": duplicate_rows[:20],
            }
        )
    if unsorted_rows:
        report.errors.append({"code": "out_of_order", "count": unsorted_rows, "samples": []})

    clean = sorted((bar for bar in bars if bar.timestamp in seen), key=lambda bar: bar.timestamp)
    if not clean:
        report.errors.append({"code": "no_valid_rows", "count": 0, "samples": []})
        return report
    report.first_ts = clean[0].timestamp.isoformat()
    report.last_ts = clean[-1].timestamp.isoformat()

    # Incomplete last bar: its close time is still in the future.
    if now is not None and clean[-1].timestamp + interval > now:
        report.errors.append(
            {
                "code": "incomplete_last_bar",
                "count": 1,
                "samples": [clean[-1].timestamp.isoformat()],
            }
        )

    _classify_intervals(report, clean, interval, windows)
    _classify_sessions(report, clean, interval, windows, out_of_session)
    if out_of_session:
        report.warnings.append(
            {"code": "bars_outside_session", "count": out_of_session, "samples": []}
        )
    providers = Counter(bar.provider for bar in clean if bar.provider)
    if len(providers) > 1:
        report.errors.append(
            {"code": "mixed_providers", "count": len(providers), "samples": sorted(providers)}
        )
    return report


def _count_bad(bars: list[ParsedBar]) -> int:
    """Count rows with structural problems (independent of the sample cap)."""
    count = 0
    for bar in bars:
        values = (bar.open, bar.high, bar.low, bar.close, bar.volume)
        if (
            bar.timestamp.tzinfo is None
            or not all(_finite(value) for value in values)
            or min(bar.open, bar.high, bar.low, bar.close) <= 0
            or bar.high < max(bar.open, bar.close, bar.low)
            or bar.low > min(bar.open, bar.close, bar.high)
        ):
            count += 1
    return count


def _windows(sessions: list[dict[str, object]] | None) -> tuple[SessionWindow, ...]:
    return session_windows(sessions) if sessions else DEFAULT_SESSIONS


def _any_session_contains(windows: tuple[SessionWindow, ...], when: datetime) -> bool:
    return any(window.contains(when) for window in windows)


def _same_session_day(windows: tuple[SessionWindow, ...], start: datetime, end: datetime) -> bool:
    """True when both instants belong to the same session calendar day.

    A dataset does not have to cover every trading day, so a multi-day gap is a
    closure we cannot distinguish from missing data; it is classified as a
    closure rather than as corruption.
    """
    return any(
        window.contains(start)
        and window.contains(end)
        and window.session_date(start) == window.session_date(end)
        for window in windows
    )


def _classify_intervals(
    report: ValidationReport,
    bars: list[ParsedBar],
    interval: timedelta,
    windows: tuple[SessionWindow, ...],
) -> None:
    """Split every gap into scheduled closures versus missing data."""
    for previous, current in zip(bars, bars[1:], strict=False):
        delta = current.timestamp - previous.timestamp
        if delta == interval:
            continue
        if delta < interval:
            continue  # duplicate/out-of-order already reported
        steps = int(delta / interval)
        if delta % interval:
            report.misaligned_intervals += 1
            if len(report.gap_samples) < 20:
                report.gap_samples.append(
                    {
                        "from": previous.timestamp.isoformat(),
                        "to": current.timestamp.isoformat(),
                        "kind": "misaligned",
                    }
                )
            continue
        missing = 0
        for step in range(1, steps):
            slot = previous.timestamp + step * interval
            if _any_session_contains(windows, slot):
                missing += 1
        # A gap that spans more than one session day is a closure between
        # trading days, not missing data: the dataset simply has no bars for
        # that day. Count those slots as scheduled so a weekend or holiday is
        # never reported as corruption.
        if _same_session_day(windows, previous.timestamp, current.timestamp):
            scheduled = steps - 1 - missing
        else:
            scheduled = steps - 1
            missing = 0
        report.missing_bars += missing
        report.scheduled_closures += scheduled
        if missing and len(report.gap_samples) < 20:
            report.gap_samples.append(
                {
                    "from": previous.timestamp.isoformat(),
                    "to": current.timestamp.isoformat(),
                    "kind": "missing_data",
                    "missing": missing,
                }
            )
    if report.missing_bars:
        report.warnings.append(
            {"code": "missing_bars", "count": report.missing_bars, "samples": []}
        )


def _classify_sessions(
    report: ValidationReport,
    bars: list[ParsedBar],
    interval: timedelta,
    windows: tuple[SessionWindow, ...],
    out_of_session: int,
) -> None:
    """Per session-day coverage and validity, shared by every view of the run."""
    per_session: dict[tuple[str, str], dict[str, Any]] = {}
    for bar in bars:
        inside = [window for window in windows if window.contains(bar.timestamp)]
        if not inside:
            out_of_session += 1
            continue
        window = inside[0]
        day = window.session_date(bar.timestamp)
        entry = per_session.setdefault(
            (window.name, day.isoformat()),
            {"bars": 0, "first": bar.timestamp, "last": bar.timestamp},
        )
        entry["bars"] += 1
        entry["first"] = min(entry["first"], bar.timestamp)
        entry["last"] = max(entry["last"], bar.timestamp)

    for (name, day_iso), entry in sorted(per_session.items()):
        window = next(window for window in windows if window.name == name)
        start, end = window.bounds(date.fromisoformat(day_iso))
        expected = int((end - start) / interval)
        coverage = entry["bars"] / expected if expected else 0.0
        status = "complete"
        reason: str | None = None
        if coverage < 0.9:
            status, reason = "invalid_window", "missing_bars"
        elif entry["first"] - start >= interval:
            status, reason = "invalid_window", "late_open"
        elif coverage < 1.0:
            status, reason = "partial", "missing_bars"
        report.session_status[f"{name}:{day}"] = {
            "bars": entry["bars"],
            "expected": expected,
            "coverage": round(coverage, 4),
            "status": status,
            "reason": reason,
        }


__all__ = [
    "BarValidationError",
    "ParsedBar",
    "TIMEFRAME_SECONDS",
    "ValidationReport",
    "is_m5",
    "parse_timeframe",
    "validate_bars",
]
