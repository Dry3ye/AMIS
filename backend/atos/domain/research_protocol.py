"""Protocol-compliant hypothesis records (ADR-005 §1–§2).

``domain/hypothesis.py`` already models a status-tracked entity. ADR-005 asks
for something stricter and more specific: a *pre-registered* record with a
claim, a mechanism, an exact signal, a metric, a versioned cost model, kill
criteria and a regime clause, tagged with the evidence phase it belongs to.

The point of the extra fields is that they can be checked. A hypothesis without
kill criteria cannot be falsified; one without a cost model cannot be promoted;
a ``confirm`` record is a one-shot out-of-sample test. Those are enforced here
rather than trusted to review.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from atos.errors import ValidationError

PHASES = ("explore", "confirm")
_HYPOTHESIS_ID = re.compile(r"^H-\d{4}-\d{3}-v\d+$")


@dataclass(frozen=True)
class HypothesisRecord:
    """A pre-registered, falsifiable research claim.

    ``hypothesis_id`` encodes the year, a sequence number and a version
    (``H-2026-001-v1``). Changing any material field requires a new version,
    because the trial ledger and the confirmation seal key off the id.
    """

    hypothesis_id: str
    claim: str
    mechanism: str
    scope: str
    signal: str
    metric: str
    cost_model: str
    kill_criteria: tuple[str, ...]
    regime_assumptions: str
    phase: str = "explore"
    instrument_ids: tuple[str, ...] = ()
    notes: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not _HYPOTHESIS_ID.match(self.hypothesis_id):
            raise ValidationError(
                f"hypothesis id '{self.hypothesis_id}' must look like H-2026-001-v1"
            )
        for name in ("claim", "mechanism", "scope", "signal", "metric", "cost_model"):
            if not str(getattr(self, name)).strip():
                raise ValidationError(f"hypothesis '{self.hypothesis_id}' requires {name}")
        if self.phase not in PHASES:
            raise ValidationError(f"phase must be one of {', '.join(PHASES)}")
        if not self.kill_criteria:
            # ADR-005 compliance: "A 'strategy' produced without a hypothesis
            # note fails review." A note that cannot be falsified is worse than
            # none, because it looks complete.
            raise ValidationError(
                f"hypothesis '{self.hypothesis_id}' requires at least one kill criterion"
            )
        if not self.regime_assumptions.strip():
            raise ValidationError(
                f"hypothesis '{self.hypothesis_id}' requires regime assumptions (ADR-005 §5)"
            )

    @property
    def base_id(self) -> str:
        """Id without the version suffix, used to group versions."""
        return self.hypothesis_id.rsplit("-v", 1)[0]

    @property
    def version(self) -> int:
        return int(self.hypothesis_id.rsplit("-v", 1)[1])

    def to_dict(self) -> dict[str, Any]:
        return {
            "hypothesis_id": self.hypothesis_id,
            "claim": self.claim,
            "mechanism": self.mechanism,
            "scope": self.scope,
            "signal": self.signal,
            "metric": self.metric,
            "cost_model": self.cost_model,
            "kill_criteria": list(self.kill_criteria),
            "regime_assumptions": self.regime_assumptions,
            "phase": self.phase,
            "instrument_ids": list(self.instrument_ids),
            "notes": self.notes,
            "metadata": dict(self.metadata),
        }


def validate_phase_transition(previous: HypothesisRecord, next_record: HypothesisRecord) -> None:
    """Refuse a version bump that changes phase or identity silently.

    A new hypothesis version may refine thresholds; it may not switch an
    exploration result into a confirmation after seeing the holdout. That is
    exactly the leak ADR-005 §2 exists to prevent, so the phase is the one field
    that must not move once data has been seen: a confirm-phase test needs a
    *new* hypothesis id, not a version bump.
    """
    if previous.base_id != next_record.base_id:
        raise ValidationError("phase transitions must stay within one hypothesis id")
    if previous.phase != next_record.phase:
        raise ValidationError(
            "a hypothesis version may not change phase; register a new hypothesis id "
            "for a confirmation"
        )
    if next_record.version <= previous.version:
        raise ValidationError("a hypothesis version must increase")
