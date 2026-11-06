"""Non-mutating readiness checks for the core database and schema."""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from atos.config import Settings
from atos.db.migrate import migration_versions

_REQUIRED_TABLES = frozenset(
    {
        "schema_version",
        "event_log",
        "datasets",
        "runs",
        "journal_entries",
        "documents",
        "market_bars",
    }
)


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
class HealthReport:
    database: DatabaseHealth
    migrations: MigrationHealth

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


def check_health(settings: Settings) -> HealthReport:
    """Collect core database and migration readiness."""
    database, migrations = check_database(settings.db_path)
    return HealthReport(database, migrations)
