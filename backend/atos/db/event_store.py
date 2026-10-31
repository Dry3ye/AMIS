"""Append-only canonical event store (ADR-006, ADR-007)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from atos.db.connection import connect
from atos.events.base import DomainEvent


class EventStore:
    """Event-sourcing repository backed by the SQLite event_log table.

    A single connection is reused for the lifetime of the store: backtests append
    one event per pipeline step, and re-opening the database for each append
    dominated run time. Call ``close()`` when the run finishes, or use the store
    as a context manager. A store and its connection belong to the thread that
    first uses them; do not share one across threads.
    """

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self._conn: sqlite3.Connection | None = None

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            conn = connect(self.db_path, row_factory=sqlite3.Row)
            self._conn = conn
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> EventStore:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def append(self, event: DomainEvent, run_id: str | None = None) -> int:
        """Append an event (optionally scoped to a run) and return its global seq."""
        payload = json.dumps(event.model_dump(mode="json"))
        conn = self._connect()
        # BEGIN IMMEDIATE serialises the MAX(seq)+1 read/modify/write so two
        # writers can never allocate the same ordering position.
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                """
                INSERT INTO event_log (event_id, event_type, occurred_at,
                                       aggregate_id, version, payload, seq, run_id)
                VALUES (?, ?, ?, ?, ?, ?, COALESCE((SELECT MAX(seq) FROM event_log), 0) + 1, ?)
                """,
                (
                    event.event_id,
                    event.event_type,
                    event.occurred_at.isoformat(),
                    event.aggregate_id,
                    event.version,
                    payload,
                    run_id,
                ),
            )
            row = conn.execute(
                "SELECT seq FROM event_log WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return int(row["seq"])

    def events_by_aggregate(self, aggregate_id: str) -> list[DomainEvent]:
        """Return all events for an aggregate in occurrence order."""
        rows = (
            self._connect()
            .execute(
                "SELECT payload FROM event_log WHERE aggregate_id = ? ORDER BY seq",
                (aggregate_id,),
            )
            .fetchall()
        )
        return [DomainEvent.model_validate(json.loads(r["payload"])) for r in rows]

    def events_by_run(self, run_id: str) -> list[DomainEvent]:
        """Return the ordered event stream for a single run."""
        rows = (
            self._connect()
            .execute(
                "SELECT payload FROM event_log WHERE run_id = ? ORDER BY seq",
                (run_id,),
            )
            .fetchall()
        )
        return [DomainEvent.model_validate(json.loads(r["payload"])) for r in rows]

    def replay(self) -> list[DomainEvent]:
        """Return the full ordered event stream for deterministic replay."""
        rows = self._connect().execute("SELECT payload FROM event_log ORDER BY seq").fetchall()
        return [DomainEvent.model_validate(json.loads(r["payload"])) for r in rows]

    def count(self) -> int:
        row = self._connect().execute("SELECT COUNT(*) AS n FROM event_log").fetchone()
        return int(row["n"])
