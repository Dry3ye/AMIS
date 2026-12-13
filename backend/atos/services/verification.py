"""Dataset verification: independent cross-check before declaring a feed real.

The brief is explicit that fixture-only completion is not verified real-feed
operation, and that imported data must be validated "against independent
evidence before declaring feed verification". This service is that step, made
mechanical.

The workflow it supports:

1. An operator imports a broker CSV. It becomes ``origin='imported'``.
2. They obtain a *second, independent* set of bars for the same instrument and
   window (a data vendor, an exchange file, a different broker).
3. ``compare_frames`` aligns the two on timestamp and reports, per bar, the
   worst price difference and the count outside tolerance.
4. If the difference is inside tolerance **and** enough bars overlapped,
   ``verify_dataset`` records the evidence and lifts the dataset to
   ``verified``.

What it deliberately refuses:

* A dataset that is only synthetic can never be verified. Comparing our own
  generator with itself proves determinism, not data correctness.
* A comparison with too few overlapping bars is ``inconclusive``, not a pass.
  Two bars agreeing is a coincidence, not evidence.
* A comparison whose timestamps do not overlap at all is an error, not a
  near-miss.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from atos.db.connection import managed_connection
from atos.domain.provenance import Provenance, VerificationEvidence, promote
from atos.errors import NotFoundError, ValidationError

# A verification needs enough overlap to mean anything. Below this the result is
# "inconclusive" and the dataset stays imported.
MIN_OVERLAP_BARS = 100


@dataclass(frozen=True)
class CompareResult:
    """The arithmetic of one cross-check, with its verdict made explicit."""

    overlaps: int
    missing_in_reference: int
    missing_in_candidate: int
    worst_difference: float
    bars_outside_tolerance: int
    tolerance: float
    verdict: str

    @property
    def passed(self) -> bool:
        return self.verdict == "pass"

    def to_dict(self) -> dict[str, Any]:
        return {
            "overlaps": self.overlaps,
            "missing_in_reference": self.missing_in_reference,
            "missing_in_candidate": self.missing_in_candidate,
            "worst_difference": round(self.worst_difference, 10),
            "bars_outside_tolerance": self.bars_outside_tolerance,
            "tolerance": self.tolerance,
            "verdict": self.verdict,
        }


def compare_frames(
    candidate: Sequence[tuple[datetime, float]],
    reference: Sequence[tuple[datetime, float]],
    *,
    tolerance: float = 0.05,
    min_overlap: int = MIN_OVERLAP_BARS,
) -> CompareResult:
    """Compare closes on shared timestamps.

    ``candidate`` is the data under test; ``reference`` is the independent
    source. Only *close* prices are compared: it is the field every vendor
    agrees on, whereas highs and lows differ legitimately between venues with
    different auction mechanics.
    """
    if tolerance <= 0:
        raise ValidationError("tolerance must be positive")
    if min_overlap < 1:
        raise ValidationError("min_overlap must be at least 1")

    candidate_map = _normalise(candidate)
    reference_map = _normalise(reference)
    shared = sorted(set(candidate_map) & set(reference_map))
    if not shared:
        raise ValidationError(
            "candidate and reference share no timestamps; nothing can be verified"
        )

    worst = 0.0
    outside = 0
    for timestamp in shared:
        difference = abs(candidate_map[timestamp] - reference_map[timestamp])
        worst = max(worst, difference)
        if difference > tolerance:
            outside += 1

    if len(shared) < min_overlap:
        verdict = "inconclusive"
    elif outside:
        verdict = "fail"
    else:
        verdict = "pass"

    return CompareResult(
        overlaps=len(shared),
        missing_in_reference=len(set(candidate_map) - set(reference_map)),
        missing_in_candidate=len(set(reference_map) - set(candidate_map)),
        worst_difference=worst,
        bars_outside_tolerance=outside,
        tolerance=tolerance,
        verdict=verdict,
    )


def _normalise(frame: Sequence[tuple[datetime, float]]) -> dict[datetime, float]:
    out: dict[datetime, float] = {}
    for timestamp, price in frame:
        if timestamp.tzinfo is None:
            raise ValidationError("comparison timestamps must be timezone-aware")
        if not math.isfinite(price) or timestamp.astimezone(UTC) in out:
            raise ValidationError("nonfinite price or duplicate timestamp")
        out[timestamp.astimezone(UTC)] = float(price)
    return out


@dataclass
class VerificationService:
    """Persist verification evidence and lift a dataset's provenance."""

    db_path: Any

    def verify_dataset(
        self,
        dataset_id: str,
        *,
        candidate: Sequence[tuple[datetime, float]],
        reference: Sequence[tuple[datetime, float]],
        reference_source: str,
        reference_url: str | None = None,
        tolerance: float = 0.05,
        checked_by: str = "",
        notes: str = "",
        min_overlap: int = MIN_OVERLAP_BARS,
    ) -> dict[str, Any]:
        """Compare, record, and promote — but only when the evidence passes."""
        rows = self.bars(dataset_id)
        if not rows:
            raise NotFoundError(f"dataset '{dataset_id}' has no bars to verify")

        # A synthetic dataset can never be promoted, however well it compares.
        # Matching our own generator against itself proves the generator is
        # deterministic -- it says nothing about the market. This guard has to
        # come before the comparison, because a self-check otherwise produces a
        # perfect match and looks like the strongest possible evidence.
        current = self.provenance(dataset_id)
        if current.origin == "synthetic":
            return {
                "dataset_id": dataset_id,
                "promoted": False,
                "reason": "synthetic_source",
                "detail": (
                    "this dataset is synthetic; a synthetic series can never be "
                    "promoted to verified. Import a real source first."
                ),
                "comparison": None,
            }
        if not math.isfinite(tolerance) or min_overlap < MIN_OVERLAP_BARS:
            raise ValidationError("invalid tolerance or insufficient overlap threshold")
        if not reference_source.strip():
            raise ValidationError("reference source required")
        # The stored revision alone determines the candidate. A caller-supplied
        # frame can witness a subset, but cannot substitute unrelated prices.
        stored = _normalise(rows)
        witness = _normalise(candidate)
        if not witness or any(stored.get(t) != v for t, v in witness.items()):
            raise ValidationError("candidate does not match stored dataset")
        result = compare_frames(rows, reference, tolerance=tolerance, min_overlap=min_overlap)
        if result.verdict == "pass" and result.worst_difference == 0:
            return {
                "dataset_id": dataset_id,
                "promoted": False,
                "reason": "independence_unproven",
                "comparison": result.to_dict(),
                "detail": "Identical closing prices require separate lineage evidence.",
            }
        if result.verdict == "inconclusive":
            return {
                "dataset_id": dataset_id,
                "promoted": False,
                "reason": "inconclusive",
                "detail": (
                    f"only {result.overlaps} overlapping bars; at least {min_overlap} "
                    "are required before a comparison means anything"
                ),
                "comparison": result.to_dict(),
            }

        evidence = VerificationEvidence(
            reference_source=reference_source,
            reference_url=reference_url,
            compared_bars=result.overlaps,
            tolerance_price=tolerance,
            max_abs_difference=result.worst_difference,
            checked_by=checked_by,
            notes=notes,
        )
        if result.verdict == "fail" or not evidence.passed:
            self._record(dataset_id, "imported", evidence)
            return {
                "dataset_id": dataset_id,
                "promoted": False,
                "reason": "tolerance_exceeded",
                "detail": (
                    f"{result.bars_outside_tolerance} of {result.overlaps} bars differ by "
                    f"more than {tolerance}"
                ),
                "comparison": result.to_dict(),
            }

        self._record(dataset_id, "verified", evidence)
        # Provenance.promote re-checks the same rule independently: two copies of
        # the guard is deliberate, so a future refactor cannot remove one.
        promote(Provenance(origin="imported"), evidence)
        return {
            "dataset_id": dataset_id,
            "promoted": True,
            "reason": "verified",
            "comparison": result.to_dict(),
            "evidence": evidence.to_dict(),
        }

    def bars(self, dataset_id: str) -> list[tuple[datetime, float]]:
        """Closed bars for a dataset, as (timestamp, close)."""
        with managed_connection(self.db_path) as conn:
            rows = conn.execute(
                "SELECT occurred_at, close FROM market_bars "
                "WHERE dataset_id = ? ORDER BY occurred_at",
                (dataset_id,),
            ).fetchall()
        if rows:
            return [(_as_datetime(row[0]), float(row[1])) for row in rows]
        # Older imports stored bars in the legacy table.
        with managed_connection(self.db_path) as conn:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='bars'"
            ).fetchone()
            if exists is None:
                return []
            legacy = conn.execute(
                "SELECT timestamp, close FROM bars WHERE dataset_id = ? ORDER BY timestamp",
                (dataset_id,),
            ).fetchall()
        return [(_as_datetime(row[0]), float(row[1])) for row in legacy]

    def provenance(self, dataset_id: str) -> Provenance:
        # The dataset's own spec is authoritative for 'synthetic': a fixture
        # records source='fixture' at import, whether or not a verification row
        # exists.
        with managed_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT spec FROM dataset_specs WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
        if row is not None:
            import json

            spec = json.loads(row[0])
            if spec.get("origin") == "synthetic" or spec.get("source") == "fixture":
                return Provenance(origin="synthetic", detail="fixture dataset")
        with managed_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT origin, reference_source, compared_bars, tolerance_price, "
                "max_abs_difference, checked_at FROM dataset_verification "
                "WHERE dataset_id = ?",
                (dataset_id,),
            ).fetchone()
        if row is None:
            return Provenance(origin="imported", detail="no verification recorded")
        evidence = VerificationEvidence(
            reference_source=row[1],
            compared_bars=int(row[2]),
            tolerance_price=float(row[3]),
            max_abs_difference=float(row[4]),
            checked_at=_as_datetime(row[5]),
        )
        return Provenance(
            origin=str(row[0]),
            evidence=evidence if row[0] == "verified" else None,
        )

    def _record(self, dataset_id: str, origin: str, evidence: VerificationEvidence) -> None:
        with managed_connection(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO dataset_verification (dataset_id, origin, "
                "reference_source, reference_url, compared_bars, tolerance_price, "
                "max_abs_difference, passed, checked_at, checked_by, notes) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    dataset_id,
                    origin,
                    evidence.reference_source,
                    evidence.reference_url,
                    evidence.compared_bars,
                    evidence.tolerance_price,
                    evidence.max_abs_difference,
                    1 if evidence.passed else 0,
                    evidence.checked_at.isoformat(),
                    evidence.checked_by,
                    evidence.notes,
                ),
            )


def _as_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value).replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
