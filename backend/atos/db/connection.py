"""Single SQLite connection factory (ADR-007).

Every repository, store and index must obtain connections here so that the
pragmas promised by ADR-007 — WAL, foreign keys, busy timeout — actually apply
to *business* traffic and not only to the migration runner.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

RowFactory = type[sqlite3.Row] | object


def connect(
    db_path: Path | str,
    *,
    row_factory: RowFactory | None = None,
) -> sqlite3.Connection:
    """Open a connection with ATOS pragmas; the caller owns and must close it.

    For a transaction-scoped operation, prefer :func:`managed_connection`.
    """
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA synchronous = NORMAL")
        if row_factory is not None:
            conn.row_factory = row_factory  # type: ignore[assignment]
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def managed_connection(
    db_path: Path | str,
    *,
    row_factory: RowFactory | None = None,
) -> Iterator[sqlite3.Connection]:
    """Use SQLite's transaction context, then always close the connection.

    Each use opens an independent, thread-confined connection; this is not a
    pool. Long-lived callers can instead own and close a connection from
    :func:`connect` for the duration of their scope.
    """
    with closing(connect(db_path, row_factory=row_factory)) as conn, conn:
        yield conn


__all__ = ["connect", "managed_connection"]
