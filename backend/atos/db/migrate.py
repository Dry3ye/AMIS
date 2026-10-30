"""SQLite schema migration runner per ADR-007.

Each migration script is applied atomically: the DDL and the ``schema_version``
row commit together, so a failure half-way through leaves the database clean and
the migration re-runnable.
"""

from __future__ import annotations

from pathlib import Path

from atos.db.connection import connect

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _migration_files() -> list[tuple[int, Path]]:
    scripts = []
    for script in sorted(MIGRATIONS_DIR.glob("*.sql")):
        version = int(script.stem.split("_")[0])
        scripts.append((version, script))
    return scripts


def migrate(db_path: Path | str) -> int:
    """Apply all pending numbered migrations in order. Returns the newest version."""
    scripts = _migration_files()
    if not scripts:
        raise RuntimeError(f"No database migration scripts found in {MIGRATIONS_DIR}")

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        applied = {row[0] for row in conn.execute("SELECT version FROM schema_version")}

        latest = 0
        for version, script in scripts:
            latest = max(latest, version)
            if version in applied:
                continue
            body = script.read_text(encoding="utf-8")
            conn.executescript(
                "BEGIN IMMEDIATE;\n"
                f"{body}\n"
                "INSERT INTO schema_version (version, applied_at) "
                f"VALUES ({version}, datetime('now'));\n"
                "COMMIT;\n"
            )
        return latest


__all__ = ["migrate", "MIGRATIONS_DIR"]
