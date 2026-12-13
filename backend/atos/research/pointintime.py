"""Point-in-time access (brief §2: prevent look-ahead and leakage).

Look-ahead is easiest to prevent structurally rather than by discipline. A
strategy that receives the whole bar series can read the future by accident —
an off-by-one in a slice, an indicator computed once over the full array, a
"current price" taken from the last element. Handing it a view that physically
cannot serve a future index removes that whole class of bug.

:class:`PointInTimeView` exposes ``bars[:cursor + 1]`` and nothing beyond. The
cursor is advanced by the caller (the simulator) after each decision, so a
signal evaluated at bar *i* can only ever have seen bars 0..i.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Generic, TypeVar, overload

from atos.errors import ValidationError

T = TypeVar("T")


class LookAheadError(ValidationError):
    """Raised when code tries to read past the point-in-time cursor."""


@dataclass(init=False)
class PointInTimeView(Generic[T]):
    """A window over ``series`` that only widens forwards.

    ``at(index)`` returns ``series[index]`` only if ``index <= cursor``.
    Iterating yields the visible prefix. ``advance_to(index)`` moves the cursor
    forward and never backward, so a bug that rewinds the clock fails loudly
    instead of silently re-scoring an old decision with new data.
    """

    _source: tuple[T, ...]
    _cursor: int = -1

    def __init__(self, series: Sequence[T]) -> None:
        self._source = tuple(series)
        self._cursor = -1

    @property
    def series(self) -> tuple[T, ...]:
        return self._source[: self.visible]

    @property
    def cursor(self) -> int:
        return self._cursor

    @property
    def visible(self) -> int:
        return self._cursor + 1

    def advance_to(self, index: int) -> None:
        if index < self._cursor:
            raise LookAheadError(
                f"point-in-time cursor cannot move backwards ({self._cursor} -> {index})"
            )
        if index >= len(self._source):
            raise LookAheadError(
                f"cursor {index} is past the end of the series (len={len(self._source)})"
            )
        self._cursor = index

    def at(self, index: int) -> T:
        if index > self._cursor:
            raise LookAheadError(
                f"read of index {index} with cursor at {self._cursor}: "
                "that bar is in the future of this decision"
            )
        if index < 0:
            raise LookAheadError(f"negative index {index}")
        return self._source[index]

    def history(self) -> Sequence[T]:
        """Everything visible, oldest first. A copy, so callers cannot mutate it."""
        return self.series

    def latest(self) -> T:
        if self._cursor < 0:
            raise LookAheadError("no bar has been made visible yet")
        return self._source[self._cursor]

    def __iter__(self) -> Iterator[T]:
        return iter(self.series)

    def __len__(self) -> int:
        return self._cursor + 1


@dataclass(frozen=True, slots=True)
class CompletedBars(Sequence[T]):
    """Snapshot of a prefix, sharing immutable pages without exposing later bars."""

    pages: tuple[tuple[T, ...], ...] = ()
    tail: tuple[T, ...] = ()

    def append_bar(self, bar: T) -> CompletedBars[T]:
        tail = self.tail + (bar,)
        if len(tail) == 256:
            return CompletedBars(self.pages + (tail,), ())
        return CompletedBars(self.pages, tail)

    def __len__(self) -> int:
        return 256 * len(self.pages) + len(self.tail)

    @overload
    def __getitem__(self, index: int) -> T: ...
    @overload
    def __getitem__(self, index: slice) -> tuple[T, ...]: ...
    def __getitem__(self, index: int | slice) -> T | tuple[T, ...]:
        if isinstance(index, slice):
            return tuple(self[i] for i in range(*index.indices(len(self))))
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        page, off = divmod(index, 256)
        return self.tail[off] if page == len(self.pages) else self.pages[page][off]


@dataclass(frozen=True)
class DataSplit:
    """A half-open time split with an explicit embargo.

    ``embargo`` bars are dropped from the start of the test window. Without one,
    a strategy whose indicators look back N bars can see training data across
    the boundary, which is leakage that looks like skill.
    """

    train_start: datetime
    train_end: datetime
    test_start: datetime
    test_end: datetime
    embargo: int = 0

    def __post_init__(self) -> None:
        if self.train_start >= self.train_end:
            raise ValidationError("train window must be non-empty and ordered")
        if self.test_start >= self.test_end:
            raise ValidationError("test window must be non-empty and ordered")
        if self.test_start < self.train_end:
            raise ValidationError("test window must start at or after the train window ends")
        if self.embargo < 0:
            raise ValidationError("embargo cannot be negative")

    def to_dict(self) -> dict[str, object]:
        return {
            "train_start": self.train_start.isoformat(),
            "train_end": self.train_end.isoformat(),
            "test_start": self.test_start.isoformat(),
            "test_end": self.test_end.isoformat(),
            "embargo": self.embargo,
        }
