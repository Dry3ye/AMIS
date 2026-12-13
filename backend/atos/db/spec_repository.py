"""Persistence for versioned dataset specs, run manifests/trades/sessions/reports."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from atos.db.connection import managed_connection
from atos.errors import NotFoundError


class SpecRepository:
    """Store and read the versioned spec attached to every imported dataset."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def save_spec(self, dataset_id: str, spec: dict[str, Any], validation: dict[str, Any]) -> None:
        with managed_connection(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO dataset_specs (dataset_id, spec_version, spec, validation, "
                "imported_at) VALUES (?, ?, ?, ?, datetime('now'))",
                (
                    dataset_id,
                    int(spec.get("spec_version", 1)),
                    json.dumps(spec, sort_keys=True),
                    json.dumps(validation, sort_keys=True),
                ),
            )

    def get_spec(self, dataset_id: str) -> dict[str, Any] | None:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            row = conn.execute(
                "SELECT * FROM dataset_specs WHERE dataset_id = ?", (dataset_id,)
            ).fetchone()
        if row is None:
            return None
        return {
            "dataset_id": row["dataset_id"],
            "spec_version": row["spec_version"],
            "spec": json.loads(row["spec"]),
            "validation": json.loads(row["validation"]),
            "imported_at": row["imported_at"],
        }


class ResearchRunRepository:
    """Run-scoped research artefacts: manifest, trades, sessions and report."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    # ---- manifest -------------------------------------------------------
    def save_manifest(self, run_id: str, config_hash: str, manifest: dict[str, Any]) -> None:
        with managed_connection(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO run_manifests (run_id, config_hash, manifest, created_at) "
                "VALUES (?, ?, ?, datetime('now'))",
                (run_id, config_hash, json.dumps(manifest, sort_keys=True)),
            )

    def get_manifest(self, run_id: str) -> dict[str, Any] | None:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            row = conn.execute("SELECT * FROM run_manifests WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return {
            "run_id": row["run_id"],
            "config_hash": row["config_hash"],
            "manifest": json.loads(row["manifest"]),
            "created_at": row["created_at"],
        }

    # ---- trades ---------------------------------------------------------
    def save_trades(
        self,
        run_id: str,
        trades: list[dict[str, Any]],
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        """Insert the trade ledger, optionally inside the caller's transaction.

        The connection parameter exists so a run can write trades, sessions and
        the report atomically: a failure between them must not leave a ledger for
        a run that never completed.
        """
        if connection is not None:
            self._save_trades(connection, run_id, trades)
            return
        with managed_connection(self.db_path) as conn:
            self._save_trades(conn, run_id, trades)

    def _save_trades(
        self, conn: sqlite3.Connection, run_id: str, trades: list[dict[str, Any]]
    ) -> None:
        conn.execute("DELETE FROM run_trades WHERE run_id = ?", (run_id,))
        for index, trade in enumerate(trades):
            conn.execute(
                "INSERT INTO run_trades (run_id, trade_index, instrument_id, model, side, "
                "session_name, session_date, signal_time, entry_time, exit_time, entry_price, "
                "exit_price, stop_price, target_price, quantity, multiplier, gross_pnl, "
                "spread_cost, slippage_cost, fees, net_pnl, planned_risk, realised_risk, "
                "net_r, exit_reason, flags, holding_bars, trade) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    index,
                    trade["instrument_id"],
                    trade["model"],
                    trade["side"],
                    trade["session_name"],
                    trade["session_date"],
                    trade["signal_time"],
                    trade["entry_time"],
                    trade["exit_time"],
                    trade["entry_price"],
                    trade["exit_price"],
                    trade["stop_price"],
                    trade.get("target_price"),
                    trade["quantity"],
                    trade["multiplier"],
                    trade["gross_pnl"],
                    trade["spread_cost"],
                    trade["slippage_cost"],
                    trade["fees"],
                    trade["net_pnl"],
                    trade["planned_risk"],
                    trade["realised_risk"],
                    trade.get("net_r"),
                    trade["exit_reason"],
                    json.dumps(trade.get("flags", [])),
                    trade["holding_bars"],
                    json.dumps(trade, sort_keys=True),
                ),
            )

    def list_trades(self, run_id: str) -> list[dict[str, Any]]:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            rows = conn.execute(
                "SELECT trade FROM run_trades WHERE run_id = ? ORDER BY trade_index", (run_id,)
            ).fetchall()
        return [json.loads(row["trade"]) for row in rows]

    # ---- sessions -------------------------------------------------------
    def save_sessions(
        self,
        run_id: str,
        sessions: list[dict[str, Any]],
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        if connection is not None:
            self._save_sessions(connection, run_id, sessions)
            return
        with managed_connection(self.db_path) as conn:
            self._save_sessions(conn, run_id, sessions)

    def _save_sessions(
        self, conn: sqlite3.Connection, run_id: str, sessions: list[dict[str, Any]]
    ) -> None:
        conn.execute("DELETE FROM run_sessions WHERE run_id = ?", (run_id,))
        for session in sessions:
            conn.execute(
                "INSERT INTO run_sessions (run_id, session_name, session_date, status, reason, "
                "trade_index) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    session["session_name"],
                    session["session_date"],
                    session["status"],
                    session.get("reason"),
                    session.get("trade_index"),
                ),
            )

    def list_sessions(self, run_id: str) -> list[dict[str, Any]]:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            rows = conn.execute(
                "SELECT * FROM run_sessions WHERE run_id = ? ORDER BY session_date, session_name",
                (run_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    # ---- report ---------------------------------------------------------
    def save_report(
        self,
        run_id: str,
        status: str,
        report: dict[str, Any],
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        if connection is not None:
            self._save_report(connection, run_id, status, report)
            return
        with managed_connection(self.db_path) as conn:
            self._save_report(conn, run_id, status, report)

    def _save_report(
        self,
        conn: sqlite3.Connection,
        run_id: str,
        status: str,
        report: dict[str, Any],
    ) -> None:
        conn.execute(
            "INSERT OR REPLACE INTO run_reports (run_id, status, report, created_at) "
            "VALUES (?, ?, ?, datetime('now'))",
            (run_id, status, json.dumps(report, sort_keys=True)),
        )

    def get_report(self, run_id: str) -> dict[str, Any] | None:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            row = conn.execute("SELECT * FROM run_reports WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return {
            "run_id": row["run_id"],
            "status": row["status"],
            "report": json.loads(row["report"]),
            "created_at": row["created_at"],
        }

    def require_run(self, run_id: str) -> None:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            row = conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Run not found: {run_id}")


__all__ = ["ResearchRunRepository", "SpecRepository"]
