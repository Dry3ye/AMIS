"""ATOS error taxonomy.

Domain and persistence layers raise these; the HTTP layer (``atos.api.errors``)
is the only place that knows about status codes. This keeps SQLite and the
kernel free of transport concerns.
"""

from __future__ import annotations


class AtosError(Exception):
    """Base class for expected, actionable ATOS failures."""

    code = "atos_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(AtosError):
    """The requested entity does not exist."""

    code = "not_found"


class ConflictError(AtosError):
    """The request conflicts with current state (e.g. duplicate id)."""

    code = "conflict"


class ValidationError(AtosError):
    """The request is well-formed but semantically invalid."""

    code = "validation_error"


class RunStateError(ConflictError):
    """The run is not in a state that permits the operation."""

    code = "run_state_error"


__all__ = [
    "AtosError",
    "NotFoundError",
    "ConflictError",
    "ValidationError",
    "RunStateError",
]
