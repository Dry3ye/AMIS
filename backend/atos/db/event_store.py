"""Append-only canonical event store (ADR-006, ADR-007)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from atos.events.base import DomainEvent


class EventStore:
    """Event-sourcing repository backed by the SQLite event_log table."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def append(self, event: DomainEvent, run_id: str | None = None) -> int:
        """Append an event (optionally scoped to a run) and return its global seq."""
        payload = json.dumps(event.model_dump(mode="json"))
        with self._connect() as conn:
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
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM event_log WHERE aggregate_id = ? ORDER BY seq",
                (aggregate_id,),
            ).fetchall()
        return [DomainEvent.model_validate(json.loads(r["payload"])) for r in rows]

    def events_by_run(self, run_id: str) -> list[DomainEvent]:
        """Return the ordered event stream for a single run."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM event_log WHERE run_id = ? ORDER BY seq",
                (run_id,),
            ).fetchall()
        return [DomainEvent.model_validate(json.loads(r["payload"])) for r in rows]

    def replay(self) -> list[DomainEvent]:
        """Return the full ordered event stream for deterministic replay."""
        with self._connect() as conn:
            rows = conn.execute("SELECT payload FROM event_log ORDER BY seq").fetchall()
        return [DomainEvent.model_validate(json.loads(r["payload"])) for r in rows]

    def count(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM event_log").fetchone()
        return int(row["n"])