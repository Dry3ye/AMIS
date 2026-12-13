"""Deterministic M1 -> M5/M15/H1 aggregation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from atos.data.aggregation import AggregateBar, aggregate
from atos.errors import ValidationError

BASE = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)


def _series(count: int, step_minutes: int = 1, *, start: datetime = BASE) -> list[tuple]:
    bars = []
    for index in range(count):
        ts = start + timedelta(minutes=index * step_minutes)
        price = 100.0 + index * 0.1
        bars.append((ts, price, price + 0.5, price - 0.3, price + 0.2, 10.0))
    return bars


class TestAggregate:
    def test_m5_from_m1(self) -> None:
        bars, report = aggregate(_series(10), source_timeframe="1m", target_timeframe="5m")
        assert len(bars) == 2
        assert report.emitted_bars == 2
        assert report.rejected_buckets == 0
        assert report.expected_per_bucket == 5
        first = bars[0]
        assert first.timestamp == BASE
        assert first.source_bars == 5
        # open from the first minute, close from the last
        assert first.open == pytest.approx(100.0)
        assert first.close == pytest.approx(100.4 + 0.2)
        assert first.high == pytest.approx(max(100.0 + i * 0.1 + 0.5 for i in range(5)))
        assert first.low == pytest.approx(min(100.0 + i * 0.1 - 0.3 for i in range(5)))
        assert first.volume == pytest.approx(50.0)

    def test_previously_aggregated_series_is_refused(self) -> None:
        bars, _ = aggregate(_series(10), source_timeframe="1m", target_timeframe="5m")
        with pytest.raises(ValidationError, match="cannot be aggregated again"):
            aggregate(bars, source_timeframe="5m", target_timeframe="15m", base_timeframe="5m")

    def test_unaligned_series_is_refused(self) -> None:
        # 2-minute bars on a 1-minute grid still pass, but 90s bars do not.
        offset = BASE + timedelta(seconds=30)
        bars = [(offset + timedelta(seconds=90 * i), 1, 2, 0.5, 1.5, 1) for i in range(4)]
        with pytest.raises(ValidationError, match="not on the .* grid|not aligned"):
            aggregate(bars, source_timeframe="1m", target_timeframe="5m")

    def test_partial_bucket_is_dropped_not_filled(self) -> None:
        bars = _series(7)  # one full 5m bucket + two orphan minutes
        out, report = aggregate(bars, source_timeframe="1m", target_timeframe="5m")
        assert len(out) == 1
        assert report.rejected_buckets == 1
        assert report.source_bars == 7

    def test_a_hole_inside_a_bucket_rejects_the_bucket(self) -> None:
        bars = _series(5)
        del bars[2]  # missing minute inside the bucket
        out, report = aggregate(bars, source_timeframe="1m", target_timeframe="5m")
        assert out == []
        assert report.rejected_buckets == 1

    def test_target_must_be_coarser(self) -> None:
        with pytest.raises(ValidationError, match="must be coarser"):
            aggregate(_series(5), source_timeframe="5m", target_timeframe="5m")

    def test_target_must_be_an_integer_multiple(self, monkeypatch) -> None:
        # Every whitelisted pair is an exact multiple, so the guard is exercised
        # by widening the timeframe parse to include an awkward 7m source.
        import atos.data.aggregation as aggregation

        seconds = {"7m": 420, "15m": 900, "1m": 60, "5m": 300}
        monkeypatch.setattr(
            aggregation,
            "parse_timeframe",
            lambda value: seconds[value.strip().lower()],
        )
        with pytest.raises(ValidationError, match="integer multiple"):
            aggregation.aggregate(_series(5), source_timeframe="7m", target_timeframe="15m")

    def test_naive_timestamps_are_refused(self) -> None:
        bars = [(datetime(2026, 1, 5, 8, 0), 1, 2, 0.5, 1.5, 1)]
        with pytest.raises(ValidationError, match="timezone"):
            aggregate(bars, source_timeframe="1m", target_timeframe="5m")

    def test_anchor_shifts_the_buckets(self) -> None:
        anchor = BASE + timedelta(minutes=2)
        out, _ = aggregate(_series(10), source_timeframe="1m", target_timeframe="5m", anchor=anchor)
        assert out[0].timestamp == anchor

    def test_empty_input(self) -> None:
        out, report = aggregate([], source_timeframe="1m", target_timeframe="5m")
        assert out == []
        assert report.source_bars == 0

    def test_deterministic(self) -> None:
        one = aggregate(_series(60), source_timeframe="1m", target_timeframe="15m")[0]
        two = aggregate(_series(60), source_timeframe="1m", target_timeframe="15m")[0]
        assert [bar.to_dict() for bar in one] == [bar.to_dict() for bar in two]

    def test_accepts_aggregate_bar_objects(self) -> None:
        bars = [AggregateBar(ts, o, h, low, c, v, 1) for ts, o, h, low, c, v in _series(10)]
        out, report = aggregate(bars, source_timeframe="1m", target_timeframe="5m")
        assert len(out) == 2
        assert report.source_bars == 10
