"""SQLite persistence tests (ADR-007)."""

import sqlite3
from pathlib import Path

import pytest
from atos.db.event_store import EventStore
from atos.db.migrate import migrate
from atos.events.types import IntentCreatedEvent, MarketDataEvent


def test_migration_creates_event_log(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    with sqlite3.connect(db) as conn:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "event_log" in tables
        assert "schema_version" in tables
        assert "datasets" in tables
        assert "runs" in tables
        versions = {row[0] for row in conn.execute("SELECT version FROM schema_version")}
        assert versions == {1, 2, 3}
        assert "journal_entries" in tables
        assert "documents" in tables
        cols = {row[1] for row in conn.execute("PRAGMA table_info(event_log)")}
        assert "run_id" in cols


def test_migration_is_idempotent(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    migrate(db)
    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()
        assert rows[0] == 3


def test_migration_fails_before_creating_db_if_scripts_are_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atos.db.migrate.MIGRATIONS_DIR", tmp_path / "missing")
    db = tmp_path / "test.db"

    with pytest.raises(RuntimeError, match="No database migration scripts"):
        migrate(db)
    assert not db.exists()


def test_event_store_append_and_replay(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    store = EventStore(db)
    evt = IntentCreatedEvent(aggregate_id="int.a", payload={"strategy": "strat.statarb.pairs"})
    seq = store.append(evt)
    assert seq == 1
    stream = store.replay()
    assert len(stream) == 1
    assert stream[0].event_type == "intent.created"
    assert stream[0].payload["strategy"] == "strat.statarb.pairs"


def test_event_store_by_aggregate_and_ordering(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    store = EventStore(db)
    store.append(MarketDataEvent(aggregate_id="BTCUSDT", payload={"open": 1.0}))
    store.append(MarketDataEvent(aggregate_id="ETHUSDT", payload={"open": 2.0}))
    store.append(MarketDataEvent(aggregate_id="BTCUSDT", payload={"open": 3.0}))
    btc = store.events_by_aggregate("BTCUSDT")
    assert [e.payload["open"] for e in btc] == [1.0, 3.0]
    assert store.count() == 3
