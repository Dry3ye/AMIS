"""ATOS Journal domain — auto-journaling from completed runs (Phase 10)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4


class JournalEntryType(str, Enum):
    TRADE_REVIEW = "trade_review"
    HYPOTHESIS_CRITIQUE = "hypothesis_critique"
    REGIME_ASSESSMENT = "regime_assessment"
    PARAMETER_SENSITIVITY = "parameter_sensitivity"
    RUN_SUMMARY = "run_summary"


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
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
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
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    tags: list[str] = field(default_factory=list)

    @property
    def entry_type(self) -> JournalEntryType:
        return JournalEntryType.RUN_SUMMARY


from datetime import timezone


class JournalStore:
    """SQLite-backed journal store with full-text search."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        import sqlite3

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS journal_entries (
                    entry_id TEXT PRIMARY KEY,
                    entry_type TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    hypothesis_id TEXT,
                    strategy TEXT,
                    symbol TEXT,
                    side TEXT,
                    entry_price REAL,
                    exit_price REAL,
                    quantity REAL,
                    pnl REAL,
                    entry_time TEXT,
                    exit_time TEXT,
                    rationale TEXT,
                    ai_review TEXT,
                    run_type TEXT,
                    status TEXT,
                    started_at TEXT,
                    finished_at TEXT,
                    total_trades INTEGER,
                    total_pnl REAL,
                    expectancy REAL,
                    win_rate REAL,
                    profit_factor REAL,
                    sharpe REAL,
                    max_drawdown REAL,
                    turnover REAL,
                    ai_summary TEXT,
                    tags TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_journal_run ON journal_entries (run_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_journal_hypothesis ON journal_entries (hypothesis_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_journal_created ON journal_entries (created_at)"
            )
            # FTS5 for full-text search - only if not exists
            try:
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS journal_fts USING fts5(
                        entry_id, run_id, hypothesis_id, strategy, symbol, rationale, ai_review, ai_summary,
                        content='journal_entries', content_rowid='rowid'
                    )
                    """
                )
                # Trigger to keep FTS in sync
                conn.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS journal_ai AFTER INSERT ON journal_entries BEGIN
                        INSERT INTO journal_fts (rowid, entry_id, run_id, hypothesis_id, strategy, symbol, rationale, ai_review, ai_summary)
                        VALUES (new.rowid, new.entry_id, new.run_id, new.hypothesis_id, new.strategy, new.symbol, new.rationale, new.ai_review, new.ai_summary);
                    END
                    """
                )
            except sqlite3.OperationalError:
                # FTS5 not available, skip
                pass

    def add_trade(self, entry: TradeJournalEntry) -> None:
        import sqlite3
        import json

        with sqlite3.connect(self.db_path) as conn:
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

    def add_run(self, entry: RunJournalEntry) -> None:
        import sqlite3
        import json

        with sqlite3.connect(self.db_path) as conn:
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

    def get_by_run(self, run_id: str) -> list[dict[str, Any]]:
        import sqlite3
        import json

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM journal_entries WHERE run_id = ? ORDER BY created_at",
                (run_id,),
            ).fetchall()

        result = []
        for row in rows:
            d = dict(row)
            if d.get("ai_review"):
                d["ai_review"] = json.loads(d["ai_review"])
            if d.get("ai_summary"):
                d["ai_summary"] = json.loads(d["ai_summary"])
            if d.get("tags"):
                d["tags"] = json.loads(d["tags"])
            result.append(d)
        return result

    def get_by_hypothesis(self, hypothesis_id: str) -> list[dict[str, Any]]:
        import sqlite3
        import json

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM journal_entries WHERE hypothesis_id = ? ORDER BY created_at DESC",
                (hypothesis_id,),
            ).fetchall()

        result = []
        for row in rows:
            d = dict(row)
            if d.get("ai_review"):
                d["ai_review"] = json.loads(d["ai_review"])
            if d.get("ai_summary"):
                d["ai_summary"] = json.loads(d["ai_summary"])
            if d.get("tags"):
                d["tags"] = json.loads(d["tags"])
            result.append(d)
        return result

    def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        import sqlite3
        import json

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            # Try FTS5 first, fallback to LIKE
            try:
                rows = conn.execute(
                    """
                    SELECT je.* FROM journal_entries je
                    JOIN journal_fts ft ON je.rowid = ft.rowid
                    WHERE journal_fts MATCH ?
                    ORDER BY bm25(ft) LIMIT ?
                    """,
                    (query, limit),
                ).fetchall()
            except sqlite3.OperationalError:
                # FTS5 not available, use LIKE fallback
                like_query = f"%{query}%"
                rows = conn.execute(
                    """
                    SELECT * FROM journal_entries
                    WHERE rationale LIKE ? OR hypothesis_id LIKE ? OR strategy LIKE ? OR symbol LIKE ?
                    ORDER BY created_at DESC LIMIT ?
                    """,
                    (like_query, like_query, like_query, like_query, limit),
                ).fetchall()

        result = []
        for row in rows:
            d = dict(row)
            if d.get("ai_review"):
                d["ai_review"] = json.loads(d["ai_review"])
            if d.get("ai_summary"):
                d["ai_summary"] = json.loads(d["ai_summary"])
            if d.get("tags"):
                d["tags"] = json.loads(d["tags"])
            result.append(d)
        return result

    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        import sqlite3
        import json

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM journal_entries ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()

        result = []
        for row in rows:
            d = dict(row)
            if d.get("ai_review"):
                d["ai_review"] = json.loads(d["ai_review"])
            if d.get("ai_summary"):
                d["ai_summary"] = json.loads(d["ai_summary"])
            if d.get("tags"):
                d["tags"] = json.loads(d["tags"])
            result.append(d)
        return result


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
    from atos.research.metrics import pair_fills, Trade

    trades = pair_fills(fills)
    entries = []
    for trade in trades:
        entry = TradeJournalEntry(
            run_id=run_id,
            hypothesis_id=hypothesis_id,
            strategy=strategy,
            symbol=trade.symbol,
            side=trade.entry_side,
            entry_price=trade.entry_price,
            exit_price=trade.exit_price,
            quantity=trade.quantity,
            pnl=trade.pnl,
            entry_time="",  # Would need timestamp from bar events
            exit_time="",
            rationale=rationale,
        )
        entries.append(entry)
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