"""Hypothesis domain entity per Hypothesis-First research protocol."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from uuid import uuid4


class HypothesisStatus(str, Enum):
    DRAFT = "draft"
    FORMULATED = "formulated"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    DEPRECATED = "deprecated"


@dataclass(frozen=True)
class Hypothesis:
    """A falsifiable research hypothesis tied to strategy Intents."""

    title: str
    description: str = ""
    status: HypothesisStatus = HypothesisStatus.DRAFT
    version: int = 1
    hypothesis_id: str = field(default_factory=lambda: f"hyp.{uuid4().hex[:8]}")
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.title:
            raise ValueError("title is required")

    def advance(self, status: HypothesisStatus) -> Hypothesis:
        """Produce a new version of the hypothesis with a new status."""
        return Hypothesis(
            hypothesis_id=self.hypothesis_id,
            title=self.title,
            description=self.description,
            status=status,
            version=self.version + 1,
            metadata={**self.metadata, "previous_status": self.status.value},
        )
