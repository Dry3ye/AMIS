"""Deterministic timeframe aggregation from M1 (brief §1 "After first use" item 1).

M1 is the canonical resolution. Anything coarser is derived, never downloaded
independently, so two timeframes can never disagree about the same minute.

Three rules make the derivation safe:

1. **UTC bucketing.** A bucket is ``floor(ts / interval) * interval`` in UTC.
2. **Completeness or nothing.** A bucket is emitted only when *every* expected
   M1 slot inside it is present. A partial bucket is rejected, never
   forward-filled: an aggregated bar with a silent hole in its high/low is a
   fabricated bar, and every downstream drawdown and stop-touch depends on it.
3. **No re-aggregation.** Aggregating an already-aggregated series is refused,
   because the minute grid it needs has been lost.

Session-aligned bars (e.g. 30-minute bars starting at the London open) are a
separate concern; floor-to-midnight is wrong for session work, so ``anchor``
exists for callers that need it, but the default is plain UTC flooring.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from atos.domain.bar_validation import parse_timeframe
from atos.errors import ValidationError


@dataclass(frozen=True)
class AggregateBar:
    """One aggregated bar with its completeness audit trail."""

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    source_bars: int

    def to_dict(self) -> dict[str, object]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "source_bars": self.source_bars,
        }


@dataclass(frozen=True)
class AggregationReport:
    """What the aggregation did, including the buckets it refused to emit."""

    source_timeframe: str
    target_timeframe: str
    source_bars: int
    emitted_bars: int
    rejected_buckets: int
    expected_per_bucket: int

    def to_dict(self) -> dict[str, object]:
        return {
            "source_timeframe": self.source_timeframe,
            "target_timeframe": self.target_timeframe,
            "source_bars": self.source_bars,
            "emitted_bars": self.emitted_bars,
            "rejected_buckets": self.rejected_buckets,
            "expected_per_bucket": self.expected_per_bucket,
        }


def aggregate(
    bars: Iterable[AggregateBar | Sequence[object]],
    *,
    source_timeframe: str,
    target_timeframe: str,
    anchor: datetime | None = None,
    base_timeframe: str = "1m",
) -> tuple[list[AggregateBar], AggregationReport]:
    """Aggregate ``bars`` from ``source_timeframe`` up to ``target_timeframe``.

    ``bars`` may be :class:`AggregateBar` instances or the tuple shape
    ``(timestamp, open, high, low, close, volume)``. ``base_timeframe`` is the
    grid the source bars must sit on; it defaults to one minute, matching the
    "M1 is canonical" rule.
    """
    source_seconds = parse_timeframe(source_timeframe)
    target_seconds = parse_timeframe(target_timeframe)
    grid_seconds = parse_timeframe(base_timeframe)
    if target_seconds <= source_seconds:
        raise ValidationError(
            f"target timeframe {target_timeframe} must be coarser than source {source_timeframe}"
        )
    if target_seconds % source_seconds:
        raise ValidationError(
            f"{target_timeframe} is not an integer multiple of {source_timeframe}; "
            "a bucket boundary would fall between source bars"
        )
    expected = target_seconds // source_seconds

    normalised = sorted((_coerce(bar) for bar in bars), key=lambda bar: bar.timestamp)
    if not normalised:
        return [], AggregationReport(source_timeframe, target_timeframe, 0, 0, 0, expected)

    _reject_reaggregation(normalised, grid_seconds)

    origin = anchor or datetime(1970, 1, 1, tzinfo=UTC)
    if origin.tzinfo is None:
        raise ValidationError("anchor must be timezone-aware")

    buckets: dict[datetime, list[AggregateBar]] = {}
    for bar in normalised:
        offset = int((bar.timestamp - origin).total_seconds())
        bucket_index = offset // target_seconds
        bucket_ts = origin + timedelta(seconds=bucket_index * target_seconds)
        buckets.setdefault(bucket_ts, []).append(bar)

    out: list[AggregateBar] = []
    rejected = 0
    for bucket_ts in sorted(buckets):
        members = buckets[bucket_ts]
        # Every expected slot must be present exactly once. Duplicates are
        # caught upstream by the validator, but a partial bucket can also arise
        # legitimately at the start/end of a truncated download.
        if len(members) != expected:
            rejected += 1
            continue
        expected_slots = {
            bucket_ts + timedelta(seconds=step * source_seconds) for step in range(expected)
        }
        if {member.timestamp for member in members} != expected_slots:
            rejected += 1
            continue
        out.append(
            AggregateBar(
                timestamp=bucket_ts,
                open=members[0].open,
                high=max(member.high for member in members),
                low=min(member.low for member in members),
                close=members[-1].close,
                volume=sum(member.volume for member in members),
                source_bars=len(members),
            )
        )

    return out, AggregationReport(
        source_timeframe=source_timeframe,
        target_timeframe=target_timeframe,
        source_bars=len(normalised),
        emitted_bars=len(out),
        rejected_buckets=rejected,
        expected_per_bucket=expected,
    )


def _coerce(bar: AggregateBar | Sequence[object]) -> AggregateBar:
    if isinstance(bar, AggregateBar):
        return bar
    values = list(bar)
    if len(values) < 6:
        raise ValidationError("aggregate() expects (timestamp, o, h, l, c, volume) tuples")
    timestamp = values[0]
    if not isinstance(timestamp, datetime):
        raise ValidationError("bar timestamp must be a datetime")
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValidationError("bar timestamp must include a timezone")
    return AggregateBar(
        timestamp=timestamp.astimezone(UTC),
        open=float(values[1]),  # type: ignore[arg-type]
        high=float(values[2]),  # type: ignore[arg-type]
        low=float(values[3]),  # type: ignore[arg-type]
        close=float(values[4]),  # type: ignore[arg-type]
        volume=float(values[5]),  # type: ignore[arg-type]
        source_bars=1,
    )


def _reject_reaggregation(bars: list[AggregateBar], grid_seconds: int) -> None:
    """Refuse a series whose bars are not on the declared base grid."""
    for previous, current in zip(bars, bars[1:], strict=False):
        delta = (current.timestamp - previous.timestamp).total_seconds()
        if delta and delta % grid_seconds != 0:
            raise ValidationError(
                "bars are not aligned to the declared base timeframe; "
                "re-aggregating an aggregated series is refused"
            )
    for bar in bars:
        if bar.timestamp.timestamp() % grid_seconds != 0:
            raise ValidationError(
                f"bar at {bar.timestamp.isoformat()} is not on the {grid_seconds}s grid; "
                "re-aggregating an aggregated series is refused"
            )
        if bar.source_bars > 1:
            raise ValidationError(
                "an aggregated bar cannot be aggregated again; derive both "
                "timeframes from the same M1 source instead"
            )
