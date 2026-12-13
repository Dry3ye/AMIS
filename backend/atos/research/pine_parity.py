"""Signal-level parity harness against the Pine reference (brief §4).

**Status: harness only. No parity claim is made.**

The brief says "The companion package includes the original Pine code for exact
threshold reference." The repository contains no ``.pine`` file and no machine-
readable form of the three model definitions — only the model table in the
brief's prose. Without the reference there is nothing to compare against, so
this module provides the *machinery* for the comparison and records precisely
what cannot be settled without it.

What the harness does:

* Parses a Pine-generated signal export (CSV: one row per emitted signal with
  time, model, side, and the indicator values Pine computed).
* Compares it against signals produced by our strategy on the same bars.
* Classifies every mismatch into a category a human can act on: a signal we
  emit and Pine does not, one Pine emits and we do not, or a signal both emit
  with different side/stop/target — plus a tolerance band that separates a
  rounding difference from a rule difference.

Why a tolerance band rather than exact equality: TradingView rounds indicator
values for display and Pine's ``ta.atr`` seeding can differ from ours by a tiny
amount on the first few valid bars. Treating 0.0000001 as a rule mismatch would
bury the real ones. The band is a parameter and is recorded in the result.

The honest failure mode is the important one: if no export is supplied, the
harness reports ``status="reference_missing"`` and lists the unknowns. It never
returns an empty diff and calls that parity.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from atos.errors import ValidationError

MismatchKind = Literal["missing_in_ours", "extra_in_ours", "side", "level"]


@dataclass(frozen=True)
class PineSignal:
    """One signal as the Pine reference emitted it."""

    timestamp: datetime
    model: str
    side: str
    entry_reference: float
    stop_price: float | None = None
    target_price: float | None = None
    indicator_values: dict[str, float] = field(default_factory=dict)

    def key(self) -> tuple[str, str, datetime]:
        return (self.model, self.side, self.timestamp)


@dataclass(frozen=True)
class SignalMismatch:
    """A difference that a human must adjudicate."""

    kind: str
    model: str
    timestamp: datetime | None
    theirs: dict[str, Any] | None
    ours: dict[str, Any] | None
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "model": self.model,
            "timestamp": None if self.timestamp is None else self.timestamp.isoformat(),
            "theirs": self.theirs,
            "ours": self.ours,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class ParityReport:
    """The verdict, or the reason there is no verdict."""

    status: str
    reference: str
    compared_signals: int
    identical: int
    mismatches: tuple[SignalMismatch, ...]
    tolerance: float
    unknowns: tuple[str, ...] = ()

    @property
    def parity_established(self) -> bool:
        return self.status == "compared" and not self.mismatches

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reference": self.reference,
            "compared_signals": self.compared_signals,
            "identical": self.identical,
            "parity_established": self.parity_established,
            "tolerance": self.tolerance,
            "mismatch_count": len(self.mismatches),
            "mismatches": [mismatch.to_dict() for mismatch in self.mismatches[:100]],
            "unknowns": list(self.unknowns),
            "note": (
                "parity_established is False unless a real Pine export was compared "
                "and every signal matched. An absent reference is reported as "
                "'reference_missing', never as a pass."
            ),
        }


# The specific facts only the Pine source can settle. Recorded here so a
# reviewer sees the exact gaps rather than a vague "not verified".
PINE_UNKNOWNS: tuple[str, ...] = (
    "ATR seeding: Pine ta.atr uses RMA seeded from the first sma; our Wilder "
    "implementation seeds the same way, but the *first valid bar index* has not "
    "been confirmed against the reference.",
    "Efficiency ratio denominator: whether Pine guards a zero denominator "
    "(no movement) by returning na or by returning 1.0 is unknown.",
    "Session bar numbering: whether bar 1 is the first bar whose *open* is "
    "inside the session, or the first bar whose *close* is inside it.",
    "Tick rounding of stop/target: Pine may round to mintick before or after "
    "adding the ATR buffer; the order changes the stop by up to one tick.",
    "Reservation semantics: whether the 12-bar reservation starts at the signal "
    "bar or the fill bar.",
    "Cost filter: the exact comparison (gross R vs target R, or net R vs "
    "target R) and whether fees are included.",
    "Overlap priority: whether New York is evaluated before London on a "
    "shared session day, which the brief states but the Pine code would confirm.",
    "Warm-up: whether the 60-bar warm-up resets at each session open or runs "
    "continuously across sessions.",
)


def parse_pine_signals(data: bytes) -> list[PineSignal]:
    """Parse a CSV export of Pine signals.

    Required columns: ``timestamp, model, side, entry_reference``. Optional:
    ``stop_price, target_price`` and any ``ind_*`` columns, which are kept as
    indicator values for diagnosing a mismatch.
    """
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValidationError("Pine export has no header row")
    fields = {name.strip().lower(): name for name in reader.fieldnames}
    required = ("timestamp", "model", "side", "entry_reference")
    missing = [name for name in required if name not in fields]
    if missing:
        raise ValidationError(f"Pine export is missing columns: {', '.join(missing)}")

    signals: list[PineSignal] = []
    for line, row in enumerate(reader, start=2):
        raw = (row.get(fields["timestamp"]) or "").strip()
        if not raw:
            continue
        timestamp = _parse_time(raw, line)
        model = (row.get(fields["model"]) or "").strip()
        side = (row.get(fields["side"]) or "").strip().lower()
        if not model or side not in ("long", "short"):
            raise ValidationError(
                f"Pine export row {line} has model={model!r} side={side!r}; "
                "expected a model and long/short"
            )
        signals.append(
            PineSignal(
                timestamp=timestamp,
                model=model,
                side=side,
                entry_reference=float(row[fields["entry_reference"]]),
                stop_price=_optional_float(row, fields, "stop_price"),
                target_price=_optional_float(row, fields, "target_price"),
                indicator_values={
                    key: float(value)
                    for key, value in (
                        (name.strip().lower(), row[original])
                        for name, original in fields.items()
                        if name.strip().lower().startswith("ind_")
                    )
                    if (value or "").strip()
                },
            )
        )
    return sorted(signals, key=lambda signal: (signal.timestamp, signal.model))


def _parse_time(raw: str, line: int) -> datetime:
    text = raw.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(f"Pine export row {line} has a bad timestamp: {raw!r}") from exc
    if parsed.tzinfo is None:
        # Pine exports are usually in the chart's timezone; assuming UTC here
        # would silently shift every signal, so the caller must be explicit.
        raise ValidationError(
            f"Pine export row {line} has a naive timestamp; export with an offset"
        )
    return parsed.astimezone(UTC)


def _optional_float(row: dict[str, str], fields: dict[str, str], name: str) -> float | None:
    if name not in fields:
        return None
    raw = (row.get(fields[name]) or "").strip()
    if not raw:
        return None
    return float(raw)


def compare(
    theirs: Sequence[PineSignal],
    ours: Sequence[PineSignal],
    *,
    reference: str,
    tolerance: float = 1e-6,
) -> ParityReport:
    """Diff two signal sets, classifying each mismatch.

    Matching is by ``(model, side, timestamp)``: a signal emitted at the same
    bar with the same direction is "the same signal", and only its levels are
    then compared. Matching on levels would report a rounding difference as two
    independent missing signals, which sends a reader hunting for the wrong bug.
    """
    if tolerance <= 0:
        raise ValidationError("tolerance must be positive")
    if not theirs:
        return ParityReport(
            status="reference_missing",
            reference=reference,
            compared_signals=0,
            identical=0,
            mismatches=(),
            tolerance=tolerance,
            unknowns=PINE_UNKNOWNS,
        )

    ours_by_key = {signal.key(): signal for signal in ours}
    theirs_by_key = {signal.key(): signal for signal in theirs}
    mismatches: list[SignalMismatch] = []
    identical = 0

    for key, theirs_signal in theirs_by_key.items():
        ours_signal = ours_by_key.get(key)
        if ours_signal is None:
            mismatches.append(
                SignalMismatch(
                    kind="missing_in_ours",
                    model=theirs_signal.model,
                    timestamp=theirs_signal.timestamp,
                    theirs=_levels(theirs_signal),
                    ours=None,
                    detail="Pine emitted this signal; we did not",
                )
            )
            continue
        level_mismatch = _compare_levels(theirs_signal, ours_signal, tolerance)
        if level_mismatch is None:
            identical += 1
        else:
            mismatches.append(level_mismatch)

    for key, ours_signal in ours_by_key.items():
        if key in theirs_by_key:
            continue
        mismatches.append(
            SignalMismatch(
                kind="extra_in_ours",
                model=ours_signal.model,
                timestamp=ours_signal.timestamp,
                theirs=None,
                ours=_levels(ours_signal),
                detail="we emitted this signal; Pine did not",
            )
        )

    return ParityReport(
        status="compared",
        reference=reference,
        compared_signals=len(theirs_by_key),
        identical=identical,
        mismatches=tuple(mismatches),
        tolerance=tolerance,
        unknowns=() if not mismatches else PINE_UNKNOWNS,
    )


def _levels(signal: PineSignal) -> dict[str, Any]:
    return {
        "entry_reference": signal.entry_reference,
        "stop_price": signal.stop_price,
        "target_price": signal.target_price,
        "indicator_values": signal.indicator_values,
    }


def _compare_levels(
    theirs: PineSignal, ours: PineSignal, tolerance: float
) -> SignalMismatch | None:
    checks = (
        ("entry_reference", theirs.entry_reference, ours.entry_reference),
        ("stop_price", theirs.stop_price, ours.stop_price),
        ("target_price", theirs.target_price, ours.target_price),
    )
    for name, their_value, our_value in checks:
        if their_value is None or our_value is None:
            continue
        if abs(their_value - our_value) > tolerance:
            return SignalMismatch(
                kind="level",
                model=theirs.model,
                timestamp=theirs.timestamp,
                theirs=_levels(theirs),
                ours=_levels(ours),
                detail=(
                    f"{name} differs by {abs(their_value - our_value):.10f} (tolerance {tolerance})"
                ),
            )
    return None


def run_parity(
    pine_export: bytes | None,
    produce_ours: Callable[[], Iterable[PineSignal]],
    *,
    reference: str = "pine-cylinder-strategies",
    tolerance: float = 1e-6,
) -> ParityReport:
    """End-to-end: parse an export if present, then diff against our signals.

    ``pine_export=None`` is the honest default in this repository: the result is
    ``reference_missing`` with the unknown list attached, which is a truthful
    statement that parity has not been checked — not a green tick.
    """
    if pine_export is None:
        return ParityReport(
            status="reference_missing",
            reference=reference,
            compared_signals=0,
            identical=0,
            mismatches=(),
            tolerance=tolerance,
            unknowns=PINE_UNKNOWNS,
        )
    theirs = parse_pine_signals(pine_export)
    ours = list(produce_ours())
    return compare(theirs, ours, reference=reference, tolerance=tolerance)


__all__ = [
    "PINE_UNKNOWNS",
    "ParityReport",
    "PineSignal",
    "SignalMismatch",
    "compare",
    "parse_pine_signals",
    "run_parity",
]
