"""Core readiness checks are non-mutating and do not create or migrate databases."""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from atos.api.deps import get_settings
from atos.config import Settings
from atos.db.migrate import migrate, migration_versions
from atos.main import app
from atos.services.health import check_database


def test_health_reports_core_readiness(client) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["status"] == "ok"
    assert data["checks"]["database"]["status"] == "ready"
    assert data["checks"]["migrations"] == {
        "status": "ready",
        "expected": migration_versions(),
        "applied": migration_versions(),
        "pending": [],
        "unexpected": [],
        "missing_tables": [],
    }


def test_openapi_documents_health_503_readiness_body(client) -> None:
    schema = client.get("/openapi.json").json()
    response = schema["paths"]["/api/v1/health"]["get"]["responses"]["503"]
    assert response["content"]["application/json"]["schema"]["$ref"] == (
        "#/components/schemas/HealthResponse"
    )
    assert "/api/health" not in schema["paths"]


def test_missing_database_is_not_created_and_legacy_alias_matches(client, tmp_path: Path) -> None:
    missing = tmp_path / "missing" / "atos.db"
    app.dependency_overrides[get_settings] = lambda: Settings(data_dir=tmp_path, db_file=missing)
    try:
        response = client.get("/api/v1/health")
        legacy = client.get("/api/health")
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == legacy.status_code == 503
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == legacy.json()
    assert legacy.headers["deprecation"] == "true"
    assert response.json()["checks"]["database"]["status"] == "unavailable"
    assert response.json()["checks"]["migrations"]["status"] == "unavailable"
    assert not missing.exists()
    assert not missing.parent.exists()


def test_pending_migration_is_reported_without_applying_it(client, settings: Settings) -> None:
    latest = max(migration_versions())
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        conn.execute("DELETE FROM schema_version WHERE version = ?", (latest,))
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    checks = response.json()["checks"]
    assert checks["database"]["status"] == "ready"
    assert checks["migrations"]["status"] == "pending"
    assert checks["migrations"]["pending"] == [latest]
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_version")]
    assert versions == sorted(set(migration_versions()) - {latest})


def test_unexpected_migration_is_incompatible(client, settings: Settings) -> None:
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        conn.execute("INSERT INTO schema_version VALUES (999, 'test')")
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json()["checks"]["migrations"]["status"] == "incompatible"
    assert response.json()["checks"]["migrations"]["unexpected"] == [999]


def test_out_of_order_migration_history_is_incompatible(client, settings: Settings) -> None:
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        conn.execute("DELETE FROM schema_version WHERE version = 2")
    response = client.get("/api/v1/health")
    migrations = response.json()["checks"]["migrations"]
    assert response.status_code == 503
    assert migrations["status"] == "incompatible"
    assert migrations["pending"] == [2]


def test_missing_table_is_reported_even_if_versions_match(client, settings: Settings) -> None:
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        conn.execute("DROP TABLE documents")
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    migrations = response.json()["checks"]["migrations"]
    assert migrations["status"] == "incomplete"
    assert migrations["missing_tables"] == ["documents"]
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        assert (
            conn.execute("SELECT name FROM sqlite_master WHERE name='documents'").fetchone() is None
        )


def test_missing_migration_scripts_make_core_unavailable(
    client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atos.db.migrate.MIGRATIONS_DIR", tmp_path / "missing")
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json()["checks"]["database"]["status"] == "ready"
    migrations = response.json()["checks"]["migrations"]
    assert migrations["status"] == "unavailable"
    assert migrations["unexpected"] == []


def test_locked_database_fails_readiness_then_recovers(client, settings: Settings) -> None:
    with closing(sqlite3.connect(settings.db_path, timeout=0.5)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        response = client.get("/api/v1/health")
        assert response.status_code == 503
        assert response.json()["checks"]["database"]["status"] == "unavailable"
        conn.rollback()
    assert client.get("/api/v1/health").status_code == 200


def test_health_check_does_not_change_database_contents(tmp_path: Path) -> None:
    db = tmp_path / "atos.db"
    migrate(db)
    before = db.read_bytes()
    database, migrations = check_database(db)
    assert database.status == migrations.status == "ready"
    assert db.read_bytes() == before


def test_existing_database_with_special_characters_in_path(tmp_path: Path) -> None:
    db = tmp_path / "space # value" / "atos data.db"
    migrate(db)
    database, migrations = check_database(db)
    assert database.status == migrations.status == "ready"
    assert migrations.expected == migrations.applied == tuple(migration_versions())


def test_corrupt_database_is_unavailable_without_rewriting_it(tmp_path: Path) -> None:
    db = tmp_path / "bad.db"
    original = b"not a sqlite database"
    db.write_bytes(original)
    database, migrations = check_database(db)
    assert database.status == migrations.status == "unavailable"
    assert db.read_bytes() == original


def test_invalid_migration_version_is_unavailable(tmp_path: Path) -> None:
    db = tmp_path / "invalid-version.db"
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE schema_version (version TEXT)")
        conn.execute("INSERT INTO schema_version VALUES ('not-a-version')")
    database, migrations = check_database(db)
    assert database.status == migrations.status == "unavailable"


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission-bit test")
@pytest.mark.parametrize("read_only", ["database", "directory"])
def test_read_only_database_or_directory_is_unavailable(tmp_path: Path, read_only: str) -> None:
    directory = tmp_path / "db-dir"
    directory.mkdir()
    db = directory / "atos.db"
    migrate(db)
    target = db if read_only == "database" else directory
    old_mode = target.stat().st_mode
    try:
        target.chmod(0o444 if target == db else 0o555)
        if os.access(target, os.W_OK):
            pytest.skip("current user can bypass POSIX permissions")
        database, migrations = check_database(db)
        assert database.status == migrations.status == "unavailable"
    finally:
        target.chmod(old_mode)


@pytest.mark.parametrize("suffix", ["-wal", "-shm"])
def test_unwritable_existing_sqlite_sidecar_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    db = tmp_path / "atos.db"
    migrate(db)
    sidecar = Path(f"{db}{suffix}")
    sidecar.touch()
    real_access = os.access

    def access(path: os.PathLike[str], mode: int) -> bool:
        return False if Path(path) == sidecar else real_access(path, mode)

    monkeypatch.setattr("atos.services.health.os.access", access)
    database, migrations = check_database(db)
    assert database.status == migrations.status == "unavailable"
