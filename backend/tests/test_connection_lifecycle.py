"""SQLite connection ownership, transaction and concurrency guarantees."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from atos.ai.rag.index import Document, RAGIndex
from atos.db.connection import connect, managed_connection
from atos.db.event_store import EventStore
from atos.db.migrate import migrate
from atos.db.repository import DatasetRepository, RunRepository
from atos.errors import ConflictError, NotFoundError
from atos.events.types import MarketDataEvent
from atos.journal.store import JournalStore, RunJournalEntry, TradeJournalEntry


class TrackedConnection(sqlite3.Connection):
    """Keep a strong reference in tests so GC cannot hide a missing close."""

    closed = False

    def close(self) -> None:
        super().close()
        self.closed = True


@pytest.fixture
def tracked_connections(monkeypatch: pytest.MonkeyPatch) -> list[TrackedConnection]:
    original_connect = sqlite3.connect
    opened: list[TrackedConnection] = []

    def tracked_connect(*args: Any, **kwargs: Any) -> TrackedConnection:
        conn = original_connect(*args, **kwargs, factory=TrackedConnection)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracked_connect)
    return opened


def assert_closed(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        conn.execute("SELECT 1")


def test_managed_connection_commits_and_closes_with_pragmas(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    with managed_connection(db, row_factory=sqlite3.Row) as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL
        conn.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
        conn.execute("INSERT INTO parent VALUES (1)")
        assert conn.execute("SELECT id FROM parent").fetchone()["id"] == 1

    assert_closed(conn)
    with closing(sqlite3.connect(db)) as check:
        assert check.execute("SELECT id FROM parent").fetchall() == [(1,)]


def test_managed_connection_rolls_back_and_closes_on_body_failure(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    with managed_connection(db) as conn:
        conn.execute("CREATE TABLE items (value INTEGER)")

    with pytest.raises(RuntimeError, match="body failed"), managed_connection(db) as conn:
        conn.execute("INSERT INTO items VALUES (1)")
        raise RuntimeError("body failed")

    assert_closed(conn)
    with closing(sqlite3.connect(db)) as check:
        assert check.execute("SELECT * FROM items").fetchall() == []


def test_managed_connection_rolls_back_and_closes_on_commit_failure(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    with managed_connection(db) as conn:
        conn.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
        conn.execute(
            "CREATE TABLE child (parent_id INTEGER REFERENCES parent(id) "
            "DEFERRABLE INITIALLY DEFERRED)"
        )

    # Deferred foreign keys fail at commit, not at execute. SQLite's transaction
    # context rolls back and the outer closing context still releases the handle.
    with (
        pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"),
        managed_connection(db) as conn,
    ):
        conn.execute("INSERT INTO child VALUES (999)")

    assert_closed(conn)
    with closing(sqlite3.connect(db)) as check:
        assert check.execute("SELECT * FROM child").fetchall() == []


@pytest.mark.parametrize(
    "failure", [sqlite3.OperationalError("initialization failed"), KeyboardInterrupt()]
)
@pytest.mark.parametrize(
    "failure_at",
    [
        "PRAGMA foreign_keys = ON",
        "PRAGMA journal_mode = WAL",
        "PRAGMA busy_timeout = 5000",
        "PRAGMA synchronous = NORMAL",
        "row_factory",
    ],
)
def test_connect_closes_if_initialization_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: BaseException, failure_at: str
) -> None:
    original_connect = sqlite3.connect
    opened: list[TrackedConnection] = []

    class FailingConnection(TrackedConnection):
        def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
            if sql == failure_at:
                raise failure
            return super().execute(sql, parameters)

        def __setattr__(self, name: str, value: Any) -> None:
            if name == failure_at == "row_factory":
                raise failure
            super().__setattr__(name, value)

    def failing_connect(*args: Any, **kwargs: Any) -> TrackedConnection:
        conn = original_connect(*args, **kwargs, factory=FailingConnection)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", failing_connect)
    with pytest.raises(type(failure)) as caught:
        connect(tmp_path / "test.db", row_factory=sqlite3.Row)
    assert caught.value is failure
    assert len(opened) == 1 and opened[0].closed
    assert_closed(opened[0])


def test_per_operation_stores_close_on_success_and_errors(
    tmp_path: Path, tracked_connections: list[TrackedConnection]
) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    datasets = DatasetRepository(db)
    runs = RunRepository(db)
    journal = JournalStore(db)
    index = RAGIndex(db)

    datasets.register("ds.1", "EURUSD", "M15", "csv")
    assert datasets.get("ds.1")["symbol"] == "EURUSD"
    assert len(datasets.list()) == 1
    with pytest.raises(ConflictError):
        datasets.register("ds.1", "EURUSD", "M15", "csv")
    with pytest.raises(ConflictError):
        runs.start("backtest", "strategy", dataset_id="missing")
    with pytest.raises(NotFoundError):
        runs.finish("missing")
    run = runs.start("backtest", "strategy", dataset_id="ds.1")
    assert runs.get(run["run_id"])["status"] == "running"
    assert len(runs.list("backtest")) == 1
    assert runs.finish(run["run_id"])["status"] == "completed"

    journal.add_trade(TradeJournalEntry(entry_id="trade", run_id="run.1", rationale="gold"))
    journal.add_run(RunJournalEntry(entry_id="summary", run_id="run.1"))
    assert len(journal.get_by_run("run.1")) == 2
    assert journal.search("gold")
    journal.replace_for_run("run.1", [TradeJournalEntry(entry_id="new", run_id="run.1")])
    assert journal.delete_by_run("run.1") == 1
    assert journal.get_by_run("run.1") == []

    index.add(Document("one", "first document", {"category": "notes"}))
    index.add_batch([Document("two", "second document", {})])
    assert index.get("one") is not None
    assert len(index.search("document", k=2)) == 2
    assert index.delete("two")
    assert index.get("two") is None
    assert not index.delete("missing")

    # References are retained by the fixture: this checks deterministic close,
    # rather than relying on CPython reference counting or eventual GC.
    assert len(tracked_connections) >= 20
    assert all(conn.closed for conn in tracked_connections)
    for conn in tracked_connections:
        assert_closed(conn)


def test_journal_replace_rolls_back_entire_operation(tmp_path: Path) -> None:
    journal = JournalStore(tmp_path / "test.db")
    journal.add_trade(TradeJournalEntry(entry_id="old", run_id="run.1"))
    duplicates = [
        TradeJournalEntry(entry_id="duplicate", run_id="run.1"),
        TradeJournalEntry(entry_id="duplicate", run_id="run.1"),
    ]
    with pytest.raises(sqlite3.IntegrityError):
        journal.replace_for_run("run.1", duplicates)
    assert [entry["entry_id"] for entry in journal.get_by_run("run.1")] == ["old"]


def test_rag_batch_rolls_back_entire_operation(tmp_path: Path) -> None:
    index = RAGIndex(tmp_path / "test.db")
    index.add(Document("one", "original", {}))
    with pytest.raises(TypeError, match="JSON serializable"):
        index.add_batch(
            [
                Document("one", "replacement", {}),
                Document("two", "invalid", {"bad": {1, 2}}),
            ]
        )
    assert index.get("one").content == "original"
    assert index.get("two") is None


def test_event_store_reuses_a_connection_and_closes_it(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    with EventStore(db) as store:
        assert store.append(MarketDataEvent(aggregate_id="a")) == 1
        first = store._conn
        assert first is not None
        assert store.append(MarketDataEvent(aggregate_id="b")) == 2
        assert store.count() == 2
        assert store._conn is first
    assert store._conn is None
    assert_closed(first)
    store.close()  # Idempotent.


def test_event_store_closes_when_a_run_fails(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    event = MarketDataEvent(aggregate_id="a")
    with pytest.raises(sqlite3.IntegrityError), EventStore(db) as store:
        store.append(event)
        conn = store._conn
        assert conn is not None
        store.append(event)  # Duplicate ID; the second transaction rolls back.
    assert_closed(conn)
    with EventStore(db) as check:
        assert check.count() == 1


def test_managed_connection_is_not_shareable_between_threads(tmp_path: Path) -> None:
    with (
        managed_connection(tmp_path / "test.db") as conn,
        ThreadPoolExecutor(max_workers=1) as executor,
    ):
        future = executor.submit(conn.execute, "SELECT 1")
        with pytest.raises(sqlite3.ProgrammingError, match="created in a thread"):
            future.result()


def test_event_store_independent_concurrent_writers_have_unique_order(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    workers, events_per_worker = 4, 8
    barrier = Barrier(workers)

    def write_events(worker: int) -> list[int]:
        # Each worker owns its own store and connection for the entire run.
        with EventStore(db) as store:
            barrier.wait(timeout=10)
            return [
                store.append(MarketDataEvent(aggregate_id=f"worker.{worker}"))
                for _ in range(events_per_worker)
            ]

    with ThreadPoolExecutor(max_workers=workers) as executor:
        sequences = [seq for batch in executor.map(write_events, range(workers)) for seq in batch]
    assert sorted(sequences) == list(range(1, workers * events_per_worker + 1))
    with EventStore(db) as store:
        assert store.count() == workers * events_per_worker


def test_repository_operations_use_independent_connections_across_threads(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    migrate(db)
    datasets = DatasetRepository(db)
    workers = 4
    barrier = Barrier(workers)

    def register(worker: int) -> list[str]:
        barrier.wait(timeout=10)
        return [
            datasets.register(f"ds.{worker}.{i}", "EURUSD", "M15", "csv")["dataset_id"]
            for i in range(5)
        ]

    with ThreadPoolExecutor(max_workers=workers) as executor:
        expected = {item for batch in executor.map(register, range(workers)) for item in batch}
    assert {row["dataset_id"] for row in datasets.list()} == expected
    assert len(expected) == workers * 5
