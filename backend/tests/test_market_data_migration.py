"""Phase 1 schema compatibility: migration 004 keeps existing user rows intact."""

from __future__ import annotations

import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from atos.db.migrate import migrate
from atos.db.repository import DatasetRepository
from atos.journal.store import JournalStore, TradeJournalEntry


def test_legacy_v3_database_migrates_without_losing_research_or_journal(
    tmp_path: Path, monkeypatch
) -> None:
    import atos.db.migrate as migrations

    source_dir = Path(migrations.MIGRATIONS_DIR)
    old_dir = tmp_path / "old-migrations"
    old_dir.mkdir()
    for path in sorted(source_dir.glob("00[1-3]_*.sql")):
        shutil.copy(path, old_dir / path.name)
    db = tmp_path / "legacy.db"
    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", old_dir)
    assert migrate(db) == 3

    DatasetRepository(db).register("ds.legacy", "EURUSD", "15m", "csv", rows=2)
    JournalStore(db).add_trade(
        TradeJournalEntry(entry_id="trade.legacy", run_id="run.legacy", rationale="keep me")
    )
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            "INSERT INTO documents (doc_id, content, metadata, embedding) VALUES (?, ?, ?, ?)",
            ("research.legacy", "preserve this note", "{}", "[]"),
        )

    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", source_dir)
    assert migrate(db) == len(migrations.migration_versions())
    with closing(sqlite3.connect(db)) as conn, conn:
        assert (
            conn.execute("SELECT COUNT(*) FROM datasets WHERE dataset_id='ds.legacy'").fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT rationale FROM journal_entries WHERE entry_id='trade.legacy'"
            ).fetchone()[0]
            == "keep me"
        )
        assert (
            conn.execute("SELECT content FROM documents WHERE doc_id='research.legacy'").fetchone()[
                0
            ]
            == "preserve this note"
        )
        assert conn.execute("SELECT COUNT(*) FROM market_bars").fetchone()[0] == 0
