"""ADR-005 compliance: hypothesis records and dataset provenance."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from atos.domain.provenance import (
    IMPORTED,
    SYNTHETIC,
    Provenance,
    VerificationEvidence,
    promote,
    require_verified,
)
from atos.domain.research_protocol import HypothesisRecord, validate_phase_transition
from atos.errors import ValidationError
from atos.research.hypotheses import BY_MODEL, hypothesis_for, records
from atos.strat.session.config import MODELS


def _record(**overrides: object) -> HypothesisRecord:
    values: dict[str, object] = {
        "hypothesis_id": "H-2026-900-v1",
        "claim": "a claim",
        "mechanism": "a mechanism",
        "scope": "a scope",
        "signal": "a signal",
        "metric": "a metric",
        "cost_model": "costs v1",
        "kill_criteria": ("profit factor below 1",),
        "regime_assumptions": "liquid hours",
        "phase": "explore",
    }
    values.update(overrides)
    return HypothesisRecord(**values)  # type: ignore[arg-type]


class TestHypothesisRecord:
    def test_accepts_a_complete_record(self) -> None:
        record = _record()
        assert record.base_id == "H-2026-900"
        assert record.version == 1

    def test_rejects_a_malformed_id(self) -> None:
        with pytest.raises(ValidationError, match="must look like"):
            _record(hypothesis_id="hypothesis-1")

    @pytest.mark.parametrize(
        "field", ["claim", "mechanism", "scope", "signal", "metric", "cost_model"]
    )
    def test_rejects_blank_required_fields(self, field: str) -> None:
        with pytest.raises(ValidationError, match=field):
            _record(**{field: "   "})

    def test_rejects_an_unfalsifiable_record(self) -> None:
        # A record without kill criteria looks complete but cannot be tested.
        with pytest.raises(ValidationError, match="kill criterion"):
            _record(kill_criteria=())

    def test_requires_a_regime_clause(self) -> None:
        with pytest.raises(ValidationError, match="regime"):
            _record(regime_assumptions="  ")

    def test_rejects_an_unknown_phase(self) -> None:
        with pytest.raises(ValidationError, match="phase"):
            _record(phase="backtest")


class TestPhaseTransitions:
    def test_a_version_bump_within_a_phase_is_allowed(self) -> None:
        first = _record()
        second = _record(hypothesis_id="H-2026-900-v2")
        validate_phase_transition(first, second)

    def test_a_version_may_not_silently_become_a_confirmation(self) -> None:
        # The leak ADR-005 §2 prevents: exploring, seeing the holdout, then
        # relabelling the same hypothesis as a confirmation.
        first = _record()
        second = _record(hypothesis_id="H-2026-900-v2", phase="confirm")
        with pytest.raises(ValidationError, match="may not change phase"):
            validate_phase_transition(first, second)

    def test_version_must_increase(self) -> None:
        first = _record(hypothesis_id="H-2026-900-v2")
        second = _record(hypothesis_id="H-2026-900-v1")
        with pytest.raises(ValidationError, match="must increase"):
            validate_phase_transition(first, second)


class TestRegisteredHypotheses:
    def test_every_implemented_model_has_a_hypothesis(self) -> None:
        # ADR-005 compliance: a strategy without a hypothesis note fails review.
        # A model cannot ship without a pre-registered record.
        assert set(BY_MODEL) == set(MODELS)

    def test_every_record_is_falsifiable_and_cost_aware(self) -> None:
        for record in records():
            assert record.kill_criteria, record.hypothesis_id
            assert "spread" in record.cost_model.lower(), record.hypothesis_id
            assert record.regime_assumptions, record.hypothesis_id
            assert record.phase in ("explore", "confirm")

    def test_ids_are_unique_and_well_formed(self) -> None:
        ids = [record.hypothesis_id for record in records()]
        assert len(ids) == len(set(ids))

    def test_unknown_model_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="no pre-registered hypothesis"):
            hypothesis_for("magic_model")

    def test_records_serialise(self) -> None:
        payload = hypothesis_for("opening_break").to_dict()
        assert payload["hypothesis_id"] == "H-2026-001-v1"
        assert payload["kill_criteria"]


def _evidence(**overrides: object) -> VerificationEvidence:
    values: dict[str, object] = {
        "reference_source": "broker export 2026-01",
        "reference_url": None,
        "compared_bars": 4536,
        "tolerance_price": 0.05,
        "max_abs_difference": 0.02,
        "checked_by": "operator",
    }
    values.update(overrides)
    return VerificationEvidence(**values)  # type: ignore[arg-type]


class TestProvenance:
    def test_imported_is_not_verified(self) -> None:
        assert not IMPORTED.is_verified
        with pytest.raises(ValidationError, match="requires a verified dataset"):
            require_verified(IMPORTED, operation="promotion review")

    def test_synthetic_is_never_verified(self) -> None:
        assert not SYNTHETIC.is_verified
        assert not SYNTHETIC.may_be_promoted

    def test_verified_requires_evidence(self) -> None:
        with pytest.raises(ValidationError, match="without independent evidence"):
            Provenance(origin="verified")

    def test_verified_rejects_failing_evidence(self) -> None:
        failing = _evidence(max_abs_difference=0.5)
        assert not failing.passed
        with pytest.raises(ValidationError, match="did not pass tolerance"):
            Provenance(origin="verified", evidence=failing)

    def test_evidence_on_an_unverified_origin_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="only valid for a 'verified'"):
            Provenance(origin="imported", evidence=_evidence())

    def test_promotion_records_the_evidence(self) -> None:
        promoted = promote(IMPORTED, _evidence())
        assert promoted.is_verified
        assert promoted.evidence is not None
        assert "broker export" in promoted.detail
        require_verified(promoted, operation="promotion review")

    def test_synthetic_cannot_be_promoted_even_with_evidence(self) -> None:
        # Matching our own generator against itself proves only that it is
        # deterministic; it says nothing about the market.
        with pytest.raises(ValidationError, match="cannot be promoted"):
            promote(SYNTHETIC, _evidence())

    def test_promotion_refuses_failing_evidence(self) -> None:
        with pytest.raises(ValidationError, match="exceeds tolerance"):
            promote(IMPORTED, _evidence(max_abs_difference=1.0))

    def test_promotion_is_idempotent(self) -> None:
        once = promote(IMPORTED, _evidence())
        assert promote(once, _evidence()) == once

    def test_evidence_requires_a_named_reference(self) -> None:
        with pytest.raises(ValidationError, match="named reference source"):
            _evidence(reference_source="  ")

    def test_evidence_requires_compared_bars(self) -> None:
        with pytest.raises(ValidationError, match="at least one compared bar"):
            _evidence(compared_bars=0)

    def test_serialisation_round_trips_the_verdict(self) -> None:
        payload = promote(IMPORTED, _evidence()).to_dict()
        assert payload["origin"] == "verified"
        assert payload["evidence"]["passed"] is True
        assert payload["evidence"]["checked_at"]
        datetime.fromisoformat(payload["evidence"]["checked_at"]).astimezone(UTC)
