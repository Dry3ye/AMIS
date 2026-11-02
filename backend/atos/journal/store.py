"""ATOS Journal domain — auto-journaling from completed runs (Phase 10).

Schema lives in ``db/migrations/003_journal_and_rag.sql`` (ADR-007). The FTS5
index is created here, at runtime, because FTS5 is an optional SQLite module:
`search()` degrades to LIKE when it is unavailable.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4

from atos.db.connection import managed_connection
from atos.db.migrate import migrate

_JSON_COLUMNS = ("ai_review", "ai_summary", "tags")


class JournalEntryType(str, Enum):
    TRADE_REVIEW = "trade_review"
    HYPOTHESIS_CRITIQUE = "hypothesis_critique"
    REGIME_ASSESSMENT = "regime_assessment"
    PARAMETER_SENSITIVITY = "parameter_sensitivity"
    RUN_SUMMARY = "run_summary"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class TradeJournalEntry:
    """A single trade review journal entry."""

    entry_id: str = field(default_factory=lambda: f"jrn.{uuid4().hex[:8]}")
    run_id: str = ""
    hypothesis_id: str = ""
    strategy: str = ""
    symbol: str = ""
    side: str = ""  # "buy" | "sell"
    entry_price: float = 0.0
    exit_price: float = 0.0
    quantity: float = 0.0
    pnl: float = 0.0
    entry_time: str = ""
    exit_time: str = ""
    rationale: str = ""
    ai_review: dict[str, Any] | None = None
    created_at: str = field(default_factory=_now_iso)
    tags: list[str] = field(default_factory=list)

    @property
    def entry_type(self) -> JournalEntryType:
        return JournalEntryType.TRADE_REVIEW


@dataclass(frozen=True)
class RunJournalEntry:
    """A run-level journal summary."""

    entry_id: str = field(default_factory=lambda: f"jrn.{uuid4().hex[:8]}")
    run_id: str = ""
    strategy: str = ""
    run_type: str = ""
    status: str = ""
    started_at: str = ""
    finished_at: str = ""
    total_trades: int = 0
    total_pnl: float = 0.0
    expectancy: float = 0.0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    sharpe: float = 0.0
    max_drawdown: float = 0.0
    turnover: float = 0.0
    ai_summary: dict[str, Any] | None = None
    created_at: str = field(default_factory=_now_iso)
    tags: list[str] = field(default_factory=list)

    @property
    def entry_type(self) -> JournalEntryType:
        return JournalEntryType.RUN_SUMMARY


def _decode_row(row: Any) -> dict[str, Any]:
    """Decode the JSON-bearing columns of one journal row."""
    data = dict(row)
    for column in _JSON_COLUMNS:
        if data.get(column):
            data[column] = json.loads(data[column])
    return data


class JournalStore:
    """SQLite-backed journal store with full-text search."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        migrate(self.db_path)
        self._ensure_fts()

    def _ensure_fts(self) -> None:
        """Create the FTS5 index and its sync trigger if the module exists."""
        with managed_connection(self.db_path) as conn:
            try:
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS journal_fts USING fts5(
                        entry_id, run_id, hypothesis_id, strategy, symbol,
                        rationale, ai_review, ai_summary,
                        content='journal_entries', content_rowid='rowid'
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS journal_ai AFTER INSERT ON journal_entries BEGIN
                        INSERT INTO journal_fts (rowid, entry_id, run_id, hypothesis_id, strategy,
                                                 symbol, rationale, ai_review, ai_summary)
                        VALUES (new.rowid, new.entry_id, new.run_id, new.hypothesis_id,
                                new.strategy, new.symbol, new.rationale, new.ai_review,
                                new.ai_summary);
                    END
                    """
                )
                conn.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS journal_ad AFTER DELETE ON journal_entries BEGIN
                        INSERT INTO journal_fts (journal_fts, rowid, entry_id, run_id,
                                                 hypothesis_id, strategy, symbol, rationale,
                                                 ai_review, ai_summary)
                        VALUES ('delete', old.rowid, old.entry_id, old.run_id,
                                old.hypothesis_id, old.strategy, old.symbol, old.rationale,
                                old.ai_review, old.ai_summary);
                    END
                    """
                )
            except Exception:
                # FTS5 unavailable in this SQLite build; search() falls back to LIKE.
                pass

    @staticmethod
    def _insert_trade(conn: sqlite3.Connection, entry: TradeJournalEntry) -> None:
        conn.execute(
            """
            INSERT INTO journal_entries (
                entry_id, entry_type, run_id, hypothesis_id, strategy, symbol, side,
                entry_price, exit_price, quantity, pnl, entry_time, exit_time,
                rationale, ai_review, tags, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.entry_id,
                entry.entry_type.value,
                entry.run_id,
                entry.hypothesis_id,
                entry.strategy,
                entry.symbol,
                entry.side,
                entry.entry_price,
                entry.exit_price,
                entry.quantity,
                entry.pnl,
                entry.entry_time,
                entry.exit_time,
                entry.rationale,
                json.dumps(entry.ai_review) if entry.ai_review else None,
                json.dumps(entry.tags),
                entry.created_at,
            ),
        )

    @staticmethod
    def _insert_run(conn: sqlite3.Connection, entry: RunJournalEntry) -> None:
        conn.execute(
            """
            INSERT INTO journal_entries (
                entry_id, entry_type, run_id, strategy, run_type, status,
                started_at, finished_at, total_trades, total_pnl, expectancy,
                win_rate, profit_factor, sharpe, max_drawdown, turnover,
                ai_summary, tags, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.entry_id,
                entry.entry_type.value,
                entry.run_id,
                entry.strategy,
                entry.run_type,
                entry.status,
                entry.started_at,
                entry.finished_at,
                entry.total_trades,
                entry.total_pnl,
                entry.expectancy,
                entry.win_rate,
                entry.profit_factor,
                entry.sharpe,
                entry.max_drawdown,
                entry.turnover,
                json.dumps(entry.ai_summary) if entry.ai_summary else None,
                json.dumps(entry.tags),
                entry.created_at,
            ),
        )

    def add_trade(self, entry: TradeJournalEntry) -> None:
        with managed_connection(self.db_path) as conn:
            self._insert_trade(conn, entry)

    def add_run(self, entry: RunJournalEntry) -> None:
        with managed_connection(self.db_path) as conn:
            self._insert_run(conn, entry)

    def replace_for_run(
        self,
        run_id: str,
        trades: Iterable[TradeJournalEntry],
        run_entry: RunJournalEntry | None = None,
    ) -> None:
        """Atomically replace all journal entries for a run (idempotent generation)."""
        with managed_connection(self.db_path) as conn:
            conn.execute("DELETE FROM journal_entries WHERE run_id = ?", (run_id,))
            for trade in trades:
                self._insert_trade(conn, trade)
            if run_entry is not None:
                self._insert_run(conn, run_entry)

    def delete_by_run(self, run_id: str) -> int:
        with managed_connection(self.db_path) as conn:
            cur = conn.execute("DELETE FROM journal_entries WHERE run_id = ?", (run_id,))
            return cur.rowcount

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_decode_row(row) for row in rows]

    def _query_like(self, query: str, limit: int) -> list[dict[str, Any]]:
        pattern = f"%{query}%"
        return self._query(
            """
            SELECT * FROM journal_entries
            WHERE rationale LIKE ? OR hypothesis_id LIKE ?
               OR strategy LIKE ? OR symbol LIKE ?
            ORDER BY created_at DESC LIMIT ?
            """,
            (pattern, pattern, pattern, pattern, limit),
        )

    def get_by_run(self, run_id: str) -> list[dict[str, Any]]:
        return self._query(
            "SELECT * FROM journal_entries WHERE run_id = ? ORDER BY created_at",
            (run_id,),
        )

    def get_by_hypothesis(self, hypothesis_id: str) -> list[dict[str, Any]]:
        return self._query(
            "SELECT * FROM journal_entries WHERE hypothesis_id = ? ORDER BY created_at DESC",
            (hypothesis_id,),
        )

    def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """FTS5 search with a LIKE fallback when FTS5 is unavailable."""
        try:
            return self._query(
                """
                SELECT je.* FROM journal_entries je
                JOIN journal_fts ft ON je.rowid = ft.rowid
                WHERE journal_fts MATCH ?
                ORDER BY bm25(ft) LIMIT ?
                """,
                (query, limit),
            )
        except Exception:
            return self._query_like(query, limit)

    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._query(
            "SELECT * FROM journal_entries ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )


def build_trade_entries_from_fills(
    run_id: str,
    hypothesis_id: str,
    strategy: str,
    fills: list[tuple[str, str, str, float, float]],
    rationale: str = "",
) -> list[TradeJournalEntry]:
    """Convert enriched fills into trade journal entries.

    Fills format: (plan_id, symbol, side, price, quantity)
    """
    from atos.research.metrics import pair_fills

    entries = []
    for trade in pair_fills(fills):
        entries.append(
            TradeJournalEntry(
                run_id=run_id,
                hypothesis_id=hypothesis_id,
                strategy=strategy,
                symbol=trade.symbol,
                side=trade.entry_side,
                entry_price=trade.entry_price,
                exit_price=trade.exit_price,
                quantity=trade.quantity,
                pnl=trade.pnl,
                entry_time="",  # bar timestamps are not carried on fills yet
                exit_time="",
                rationale=rationale,
            )
        )
    return entries


def build_run_entry_from_metrics(
    run_id: str,
    strategy: str,
    run_type: str,
    status: str,
    started_at: str,
    finished_at: str,
    metrics: Any,
) -> RunJournalEntry:
    """Create a run journal entry from metrics."""
    return RunJournalEntry(
        run_id=run_id,
        strategy=strategy,
        run_type=run_type,
        status=status,
        started_at=started_at,
        finished_at=finished_at,
        total_trades=metrics.trade_count,
        total_pnl=metrics.total_pnl,
        expectancy=metrics.expectancy,
        win_rate=metrics.win_rate,
        profit_factor=metrics.profit_factor,
        sharpe=metrics.sharpe,
        max_drawdown=metrics.max_drawdown,
        turnover=metrics.turnover,
    )
