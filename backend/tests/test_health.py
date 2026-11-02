"""Readiness checks are non-mutating, bounded, and independent of optional AI."""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Annotated, Any

import httpx
import pytest
from atos.ai import ATOSAI, LMStudioConfig, create_atos_ai
from atos.api.deps import get_atos_ai, get_settings
from atos.config import Settings
from atos.db.migrate import migrate
from atos.main import app
from atos.services.health import LMStudioHealth, check_database, check_lm_studio
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


def test_health_reports_core_readiness_and_optional_ai(client) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["status"] == "ok"
    assert data["checks"]["database"]["status"] == "ready"
    assert data["checks"]["migrations"] == {
        "status": "ready",
        "expected": [1, 2, 3],
        "applied": [1, 2, 3],
        "pending": [],
        "unexpected": [],
        "missing_tables": [],
    }
    assert data["checks"]["lm_studio"] == {
        "status": "unavailable",
        "model": "local-model",
        "required": False,
    }


def test_openapi_documents_health_503_readiness_body(client) -> None:
    schema = client.get("/openapi.json").json()
    response = schema["paths"]["/api/v1/health"]["get"]["responses"]["503"]
    assert response["content"]["application/json"]["schema"]["$ref"] == (
        "#/components/schemas/HealthResponse"
    )
    assert "/api/health" not in schema["paths"]


def test_healthy_lm_status_is_exposed_by_the_endpoint(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "atos.services.health.check_lm_studio",
        lambda current: LMStudioHealth("ready", current.lm_model),
    )
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["checks"]["lm_studio"]["status"] == "ready"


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
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        conn.execute("DELETE FROM schema_version WHERE version = 3")
    response = client.get("/api/v1/health")
    assert response.status_code == 503
    checks = response.json()["checks"]
    assert checks["database"]["status"] == "ready"
    assert checks["migrations"]["status"] == "pending"
    assert checks["migrations"]["pending"] == [3]
    with closing(sqlite3.connect(settings.db_path)) as conn, conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_version")]
    assert versions == [1, 2]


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
    assert migrations.expected == migrations.applied == (1, 2, 3)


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


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"data": [{"id": "model-a"}]}, "ready"),
        ({"data": []}, "no_models"),
        ({"data": [{"id": "different"}]}, "model_not_loaded"),
        ({"data": [{}]}, "invalid_response"),
        ({"models": []}, "invalid_response"),
    ],
)
def test_lm_probe_checks_configured_model(
    tmp_path: Path, payload: dict[str, Any], expected: str
) -> None:
    settings = Settings(
        data_dir=tmp_path,
        lm_base_url="http://studio.test:1234/v1",  # type: ignore[arg-type]
        lm_model="model-a",
        lm_health_timeout=0.25,
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=payload)

    result = check_lm_studio(settings, transport=httpx.MockTransport(handler))
    assert result.status == expected
    assert result.model == "model-a"
    assert result.required is False
    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert str(requests[0].url) == "http://studio.test:1234/v1/models"
    assert requests[0].headers["accept-encoding"] == "identity"
    assert requests[0].extensions["timeout"]["read"] == 0.25


@pytest.mark.parametrize("content", [b"x" * 1_048_577, b"[" * 1_200 + b"]" * 1_200])
def test_lm_probe_rejects_oversized_or_deeply_nested_response(
    tmp_path: Path, content: bytes
) -> None:
    settings = Settings(data_dir=tmp_path)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    assert check_lm_studio(settings, transport=transport).status == "invalid_response"


def test_lm_probe_rejects_compressed_response(tmp_path: Path) -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(b"compressed")
        )
    )
    assert check_lm_studio(Settings(data_dir=tmp_path), transport=transport).status == (
        "invalid_response"
    )


def test_lm_probe_stops_a_slow_trickling_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class SlowStream(httpx.SyncByteStream):
        closed = False

        def __iter__(self):
            yield b'{"data":'
            yield b"[]}"

        def close(self) -> None:
            self.closed = True

    stream = SlowStream()
    clock = iter([100.0, 100.25, 101.0])
    monkeypatch.setattr("atos.services.health.monotonic", lambda: next(clock))
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=stream))
    result = check_lm_studio(Settings(data_dir=tmp_path), transport=transport)
    assert result.status == "unavailable"
    assert stream.closed


