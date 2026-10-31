"""Non-mutating readiness checks for the core database and optional LM Studio.

A healthy core does not require an AI server. The checks do not migrate or
create a database and never invoke an LLM completion.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Literal

import httpx

from atos.config import Settings
from atos.db.migrate import migration_versions

_REQUIRED_TABLES = frozenset(
    {"schema_version", "event_log", "datasets", "runs", "journal_entries", "documents"}
)
_MAX_LM_RESPONSE_BYTES = 1_048_576


@dataclass(frozen=True)
class DatabaseHealth:
    status: Literal["ready", "unavailable"]


@dataclass(frozen=True)
class MigrationHealth:
    status: Literal["ready", "pending", "incompatible", "incomplete", "unavailable"]
    expected: tuple[int, ...] = ()
    applied: tuple[int, ...] = ()
    pending: tuple[int, ...] = ()
    unexpected: tuple[int, ...] = ()
    missing_tables: tuple[str, ...] = ()


@dataclass(frozen=True)
class LMStudioHealth:
    status: Literal["ready", "unavailable", "no_models", "model_not_loaded", "invalid_response"]
    model: str
    required: bool = False


@dataclass(frozen=True)
class HealthReport:
    database: DatabaseHealth
    migrations: MigrationHealth
    lm_studio: LMStudioHealth

    @property
    def core_ready(self) -> bool:
        return self.database.status == "ready" and self.migrations.status == "ready"


def check_database(db_path: Path) -> tuple[DatabaseHealth, MigrationHealth]:
    """Inspect an existing database and briefly test its write lock without writes."""
    try:
        expected = tuple(sorted(migration_versions()))
    except (OSError, ValueError, RuntimeError):
        expected = ()

    try:
        path = db_path.resolve()
        # SQLite may successfully acquire a WAL lock even when the main DB or
        # its directory is read-only. Check permissions as well as the lock;
        # this is advisory, not a guarantee that a future write will succeed.
        if not os.access(path, os.W_OK) or not os.access(path.parent, os.W_OK | os.X_OK):
            return DatabaseHealth("unavailable"), MigrationHealth("unavailable", expected=expected)
        for suffix in ("-wal", "-shm"):
            sidecar = Path(f"{path}{suffix}")
            if sidecar.exists() and not os.access(sidecar, os.W_OK):
                return DatabaseHealth("unavailable"), MigrationHealth(
                    "unavailable", expected=expected
                )

        # ``mode=rw`` refuses to create a missing DB; the URI also preserves
        # special characters in paths on Windows and Unix. BEGIN IMMEDIATE
        # probes whether a writer lock is obtainable, then rolls back without
        # modifying application data.
        uri = f"{path.as_uri()}?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.5)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("SELECT 1").fetchone()
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            versions = (
                tuple(row[0] for row in conn.execute("SELECT version FROM schema_version"))
                if "schema_version" in tables
                else ()
            )
            if any(not isinstance(version, int) for version in versions):
                raise sqlite3.DatabaseError("Invalid migration version")
            applied = tuple(sorted(versions))
            conn.rollback()
    except (sqlite3.Error, OSError, ValueError, RuntimeError):
        return DatabaseHealth("unavailable"), MigrationHealth("unavailable", expected=expected)

    missing_tables = tuple(sorted(_REQUIRED_TABLES - tables))
    # When the package's migration list is unavailable, we cannot know which
    # database versions are pending or unexpected.
    pending = tuple(sorted(set(expected) - set(applied))) if expected else ()
    unexpected = tuple(sorted(set(applied) - set(expected))) if expected else ()
    if not expected:
        migration_status: Literal[
            "ready", "pending", "incompatible", "incomplete", "unavailable"
        ] = "unavailable"
    elif (
        unexpected
        or len(applied) != len(set(applied))
        or set(applied) != set(expected[: len(applied)])
    ):
        migration_status = "incompatible"
    elif pending:
        migration_status = "pending"
    elif missing_tables:
        migration_status = "incomplete"
    else:
        migration_status = "ready"
    return DatabaseHealth("ready"), MigrationHealth(
        status=migration_status,
        expected=expected,
        applied=applied,
        pending=pending,
        unexpected=unexpected,
        missing_tables=missing_tables,
    )


def check_lm_studio(
    settings: Settings, *, transport: httpx.BaseTransport | None = None
) -> LMStudioHealth:
    """Check the configured model via GET /models with a bounded timeout."""
    model = settings.lm_model
    deadline = monotonic() + settings.lm_health_timeout
    try:
        with (
            httpx.Client(
                base_url=f"{str(settings.lm_base_url).rstrip('/')}/",
                timeout=settings.lm_health_timeout,
                transport=transport,
                trust_env=False,
            ) as client,
            client.stream("GET", "models", headers={"Accept-Encoding": "identity"}) as response,
        ):
            response.raise_for_status()
            # Request identity encoding and reject compressed responses instead
            # of risking unbounded decompression while checking a status.
            if response.headers.get("content-encoding", "identity").lower() not in ("", "identity"):
                return LMStudioHealth("invalid_response", model)
            body = bytearray()
            for chunk in response.iter_bytes():
                # httpx's read timeout is per operation; also stop a peer that
                # continuously trickles data just within that timeout.
                if monotonic() > deadline:
                    return LMStudioHealth("unavailable", model)
                if len(body) + len(chunk) > _MAX_LM_RESPONSE_BYTES:
                    return LMStudioHealth("invalid_response", model)
                body.extend(chunk)
    except httpx.HTTPError:
        return LMStudioHealth("unavailable", model)

    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return LMStudioHealth("invalid_response", model)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return LMStudioHealth("invalid_response", model)
    entries = payload["data"]
    if any(not isinstance(item, dict) or not isinstance(item.get("id"), str) for item in entries):
        return LMStudioHealth("invalid_response", model)
    models = {item["id"] for item in entries}
    if not models:
        return LMStudioHealth("no_models", model)
    if model not in models:
        return LMStudioHealth("model_not_loaded", model)
    return LMStudioHealth("ready", model)


def check_health(settings: Settings) -> HealthReport:
    """Collect core readiness plus the optional AI component's status."""
    database, migrations = check_database(settings.db_path)
    return HealthReport(database, migrations, check_lm_studio(settings))
