"""Dataset verification against independent evidence.

The brief: "Validate imported real data against independent evidence before
declaring feed verification." These tests pin the refusals as tightly as the
acceptance — an inconclusive comparison must not promote.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from atos.db.migrate import migrate
from atos.errors import NotFoundError, ValidationError
from atos.services.imports import ImportService
from atos.services.verification import (
    MIN_OVERLAP_BARS,
    VerificationService,
    compare_frames,
)

START = datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
STEP = timedelta(minutes=5)


def _frame(count: int, price: float = 100.5, *, offset: float = 0.0) -> list:
    return [(START + STEP * index, price + offset) for index in range(count)]


def _csv(count: int = 200) -> bytes:
    lines = ["timestamp,open,high,low,close"]
    for index in range(count):
        ts = START + STEP * index
        lines.append(f"{ts.isoformat()},100.0,101.0,99.0,100.5")
    return "\n".join(lines).encode()


@pytest.fixture()
def imported(tmp_path: Path):
    db = tmp_path / "verify.db"
    migrate(db)
    ImportService(db).import_csv(
        _csv(),
        dataset_id="ds.v",
        filename="vendor.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=True,
    )
    return db


class TestCompareFrames:
    def test_identical_frames_pass(self) -> None:
        result = compare_frames(_frame(200), _frame(200), min_overlap=100)
        assert result.verdict == "pass"
        assert result.worst_difference == 0.0
        assert result.overlaps == 200

    def test_small_differences_within_tolerance_pass(self) -> None:
        result = compare_frames(_frame(200), _frame(200, offset=0.04), tolerance=0.05)
        assert result.verdict == "pass"
        assert result.worst_difference == pytest.approx(0.04)

    def test_a_difference_beyond_tolerance_fails(self) -> None:
        result = compare_frames(_frame(200), _frame(200, offset=0.5), tolerance=0.05)
        assert result.verdict == "fail"
        assert result.bars_outside_tolerance == 200

    def test_too_few_overlaps_is_inconclusive_not_a_pass(self) -> None:
        # Two bars agreeing is a coincidence, not evidence.
        result = compare_frames(_frame(5), _frame(5), min_overlap=100)
        assert result.verdict == "inconclusive"
        assert not result.passed

    def test_exact_minimum_overlap_passes(self) -> None:
        result = compare_frames(_frame(100), _frame(100), min_overlap=100)
        assert result.verdict == "pass"

    def test_no_shared_timestamps_is_an_error(self) -> None:
        shifted = [(START + timedelta(days=30) + STEP * i, 100.5) for i in range(10)]
        with pytest.raises(ValidationError, match="share no timestamps"):
            compare_frames(_frame(10), shifted)

    def test_unmatched_bars_are_counted_separately(self) -> None:
        shorter = _frame(150)
        result = compare_frames(_frame(200), shorter, min_overlap=100)
        assert result.overlaps == 150
        assert result.missing_in_reference == 50
        assert result.missing_in_candidate == 0

    def test_naive_timestamps_are_refused(self) -> None:
        naive = [(datetime(2026, 1, 5, 8, 0), 100.5)]
        with pytest.raises(ValidationError, match="timezone-aware"):
            compare_frames(naive, naive)

    def test_tolerance_must_be_positive(self) -> None:
        with pytest.raises(ValidationError, match="tolerance"):
            compare_frames(_frame(5), _frame(5), tolerance=0)

    def test_serialises(self) -> None:
        payload = compare_frames(_frame(200), _frame(200)).to_dict()
        assert payload["verdict"] == "pass"
        assert payload["overlaps"] == 200


class TestVerificationService:
    def test_promotes_on_convincing_evidence(self, imported: Path) -> None:
        service = VerificationService(imported)
        result = service.verify_dataset(
            "ds.v",
            candidate=_frame(200),
            reference=_frame(200, offset=0.02),
            reference_source="vendor B",
            tolerance=0.05,
        )
        assert result["promoted"] is True
        assert result["reason"] == "verified"
        assert service.provenance("ds.v").is_verified

    def test_records_the_evidence(self, imported: Path) -> None:
        service = VerificationService(imported)
        service.verify_dataset(
            "ds.v",
            candidate=_frame(200),
            reference=_frame(200, offset=0.02),
            reference_source="vendor B",
            reference_url="https://example.invalid/bars.csv",
            checked_by="operator",
            tolerance=0.05,
        )
        provenance = service.provenance("ds.v")
        assert provenance.evidence is not None
        assert provenance.evidence.reference_source == "vendor B"
        assert provenance.evidence.compared_bars == 200
        assert provenance.evidence.passed

    def test_inconclusive_does_not_promote(self, imported: Path) -> None:
        service = VerificationService(imported)
        result = service.verify_dataset(
            "ds.v",
            candidate=_frame(10),
            reference=_frame(10),
            reference_source="vendor B",
            tolerance=0.05,
        )
        assert result["promoted"] is False
        assert result["reason"] == "inconclusive"
        assert not service.provenance("ds.v").is_verified

    def test_over_tolerance_does_not_promote(self, imported: Path) -> None:
        service = VerificationService(imported)
        result = service.verify_dataset(
            "ds.v",
            candidate=_frame(200),
            reference=_frame(200, offset=5.0),
            reference_source="vendor B",
            tolerance=0.05,
        )
        assert result["promoted"] is False
        assert result["reason"] == "tolerance_exceeded"
        assert not service.provenance("ds.v").is_verified

    def test_unknown_dataset_is_a_404(self, imported: Path) -> None:
        with pytest.raises(NotFoundError, match="no bars"):
            VerificationService(imported).verify_dataset(
                "ds.nope",
                candidate=_frame(200),
                reference=_frame(200),
                reference_source="vendor B",
            )

    def test_default_provenance_is_imported(self, imported: Path) -> None:
        provenance = VerificationService(imported).provenance("ds.v")
        assert provenance.origin == "imported"
        assert not provenance.is_verified

    def test_verification_is_repeatable_with_new_evidence(self, imported: Path) -> None:
        service = VerificationService(imported)
        service.verify_dataset(
            "ds.v",
            candidate=_frame(200),
            reference=_frame(200, offset=0.01),
            reference_source="vendor B",
            tolerance=0.05,
        )
        again = service.verify_dataset(
            "ds.v",
            candidate=_frame(200),
            reference=_frame(200, offset=0.01),
            reference_source="vendor C",
            tolerance=0.05,
        )
        assert again["promoted"] is True
        assert service.provenance("ds.v").evidence.reference_source == "vendor C"

    def test_min_overlap_constant_is_meaningful(self) -> None:
        assert MIN_OVERLAP_BARS >= 100


class TestSyntheticCanNeverBeVerified:
    """The failure this guards actually happened during development.

    Running `research verify` with the fixture as both candidate and reference
    produced a perfect match and promoted it to 'verified'. A perfect match with
    itself is the weakest possible evidence, not the strongest.
    """

    def _synthetic_import(self, tmp_path: Path) -> Path:
        db = tmp_path / "synthetic.db"
        migrate(db)
        ImportService(db).import_csv(
            _csv(),
            dataset_id="ds.fixture",
            filename="fixture.csv",
            instrument_id="XAUUSD",
            timeframe="5m",
            acknowledge_naive_utc=True,
            origin="synthetic",
        )
        return db

    def test_a_perfect_self_comparison_does_not_promote(self, tmp_path: Path) -> None:
        db = self._synthetic_import(tmp_path)
        service = VerificationService(db)
        result = service.verify_dataset(
            "ds.fixture",
            candidate=_frame(200),
            reference=_frame(200),  # identical: the strongest "match" possible
            reference_source="the fixture itself",
            tolerance=0.05,
        )
        assert result["promoted"] is False
        assert result["reason"] == "synthetic_source"
        assert result["comparison"] is None
        assert service.provenance("ds.fixture").origin == "synthetic"

    def test_synthetic_provenance_is_read_from_the_spec(self, tmp_path: Path) -> None:
        db = self._synthetic_import(tmp_path)
        provenance = VerificationService(db).provenance("ds.fixture")
        assert provenance.origin == "synthetic"
        assert not provenance.may_be_promoted

    def test_an_imported_dataset_can_still_be_verified(self, imported: Path) -> None:
        # The guard must not block the real workflow.
        result = VerificationService(imported).verify_dataset(
            "ds.v",
            candidate=_frame(200),
            reference=_frame(200, offset=0.01),
            reference_source="vendor B",
            tolerance=0.05,
        )
        assert result["promoted"] is True
