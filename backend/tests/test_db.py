"""SQLite persistence tests (ADR-007)."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from atos.db.event_store import EventStore
from atos.db.migrate import migrate, migration_versions
from atos.events.types import IntentCreatedEvent, MarketDataEvent


def test_migration_creates_event_log(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "event_log" in tables
        assert "schema_version" in tables
        assert "datasets" in tables
        assert "runs" in tables
        versions = {row[0] for row in conn.execute("SELECT version FROM schema_version")}
        assert versions == set(migration_versions())
        assert "journal_entries" in tables
        assert "documents" in tables
        cols = {row[1] for row in conn.execute("PRAGMA table_info(event_log)")}
        assert "run_id" in cols


def test_migration_is_idempotent(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    migrate(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        rows = conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()
        assert rows[0] == len(migration_versions())


def test_migration_versions_reports_installed_scripts() -> None:
    assert migration_versions() == sorted(migration_versions())
    assert migration_versions()[0] == 1


def test_migrations_are_applied_in_numeric_not_filename_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts = tmp_path / "migrations"
    scripts.mkdir()
    (scripts / "1_first.sql").write_text(
        "CREATE TABLE ordering (value INTEGER); INSERT INTO ordering VALUES (1);", encoding="utf-8"
    )
    (scripts / "10_third.sql").write_text("INSERT INTO ordering VALUES (10);", encoding="utf-8")
    (scripts / "2_second.sql").write_text("INSERT INTO ordering VALUES (2);", encoding="utf-8")
    monkeypatch.setattr("atos.db.migrate.MIGRATIONS_DIR", scripts)
    assert migration_versions() == [1, 2, 10]
    db = tmp_path / "test.db"
    migrate(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        assert [row[0] for row in conn.execute("SELECT value FROM ordering")] == [1, 2, 10]


def test_migration_rejects_duplicate_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts = tmp_path / "migrations"
    scripts.mkdir()
    (scripts / "001_first.sql").write_text("SELECT 1;", encoding="utf-8")
    (scripts / "001_second.sql").write_text("SELECT 1;", encoding="utf-8")
    monkeypatch.setattr("atos.db.migrate.MIGRATIONS_DIR", scripts)

    with pytest.raises(RuntimeError, match="Duplicate database migration versions"):
        migrate(tmp_path / "test.db")
    assert not (tmp_path / "test.db").exists()


def test_migration_rejects_unknown_versions_before_applying_missing_scripts(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    pending = max(migration_versions())
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("DELETE FROM schema_version WHERE version = ?", (pending,))
        conn.execute("INSERT INTO schema_version VALUES (999, 'future')")
        conn.execute("CREATE TABLE preserved_data (value TEXT)")
        conn.execute("INSERT INTO preserved_data VALUES ('keep')")

    with pytest.raises(RuntimeError, match="unknown migration versions.*999"):
        migrate(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        assert {row[0] for row in conn.execute("SELECT version FROM schema_version")} == (
            set(migration_versions()) - {pending}
        ) | {999}
        assert conn.execute("SELECT value FROM preserved_data").fetchone() == ("keep",)


def test_migration_rejects_gaps_before_applying_older_scripts(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("DELETE FROM schema_version WHERE version = 2")
    with pytest.raises(RuntimeError, match="out-of-order migration history"):
        migrate(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        applied = {row[0] for row in conn.execute("SELECT version FROM schema_version")}
        assert applied == set(migration_versions()) - {2}


@pytest.mark.parametrize(
    ("version_type", "versions", "message"),
    [("TEXT", ["invalid"], "invalid"), ("INTEGER", [1, 1], "duplicate")],
)
def test_migration_rejects_invalid_version_table(
    tmp_path: Path, version_type: str, versions: list, message: str
) -> None:
    db = tmp_path / "test.db"
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(f"CREATE TABLE schema_version (version {version_type}, applied_at TEXT)")
        conn.executemany(
            "INSERT INTO schema_version VALUES (?, 'test')", [(version,) for version in versions]
        )
    with pytest.raises(RuntimeError, match=message):
        migrate(db)
    with closing(sqlite3.connect(db)) as conn, conn:
        assert [row[0] for row in conn.execute("SELECT version FROM schema_version")] == versions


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
    with EventStore(db) as store:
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
    with EventStore(db) as store:
        store.append(MarketDataEvent(aggregate_id="BTCUSDT", payload={"open": 1.0}))
        store.append(MarketDataEvent(aggregate_id="ETHUSDT", payload={"open": 2.0}))
        store.append(MarketDataEvent(aggregate_id="BTCUSDT", payload={"open": 3.0}))
        btc = store.events_by_aggregate("BTCUSDT")
        assert [e.payload["open"] for e in btc] == [1.0, 3.0]
        assert store.count() == 3
