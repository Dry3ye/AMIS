"""Studio context uses only completed M5 bars before the setup."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from atos.research.session_sim import SessionBar

STEP = timedelta(minutes=5)


def bias(history: Sequence[SessionBar], when: datetime, minutes: int) -> int:
    stamp = when.astimezone(UTC)
    end = stamp.replace(minute=stamp.minute // minutes * minutes, second=0, microsecond=0)
    start = end - timedelta(minutes=minutes)
    group = [b for b in history if start <= b.timestamp < end]
    if len(group) != minutes // 5 or any(
        b.timestamp != start + i * STEP for i, b in enumerate(group)
    ):
        return 0
    change = group[-1].close - group[0].open
    return 1 if change > 0 else -1 if change < 0 else 0


def aligned(
    history: Sequence[SessionBar],
    when: datetime,
    bar: SessionBar,
    long: bool,
    timeframe: str,
    structure: str,
    zone: bool,
) -> bool:
    side = 1 if long else -1
    if timeframe != "off" and bias(history, when, 15 if timeframe == "M15" else 60) != side:
        return False
    if structure == "off" and not zone:
        return True
    # Use a contiguous suffix. No structure or zone survives a missing bar.
    start = len(history)
    while start and history[start - 1].timestamp == when - (len(history) - start + 1) * STEP:
        start -= 1
    bars = history[start:]
    previous = latest = 0
    origin = None
    for i in range(5, len(bars)):
        prior = bars[i - 5 : i]
        close = bars[i].close
        direction = (
            1
            if close > max(b.high for b in prior)
            else -1
            if close < min(b.low for b in prior)
            else 0
        )
        if direction:
            previous, latest = latest, direction
            if direction == side:
                origin = next((b for b in reversed(prior) if (b.close - b.open) * side < 0), None)
        if origin and (close < origin.low if long else close > origin.high):
            origin = None
    if structure != "off" and (
        latest != side or previous != (side if structure == "bos" else -side)
    ):
        return False
    if not zone:
        return True
    return (
        origin is not None
        and bar.low <= origin.high
        and bar.high >= origin.low
        and (bar.close >= origin.low if long else bar.close <= origin.high)
    )
