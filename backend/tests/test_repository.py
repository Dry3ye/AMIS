"""Repository tests for Phase 4 persistence (ADR-007)."""

import pytest
from atos.db.migrate import migrate
from atos.db.repository import DatasetRepository, RunRepository
from atos.errors import ConflictError, NotFoundError, RunStateError


def test_dataset_repository_register_and_list(tmp_path):
    db = tmp_path / "test.db"
    migrate(db)
    repo = DatasetRepository(db)
    row = repo.register("ds.1", "EURUSD", "M15", "csv", rows=1200)
    assert row["dataset_id"] == "ds.1"
    assert row["symbol"] == "EURUSD"
    assert len(repo.list()) == 1
    with pytest.raises(ConflictError):
        repo.register("ds.1", "EURUSD", "M15", "csv")


def test_run_repository_lifecycle(tmp_path):
    db = tmp_path / "test.db"
    migrate(db)
    repo = RunRepository(db)
    DatasetRepository(db).register("ds.1", "EURUSD", "M15", "csv")
    row = repo.start("backtest", "strat.statarb.pairs", dataset_id="ds.1")
    rid = row["run_id"]
    assert row["status"] == "running"
    done = repo.finish(rid, metadata={"fills": 3})
    assert done["status"] == "completed"
    assert done["metadata"]["fills"] == 3
    failed = repo.start("replay", "strat.statarb.pairs")
    repo.fail(failed["run_id"], "boom")
    assert repo.get(failed["run_id"])["status"] == "failed"
    assert len(repo.list()) == 2


def test_run_rejects_unregistered_dataset(tmp_path):
    """Foreign keys are enforced outside the migration runner too (ADR-007)."""
    db = tmp_path / "test.db"
    migrate(db)
    with pytest.raises(ConflictError):
        RunRepository(db).start("backtest", "strat.statarb.pairs", dataset_id="ds.missing")


def test_run_lifecycle_errors_are_typed(tmp_path):
    db = tmp_path / "test.db"
    migrate(db)
    repo = RunRepository(db)
    with pytest.raises(NotFoundError):
        repo.finish("run.missing")
    row = repo.start("backtest", "strat.statarb.pairs")
    repo.finish(row["run_id"])
    with pytest.raises(RunStateError):
        repo.finish(row["run_id"])
