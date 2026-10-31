"""Process-local, structured logging and request correlation.

Importing this module does not configure global logging. The API and CLI
entrypoints install an ATOS-only stderr handler unless the host has already
configured the ``atos`` logger.
"""

from __future__ import annotations

import json
import logging
import math
import sys
import threading
from contextvars import ContextVar
from datetime import UTC, datetime

# Context is copied into Starlette/AnyIO worker threads for synchronous routes.
request_id_context: ContextVar[str | None] = ContextVar("atos_request_id", default=None)

# Explicitly whitelist operational metadata, rather than serializing all
# LogRecord extras (which might include request payloads or credentials).
_FIELDS = (
    "method",
    "route",
    "status_code",
    "duration_ms",
    "command",
    "exit_code",
    "error_type",
    "run_id",
    "version",
)
_LOCK = threading.Lock()


def get_request_id() -> str | None:
    """Return the current request's server-generated ID, if there is one."""
    return request_id_context.get()


class JsonFormatter(logging.Formatter):
    """Format a single ATOS log record as a JSON object without tracebacks."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=UTC)
        result: dict[str, object] = {
            "timestamp": timestamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        request_id = get_request_id()
        if request_id is not None:
            result["request_id"] = request_id
        for name in _FIELDS:
            value = getattr(record, name, None)
            if isinstance(value, float) and not math.isfinite(value):
                continue
            if value is not None and isinstance(value, (str, int, float, bool)):
                result[name] = value
        return json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


class _CurrentStderr:
    """Resolve stderr at emit time, including under test/host redirection."""

    def write(self, message: str) -> int:
        return sys.stderr.write(message)

    def flush(self) -> None:
        sys.stderr.flush()


class _JsonHandler(logging.StreamHandler[_CurrentStderr]):
    def __init__(self) -> None:
        super().__init__(_CurrentStderr())
        self.setFormatter(JsonFormatter())


def configure_logging(level: str = "INFO") -> None:
    """Configure only ATOS logs, once, without modifying the root logger.

    A host-provided handler on the ``atos`` logger is respected. Repeated calls
    update the package logger's level without installing duplicates.
    """
    logger = logging.getLogger("atos")
    with _LOCK:
        if any(isinstance(handler, _JsonHandler) for handler in logger.handlers):
            logger.setLevel(level)
            return
        if logger.handlers:
            return
        logger.setLevel(level)
        logger.addHandler(_JsonHandler())
        logger.propagate = False
