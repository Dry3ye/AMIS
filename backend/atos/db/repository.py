"""Run tracking and dataset registry (Phase 4)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_run_id() -> str:
    return f"run.{uuid4().hex[:12]}"


def _row_factory(cursor: sqlite3.Cursor, row: tuple) -> dict:
    d = dict(zip([c[0] for c in cursor.description], row))
    if d.get("metadata") is not None:
        d["metadata"] = json.loads(d["metadata"])
    return d


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = _row_factory
    return conn


class DatasetRepository:
    """Registry of market datasets (metadata only this phase)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def register(self, dataset_id: str, symbol: str, timeframe: str, source: str,
                 rows: int = 0, first_ts: str | None = None, last_ts: str | None = None,
                 checksum: str | None = None) -> dict:
        with _connect(self.db_path) as conn:
            try:
                conn.execute(
                    "INSERT INTO datasets (dataset_id, symbol, timeframe, source, rows, first_ts, last_ts, checksum) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (dataset_id, symbol, timeframe, source, rows, first_ts, last_ts, checksum),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Dataset '{dataset_id}' already exists") from exc
            row = conn.execute("SELECT * FROM datasets WHERE dataset_id = ?", (dataset_id,)).fetchone()
        return dict(row)

    def get(self, dataset_id: str) -> dict | None:
        with _connect(self.db_path) as conn:
            row = conn.execute("SELECT * FROM datasets WHERE dataset_id = ?", (dataset_id,)).fetchone()
        return dict(row) if row else None

    def list(self) -> list[dict]:
        with _connect(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM datasets ORDER BY registered_at").fetchall()
        return [dict(r) for r in rows]


class RunRepository:
    """Lifecycle tracking for backtest/replay/live runs."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def start(self, run_type: str, strategy: str, hypothesis_id: str | None = None,
              dataset_id: str | None = None, metadata: dict | None = None,
              run_id: str | None = None) -> dict:
        rid = run_id or _new_run_id()
        with _connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO runs (run_id, run_type, strategy, hypothesis_id, dataset_id, started_at, metadata) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (rid, run_type, strategy, hypothesis_id, dataset_id, _now_iso(), json.dumps(metadata or {})),
            )
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (rid,)).fetchone()
        return dict(row)

    def finish(self, run_id: str, metadata: dict | None = None) -> dict:
        with _connect(self.db_path) as conn:
            existing = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if existing is None:
                raise ValueError(f"Run '{run_id}' does not exist")
            if existing["status"] != "running":
                raise ValueError(f"Run '{run_id}' is not in 'running' state")
            merged = existing["metadata"]
            if metadata:
                merged.update(metadata)
            conn.execute(
                "UPDATE runs SET status = 'completed', finished_at = ?, metadata = ? WHERE run_id = ?",
                (_now_iso(), json.dumps(merged), run_id),
            )
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return dict(row)

    def fail(self, run_id: str, reason: str) -> dict:
        with _connect(self.db_path) as conn:
            existing = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if existing is None:
                raise ValueError(f"Run '{run_id}' does not exist")
            merged = existing["metadata"]
            merged["failure_reason"] = reason
            conn.execute(
                "UPDATE runs SET status = 'failed', finished_at = ?, metadata = ? WHERE run_id = ?",
                (_now_iso(), json.dumps(merged), run_id),
            )
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return dict(row)

    def get(self, run_id: str) -> dict | None:
        with _connect(self.db_path) as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return dict(row) if row else None

    def list(self, run_type: str | None = None) -> list[dict]:
        with _connect(self.db_path) as conn:
            if run_type:
                rows = conn.execute("SELECT * FROM runs WHERE run_type = ? ORDER BY started_at DESC", (run_type,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM runs ORDER BY started_at DESC").fetchall()
        return [dict(r) for r in rows]