@pytest.mark.parametrize("failure", ["connect", "timeout", "http", "redirect", "json"])
def test_lm_probe_handles_failure_without_exposing_exception(tmp_path: Path, failure: str) -> None:
    settings = Settings(data_dir=tmp_path)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if failure == "connect":
            raise httpx.ConnectError("private server detail", request=request)
        if failure == "timeout":
            raise httpx.ReadTimeout("timeout", request=request)
        if failure == "http":
            return httpx.Response(500, text="private server detail")
        if failure == "redirect":
            return httpx.Response(302, headers={"location": "http://other.test/models"})
        return httpx.Response(200, text="not json")

    result = check_lm_studio(settings, transport=httpx.MockTransport(handler))
    assert result.status == ("invalid_response" if failure == "json" else "unavailable")
    assert len(requests) == 1
    assert "private" not in repr(result)


def test_endpoint_probes_configured_lm_server_over_loopback(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 -- stdlib handler method
            paths.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"data": [{"id": "integration-model"}]}')

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
    thread.start()
    try:
        monkeypatch.setenv("ATOS_LM_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
        monkeypatch.setenv("ATOS_LM_MODEL", "integration-model")
        # Replace the shared client's offline stub with the real probe.
        monkeypatch.setattr("atos.services.health.check_lm_studio", check_lm_studio)
        get_settings.cache_clear()
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        assert response.json()["checks"]["lm_studio"] == {
            "status": "ready",
            "model": "integration-model",
            "required": False,
        }
        assert paths == ["/v1/models"]
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()
        get_settings.cache_clear()


def test_ai_factory_honours_environment_for_default_lm_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATOS_LM_BASE_URL", "http://localhost:4321/v1")
    monkeypatch.setenv("ATOS_LM_MODEL", "configured-model")
    monkeypatch.setenv("ATOS_LM_TIMEOUT", "9")
    assistant = create_atos_ai(prompts_root=tmp_path / "prompts", rag_db=tmp_path / "rag.db")
    try:
        assert assistant.lm.config.base_url == "http://localhost:4321/v1"
        assert assistant.lm.config.model == "configured-model"
        assert assistant.lm.config.timeout == 9
    finally:
        assistant.lm.close()


def test_ai_factory_explicit_lm_config_takes_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATOS_LM_BASE_URL", "not a valid url")
    config = LMStudioConfig(base_url="http://localhost:5555/v1", model="explicit")
    assistant = create_atos_ai(
        prompts_root=tmp_path / "prompts", rag_db=tmp_path / "rag.db", lm_config=config
    )
    try:
        assert assistant.lm.config == config
    finally:
        assistant.lm.close()


def test_ai_dependency_uses_configured_model_and_isolated_storage(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    db_path = tmp_path / "custom.db"
    settings = Settings(
        data_dir=data_dir,
        db_file=db_path,
        lm_base_url="http://127.0.0.1:1235/v1",  # type: ignore[arg-type]
        lm_model="my-model",
        lm_timeout=7,
    )
    test_app = FastAPI()
    test_app.dependency_overrides[get_settings] = lambda: settings
    assistants: list[ATOSAI] = []

    @test_app.get("/assistant")
    def assistant_info(assistant: Annotated[ATOSAI, Depends(get_atos_ai)]) -> dict[str, Any]:
        assistants.append(assistant)
        return {
            "base_url": assistant.lm.config.base_url,
            "model": assistant.lm.config.model,
            "timeout": assistant.lm.config.timeout,
            "prompts": str(assistant.prompts.root),
            "rag_db": str(assistant.rag.index.db_path),
        }

    with TestClient(test_app) as test_client:
        response = test_client.get("/assistant")
    assert response.status_code == 200
    assert response.json() == {
        "base_url": "http://127.0.0.1:1235/v1",
        "model": "my-model",
        "timeout": 7,
        "prompts": str(data_dir / "prompts"),
        "rag_db": str(db_path),
    }
    assert db_path.exists()
    assert (data_dir / "prompts" / "trade_review.v1.md").exists()
    assert len(assistants) == 1
    assistants[0].lm.close()


def test_ai_dependency_retains_direct_no_argument_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATOS_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        assistant = get_atos_ai()
        try:
            assert assistant.prompts.root == tmp_path / "prompts"
            assert assistant.rag.index.db_path == tmp_path / "atos.db"
        finally:
            assistant.lm.close()
    finally:
        get_settings.cache_clear()
