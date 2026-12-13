"""Session calendar: exchange-local windows resolved against the IANA zone database.

Sessions are configured in exchange-local time (``Europe/London`` 08:00–16:30,
``America/New_York`` 09:30–16:00 on weekdays). DST transitions are handled by
``zoneinfo``; no fixed UTC offset is ever assumed. Bar timestamps remain UTC
bar-open times (ADR-009 §1).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atos.errors import ValidationError

_LONDON = "Europe/London"
_NEW_YORK = "America/New_York"
_DISPLAY_ZONE = "Africa/Johannesburg"


@lru_cache(maxsize=32)
def _zone(name: str) -> ZoneInfo:
    """Cached zone lookup: ``ZoneInfo(...)`` re-reads the tz database per call."""
    return ZoneInfo(name)


@lru_cache(maxsize=512)
def _bounds(zone_name: str, day: date, start: time, end: time) -> tuple[datetime, datetime]:
    """Cached UTC bounds for one local day (a calendar day never changes)."""
    zone = _zone(zone_name)
    open_utc = datetime.combine(day, start, tzinfo=zone).astimezone(UTC)
    close_utc = datetime.combine(day, end, tzinfo=zone).astimezone(UTC)
    return open_utc, close_utc


@dataclass(frozen=True)
class SessionWindow:
    """One weekday session window in exchange-local time."""

    name: str
    timezone: str
    start: time
    end: time

    def bounds(self, day: date) -> tuple[datetime, datetime]:
        """UTC ``[open, close)`` bounds for a local calendar day."""
        return _bounds(self.timezone, day, self.start, self.end)

    def contains(self, when: datetime) -> bool:
        """True when the UTC instant falls inside this session on its local day."""
        local = when.astimezone(_zone(self.timezone))
        if local.weekday() > 4:  # Saturday/Sunday
            return False
        start, end = self.bounds(local.date())
        return start <= when < end

    def session_date(self, when: datetime) -> date:
        """Local calendar date of the session containing ``when``."""
        return when.astimezone(_zone(self.timezone)).date()


DEFAULT_SESSIONS: tuple[SessionWindow, ...] = (
    SessionWindow("London", _LONDON, time(8, 0), time(16, 30)),
    SessionWindow("NewYork", _NEW_YORK, time(9, 30), time(16, 0)),
)


def _validate_window(window: SessionWindow) -> None:
    if not window.name.strip():
        raise ValidationError("session name must not be blank")
    if window.start >= window.end:
        raise ValidationError(f"session '{window.name}' start must precede end")
    try:
        ZoneInfo(window.timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValidationError(f"unknown timezone '{window.timezone}'") from exc


def session_windows(specs: list[dict[str, object]] | None = None) -> tuple[SessionWindow, ...]:
    """Resolve configurable session definitions, defaulting to London + New York."""
    if not specs:
        return DEFAULT_SESSIONS
    windows: list[SessionWindow] = []
    for spec in specs:
        try:
            window = SessionWindow(
                name=str(spec["name"]),
                timezone=str(spec["timezone"]),
                start=_parse_time(spec["start"]),
                end=_parse_time(spec["end"]),
            )
        except KeyError as exc:
            raise ValidationError(f"session definition missing '{exc.args[0]}'") from exc
        _validate_window(window)
        windows.append(window)
    if len({window.name for window in windows}) != len(windows):
        raise ValidationError("session names must be unique")
    return tuple(windows)


def _parse_time(value: object) -> time:
    if isinstance(value, time):
        return value
    text = str(value)
    try:
        hours, minutes = text.split(":")[:2]
        parsed = time(int(hours), int(minutes))
    except (ValueError, IndexError) as exc:
        raise ValidationError(f"invalid session time '{text}', expected HH:MM") from exc
    return parsed


def sessions_by_date(
    windows: tuple[SessionWindow, ...], days: tuple[date, date]
) -> list[tuple[SessionWindow, date, datetime, datetime]]:
    """Enumerate ``(window, local_date, open_utc, close_utc)`` inside a UTC window.

    Both endpoints are inclusive UTC *dates*; the returned bounds are half-open
    UTC instants. A session whose bounds do not intersect the requested window
    is skipped.
    """
    start_day, end_day = days
    if start_day > end_day:
        raise ValidationError("session window start must not be after end")
    out: list[tuple[SessionWindow, date, datetime, datetime]] = []
    day = start_day - timedelta(days=1)
    while day <= end_day + timedelta(days=1):
        if day.weekday() <= 4:
            for window in windows:
                start, end = window.bounds(day)
                if end > datetime.combine(
                    start_day, time(0), tzinfo=UTC
                ) and start < datetime.combine(end_day + timedelta(days=1), time(0), tzinfo=UTC):
                    out.append((window, day, start, end))
        day += timedelta(days=1)
    out.sort(key=lambda item: (item[2], item[0].name))
    return out


def overlap_utc(
    window: SessionWindow, day: date, other: SessionWindow
) -> tuple[datetime, datetime] | None:
    """UTC overlap between one session and another session on its own local day."""
    start, end = window.bounds(day)
    overlap_start: datetime | None = None
    overlap_end: datetime | None = None
    for offset in (-1, 0, 1):
        other_day = day + timedelta(days=offset)
        other_start, other_end = other.bounds(other_day)
        low = max(start, other_start)
        high = min(end, other_end)
        if low < high:
            overlap_start = low if overlap_start is None else min(overlap_start, low)
            overlap_end = high if overlap_end is None else max(overlap_end, high)
    if overlap_start is None or overlap_end is None:
        return None
    return overlap_start, overlap_end


def display_timezone() -> str:
    """Operator display zone required by the brief (Africa/Johannesburg)."""
    return _DISPLAY_ZONE


__all__ = [
    "DEFAULT_SESSIONS",
    "SessionWindow",
    "display_timezone",
    "overlap_utc",
    "session_windows",
    "sessions_by_date",
]
