"""Single SQLite connection factory (ADR-007).

Every repository, store and index must obtain connections here so that the
pragmas promised by ADR-007 — WAL, foreign keys, busy timeout — actually apply
to *business* traffic and not only to the migration runner.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

RowFactory = type[sqlite3.Row] | object


def connect(
    db_path: Path | str,
    *,
    row_factory: RowFactory | None = None,
) -> sqlite3.Connection:
    """Open a connection with the ATOS pragmas applied."""
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA synchronous = NORMAL")
    if row_factory is not None:
        conn.row_factory = row_factory  # type: ignore[assignment]
    return conn


__all__ = ["connect"]
