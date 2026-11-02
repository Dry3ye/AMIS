"""Structured diagnostics and request correlation without leaking request data."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from atos.api.deps import get_settings
from atos.api.errors import install_error_handlers
from atos.api.request_context import AtosApplication, RequestContextMiddleware
from atos.config import Settings
from atos.main import app as real_app
from atos.main import lifespan
from atos.observability import JsonFormatter, configure_logging, get_request_id
from fastapi import BackgroundTasks, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient


class CapturingHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict[str, Any]] = []
        self.setFormatter(JsonFormatter())

    def emit(self, record: logging.LogRecord) -> None:
        self.events.append(json.loads(self.format(record)))


@pytest.fixture
def events() -> Iterator[list[dict[str, Any]]]:
    package_logger = logging.getLogger("atos")
    old_handlers = package_logger.handlers[:]
    old_level = package_logger.level
    old_propagate = package_logger.propagate
    handler = CapturingHandler()
    package_logger.handlers = [handler]
    package_logger.setLevel(logging.DEBUG)
    package_logger.propagate = False
    try:
        yield handler.events
    finally:
        package_logger.handlers = old_handlers
        package_logger.setLevel(old_level)
        package_logger.propagate = old_propagate
        handler.close()


@pytest.fixture
def test_app() -> AtosApplication:
    app = AtosApplication()
    install_error_handlers(app)
    test_logger = logging.getLogger("atos.tests")

    @app.api_route("/private/{item}", methods=["GET", "POST"])
    async def private(item: str, request: Request) -> dict[str, str | None]:
        test_logger.info("endpoint.begin")
        await asyncio.sleep(0.01)
        test_logger.info("endpoint.end")
        return {"state": request.state.request_id, "context": get_request_id()}

    @app.get("/sync")
    def sync(request: Request) -> dict[str, str | None]:
        test_logger.info("endpoint.sync")
        return {"state": request.state.request_id, "context": get_request_id()}

    @app.get("/background")
    def background(tasks: BackgroundTasks) -> dict[str, bool]:
        tasks.add_task(test_logger.info, "endpoint.background")
        return {"ok": True}

    @app.get("/failure/{item}")
    def failure(item: str) -> None:
        raise RuntimeError("SECRET-EXCEPTION")

    @app.get("/stream_failure")
    async def stream_failure() -> StreamingResponse:
        async def chunks():
            yield b"part"
            raise RuntimeError("SECRET-STREAM")

        return StreamingResponse(chunks())

    @app.get("/override")
    def override(response: Response) -> dict[str, bool]:
        response.headers["X-Request-ID"] = "forged-response-id"
        return {"ok": True}

    return app


def test_json_formatter_whitelists_fields_and_ignores_tracebacks() -> None:
    record = logging.LogRecord("atos.test", logging.ERROR, __file__, 1, "safe.event", (), None)
    record.command = "db"  # type: ignore[attr-defined]
    record.private = "SECRET"  # type: ignore[attr-defined]
    record.duration_ms = float("nan")  # type: ignore[attr-defined]
    try:
        raise RuntimeError("SECRET-TRACEBACK")
    except RuntimeError:
        record.exc_info = sys.exc_info()
    formatted = JsonFormatter().format(record)
    payload = json.loads(formatted)
    assert payload["event"] == "safe.event"
    assert payload["level"] == "ERROR"
    assert payload["logger"] == "atos.test"
    assert payload["timestamp"].endswith("Z")
    assert payload["command"] == "db"
    assert "private" not in payload and "duration_ms" not in payload
    assert "request_id" not in payload
    assert "SECRET-TRACEBACK" not in formatted


def test_json_formatter_escapes_embedded_newlines() -> None:
    record = logging.LogRecord(
        "atos.test", logging.INFO, __file__, 1, "line one\nline two", (), None
    )
    formatted = JsonFormatter().format(record)
    assert len(formatted.splitlines()) == 1
    assert json.loads(formatted)["event"] == "line one\nline two"


def test_logging_configuration_is_idempotent_and_does_not_touch_root(capsys) -> None:
    package_logger = logging.getLogger("atos")
    root = logging.getLogger()
    old_handlers, old_level, old_propagate = (
        package_logger.handlers[:],
        package_logger.level,
        package_logger.propagate,
    )
    root_handlers, root_level = root.handlers[:], root.level
    package_logger.handlers = []
    try:
        configure_logging("DEBUG")
        configure_logging("ERROR")
        assert len(package_logger.handlers) == 1
        assert package_logger.level == logging.ERROR
        assert root.handlers == root_handlers and root.level == root_level
        package_logger.error("configuration.test", extra={"command": "db", "secret": "SECRET"})
        line = capsys.readouterr().err
        payload = json.loads(line)
        assert payload["event"] == "configuration.test"
        assert payload["command"] == "db"
        assert "SECRET" not in line
    finally:
        for handler in package_logger.handlers:
            handler.close()
        package_logger.handlers = old_handlers
        package_logger.setLevel(old_level)
        package_logger.propagate = old_propagate


def test_logging_configuration_respects_an_existing_package_handler() -> None:
    package_logger = logging.getLogger("atos")
    old_handlers, old_level, old_propagate = (
        package_logger.handlers[:],
        package_logger.level,
        package_logger.propagate,
    )
    handler = logging.NullHandler()
    package_logger.handlers = [handler]
    package_logger.setLevel(logging.WARNING)
    package_logger.propagate = True
    try:
        configure_logging("DEBUG")
        assert package_logger.handlers == [handler]
        assert package_logger.level == logging.WARNING
        assert package_logger.propagate is True
    finally:
        package_logger.handlers = old_handlers
        package_logger.setLevel(old_level)
        package_logger.propagate = old_propagate
        handler.close()


def test_requests_get_server_ids_and_logs_exclude_sensitive_input(
    events: list[dict[str, Any]], test_app: AtosApplication
) -> None:
    with TestClient(test_app) as client:
        response = client.post(
            "/private/SECRET-PATH?token=SECRET-QUERY",
            headers={
                "X-Request-ID": "untrusted-client-id",
                "Authorization": "Bearer SECRET-AUTH",
                "Cookie": "session=SECRET-COOKIE",
            },
            json={"password": "SECRET-BODY"},
        )
        second = client.get("/private/another")
        overridden = client.get("/override")
    request_id = response.headers["x-request-id"]
    assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    assert request_id != "untrusted-client-id"
    assert response.json() == {"state": request_id, "context": request_id}
    assert (
        len({request_id, second.headers["x-request-id"], overridden.headers["x-request-id"]}) == 3
    )
    assert overridden.headers["x-request-id"] != "forged-response-id"
    completion = [event for event in events if event["event"] == "http.request"]
    first = next(event for event in completion if event["request_id"] == request_id)
    assert first["method"] == "POST"
    assert first["route"] == "/private/{item}"
    assert first["status_code"] == 200
    assert first["duration_ms"] >= 0
    serialized = json.dumps(events)
    for secret in ("SECRET-PATH", "SECRET-QUERY", "SECRET-AUTH", "SECRET-COOKIE", "SECRET-BODY"):
        assert secret not in serialized
    assert "untrusted-client-id" not in serialized
    assert get_request_id() is None


def test_unhandled_error_has_correlated_header_and_safe_diagnostics(
    events: list[dict[str, Any]], test_app: AtosApplication
) -> None:
    with TestClient(test_app, raise_server_exceptions=False) as client:
        response = client.get("/failure/SECRET-PATH?token=SECRET-QUERY")
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    request_id = response.headers["x-request-id"]
    error = next(event for event in events if event["event"] == "http.unhandled_error")
    completion = next(event for event in events if event["event"] == "http.request")
    assert error["request_id"] == completion["request_id"] == request_id
    assert error["error_type"] == completion["error_type"] == "RuntimeError"
    assert completion["status_code"] == 500
    assert completion["route"] == "/failure/{item}"
    serialized = json.dumps(events)
    assert "SECRET-EXCEPTION" not in serialized
    assert "SECRET-PATH" not in serialized
    assert "SECRET-QUERY" not in serialized
    assert get_request_id() is None


def test_stream_failure_preserves_started_status_and_request_id(
    events: list[dict[str, Any]], test_app: AtosApplication
) -> None:
    with TestClient(test_app, raise_server_exceptions=False) as client:
        response = client.get("/stream_failure")
    assert response.status_code == 200  # A response already started cannot become a 500.
    request_id = response.headers["x-request-id"]
    completion = next(event for event in events if event["event"] == "http.request")
    assert completion["request_id"] == request_id
    assert completion["status_code"] == 200
    assert completion["error_type"]
    assert "SECRET-STREAM" not in json.dumps(events)


def test_unknown_route_and_sync_endpoint_are_correlated(
    events: list[dict[str, Any]], test_app: AtosApplication
) -> None:
    with TestClient(test_app) as client:
        missing = client.get("/unknown/SECRET-PATH?secret=SECRET-QUERY")
        sync = client.get("/sync")
    assert missing.status_code == 404
    missing_event = next(
        event for event in events if event.get("request_id") == missing.headers["x-request-id"]
    )
    assert missing_event["route"] == "<unmatched>"
    assert missing_event["status_code"] == 404
    sync_id = sync.headers["x-request-id"]
    assert sync.json() == {"state": sync_id, "context": sync_id}
    assert (
        next(event for event in events if event["event"] == "endpoint.sync")["request_id"]
        == sync_id
    )
    assert "SECRET" not in json.dumps(events)


def test_background_task_retains_request_context(
    events: list[dict[str, Any]], test_app: AtosApplication
) -> None:
    with TestClient(test_app) as client:
        response = client.get("/background")
    background = next(event for event in events if event["event"] == "endpoint.background")
    assert background["request_id"] == response.headers["x-request-id"]
    assert get_request_id() is None


def test_unrecognized_http_method_is_not_logged_verbatim(
    events: list[dict[str, Any]], test_app: AtosApplication
) -> None:
    with TestClient(test_app) as client:
        response = client.request("SECRET-METHOD", "/private/item")
    assert response.status_code == 405
    event = next(event for event in events if event["event"] == "http.request")
    assert event["method"] == "OTHER"
    assert "SECRET-METHOD" not in json.dumps(events)


def test_non_http_scope_is_not_given_a_request_id(events: list[dict[str, Any]]) -> None:
    async def app(scope, receive, send) -> None:
        assert scope == {"type": "lifespan"}
        assert get_request_id() is None

    async def unused(*args):
        raise AssertionError("unexpected ASGI I/O")

    asyncio.run(RequestContextMiddleware(app)({"type": "lifespan"}, unused, unused))
    assert events == []


def test_cancelled_request_resets_context_and_logs_without_a_status(
    events: list[dict[str, Any]],
) -> None:
    async def app(scope, receive, send) -> None:
        assert get_request_id() is not None
        raise asyncio.CancelledError()

    async def unused(*args):
        raise AssertionError("unexpected ASGI I/O")

    async def run() -> None:
        with pytest.raises(asyncio.CancelledError):
            await RequestContextMiddleware(app)({"type": "http", "method": "GET"}, unused, unused)
        assert get_request_id() is None

    asyncio.run(run())
    event = next(event for event in events if event["event"] == "http.request")
    assert event["error_type"] == "CancelledError"
    assert "status_code" not in event
    assert event["route"] == "<unmatched>"


def test_simultaneous_requests_have_isolated_contexts(
    events: list[dict[str, Any]], test_app: AtosApplication
) -> None:
    async def run() -> list[httpx.Response]:
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await asyncio.gather(*(client.get(f"/private/{number}") for number in range(30)))

    responses = asyncio.run(run())
    ids = {response.headers["x-request-id"] for response in responses}
    assert len(ids) == 30
    assert all(
        response.json() == {"state": request_id, "context": request_id}
        for response in responses
        for request_id in [response.headers["x-request-id"]]
    )
    for event_name in ("endpoint.begin", "endpoint.end", "http.request"):
        counts = Counter(event["request_id"] for event in events if event["event"] == event_name)
        assert counts == Counter({request_id: 1 for request_id in ids})
    assert get_request_id() is None


def test_real_api_validation_and_health_include_request_ids(
    events: list[dict[str, Any]], client
) -> None:
    invalid = client.post("/api/v1/backtest", json={"n_flat": -1})
    health = client.get("/api/v1/health")
    assert invalid.status_code == 422
    assert health.status_code == 200
    for response in (invalid, health):
        request_id = response.headers["x-request-id"]
        assert (
            next(event for event in events if event.get("request_id") == request_id)["status_code"]
            == response.status_code
        )


def test_unavailable_health_response_is_correlated(
    events: list[dict[str, Any]], client, tmp_path: Path
) -> None:
    missing = tmp_path / "missing" / "atos.db"
    real_app.dependency_overrides[get_settings] = lambda: Settings(
        data_dir=tmp_path, db_file=missing
    )
    try:
        response = client.get("/api/v1/health")
    finally:
        real_app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 503
    request_id = response.headers["x-request-id"]
    event = next(event for event in events if event.get("request_id") == request_id)
    assert event["status_code"] == 503
    assert event["route"] == "/api/v1/health"
    assert not missing.exists()


def test_journal_failure_is_correlated_without_exception_text(
    events: list[dict[str, Any]], client, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("SECRET-JOURNAL")

    monkeypatch.setattr("atos.services.backtest.JournalStore.replace_for_run", fail)
    response = client.post("/api/v1/backtest", json={"n_flat": 10})
    assert response.status_code == 201
    event = next(event for event in events if event["event"] == "journal.generation_failed")
    assert event["request_id"] == response.headers["x-request-id"]
    assert event["run_id"] == response.json()["run_id"]
    assert event["error_type"] == "RuntimeError"
    assert "SECRET-JOURNAL" not in json.dumps(events)


def test_startup_and_shutdown_events_omit_database_path(
    events: list[dict[str, Any]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path, db_file=tmp_path / "SECRET-PATH.db")
    monkeypatch.setattr("atos.main.get_settings", lambda: settings)
    monkeypatch.setattr("atos.main.migrate", lambda path: 3)
    with TestClient(AtosApplication(lifespan=lifespan)):
        pass
    assert [event["event"] for event in events] == ["application.ready", "application.stopped"]
    assert "SECRET" not in json.dumps(events)


def test_startup_failure_logs_type_without_database_path(
    events: list[dict[str, Any]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path, db_file=tmp_path / "SECRET-PATH.db")
    monkeypatch.setattr("atos.main.get_settings", lambda: settings)

    def fail(path: Path) -> None:
        raise RuntimeError("SECRET-STARTUP")

    monkeypatch.setattr("atos.main.migrate", fail)
    app = AtosApplication(lifespan=lifespan)
    with pytest.raises(RuntimeError, match="SECRET-STARTUP"), TestClient(app):
        pass
    event = next(event for event in events if event["event"] == "application.startup_failed")
    assert event["error_type"] == "RuntimeError"
    assert "request_id" not in event
    assert "SECRET" not in json.dumps(events)
