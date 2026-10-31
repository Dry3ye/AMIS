"""Central error mapping: domain errors become RFC 9457 problem responses.

Without this module every expected failure — a duplicate dataset id, a bad
strategy config, a missing run — surfaces as an opaque HTTP 500.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from atos.errors import AtosError, ConflictError, NotFoundError, RunStateError, ValidationError

logger = logging.getLogger(__name__)

_STATUS_BY_ERROR: tuple[tuple[type[AtosError], int], ...] = (
    (NotFoundError, status.HTTP_404_NOT_FOUND),
    (RunStateError, status.HTTP_409_CONFLICT),
    (ConflictError, status.HTTP_409_CONFLICT),
    (ValidationError, 422),
)


def _problem(status_code: int, title: str, detail: str, instance: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "type": "about:blank",
            "title": title,
            "status": status_code,
            "detail": detail,
            "instance": instance,
        },
        media_type="application/problem+json",
    )


def _status_for(exc: AtosError) -> int:
    for error_type, status_code in _STATUS_BY_ERROR:
        if isinstance(exc, error_type):
            return status_code
    return status.HTTP_400_BAD_REQUEST


def install_error_handlers(app: FastAPI) -> None:
    """Register problem-detail handlers on the application."""

    @app.exception_handler(AtosError)
    async def _handle_atos_error(request: Request, exc: AtosError) -> JSONResponse:
        return _problem(_status_for(exc), exc.code, exc.message, request.url.path)

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Exception text and tracebacks can contain paths, SQL, or user data.
        # Keep application diagnostics correlated but limited to the error type.
        logger.error("http.unhandled_error", extra={"error_type": type(exc).__name__})
        return _problem(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "An unexpected error occurred.",
            request.url.path,
        )


__all__ = ["install_error_handlers"]
