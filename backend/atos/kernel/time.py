"""Injected clock abstraction for deterministic runtimes."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone


class Clock(ABC):
    """Time source injected into the kernel (never read the wall clock directly)."""

    @abstractmethod
    def utcnow(self) -> datetime:
        """Current UTC time for the runtime."""
        raise NotImplementedError


class WallClock(Clock):
    """Real wall clock (Live runtime only)."""

    def utcnow(self) -> datetime:
        return datetime.now(timezone.utc)


class VirtualClock(Clock):
    """Deterministic virtual clock (Backtest/Replay runtime).

    Advances by a fixed step per call, never touches the wall clock.
    """

    def __init__(self, start: datetime, step: timedelta = timedelta(milliseconds=1)) -> None:
        self._current = start
        self._step_size = step
        self._tick = 0

    def utcnow(self) -> datetime:
        result = self._current
        self._current = self._current + self._step_size
        self._tick += 1
        return result

    @property
    def tick(self) -> int:
        return self._tick


class FixedClock(Clock):
    """Constant clock for deterministic tests."""

    def __init__(self, fixed: datetime) -> None:
        self._fixed = fixed

    def utcnow(self) -> datetime:
        return self._fixed