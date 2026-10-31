"""Simulation-only proxy and public API tests; no broker connection."""

from __future__ import annotations

import gzip
import json
import threading
from copy import deepcopy
from pathlib import Path
from typing import Any

import httpx
import pytest
from atos.api.deps import get_settings
from atos.config import Settings
from atos.main import app
from atos.mt5_demo_gateway import GatewayServer, empty_snapshot
from atos.services.mt5_demo import demo_snapshot
from fastapi.testclient import TestClient
from pydantic import ValidationError

from test_mt5_demo_gateway import TOKEN, FakeMT5, gateway


def configured(tmp_path: Path, *, url: str = "http://127.0.0.1:8766") -> Settings:
    token_file = tmp_path / "token"
    token_file.write_text(TOKEN + "\n", encoding="ascii")
    return Settings(mt5_demo_gateway_url=url, mt5_demo_gateway_token_file=token_file)


def transport(payload: Any, status: int = 200, **headers: str) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://127.0.0.1:8766/v1/snapshot"
        assert request.method == "GET"
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        assert request.headers["accept-encoding"] == "identity"
        return httpx.Response(status, json=payload, headers=headers)

    return httpx.MockTransport(handle)


def test_not_configured_never_attempts_a_connection(tmp_path: Path) -> None:
    def unexpected(request: httpx.Request) -> httpx.Response:
        raise AssertionError("A disabled gateway must not be contacted")

    current = Settings(data_dir=tmp_path)
    result = demo_snapshot(current, transport=httpx.MockTransport(unexpected))
    assert result.status == "not_configured"
    assert result.reason == "not_configured"
    assert result.account is None and result.quotes == [] and result.positions == []


def test_authenticated_proxy_accepts_only_sanitized_verified_demo_data(tmp_path: Path) -> None:
    settings = configured(tmp_path)
    payload = gateway(FakeMT5()).snapshot()
    result = demo_snapshot(settings, transport=transport(payload))
    assert result.status == "connected"
    assert result.account is not None and result.account.mode == "demo"
    assert result.positions[0].ticket == "9876543210987654321"
    assert result.quotes[0].symbol == "EURUSD"
    assert TOKEN not in result.model_dump_json()


@pytest.mark.parametrize(
    "reason",
    [
        "account_mismatch",
        "account_not_demo",
        "account_trading_enabled",
        "terminal_trading_enabled",
        "external_api_trading_enabled",
        "dll_import_enabled",
    ],
)
def test_proxy_preserves_safe_blocked_status(tmp_path: Path, reason: str) -> None:
    result = demo_snapshot(
        configured(tmp_path), transport=transport(empty_snapshot("blocked", reason))
    )
    assert result.status == "blocked"
    assert result.reason == reason
    assert result.account is None and not result.positions and not result.quotes


def test_invalid_or_missing_token_never_reaches_gateway(tmp_path: Path) -> None:
    settings = configured(tmp_path)
    assert settings.mt5_demo_gateway_token_file is not None
    settings.mt5_demo_gateway_token_file.write_text("invalid-secret", encoding="ascii")
    assert (
        demo_snapshot(settings, transport=transport({})).reason == "gateway_credentials_unavailable"
    )
    settings.mt5_demo_gateway_token_file.unlink()
    assert (
        demo_snapshot(settings, transport=transport({})).reason == "gateway_credentials_unavailable"
    )


def test_transport_errors_auth_errors_and_unexpected_status_do_not_leak_details(
    tmp_path: Path,
) -> None:
    settings = configured(tmp_path)

    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("password=do-not-log", request=request)

    assert (
        demo_snapshot(settings, transport=httpx.MockTransport(fail)).reason == "gateway_unreachable"
    )
    assert demo_snapshot(settings, transport=transport({}, 401)).reason == "gateway_auth_failed"
    assert demo_snapshot(settings, transport=transport({}, 403)).reason == "gateway_auth_failed"
    assert (
        demo_snapshot(settings, transport=transport({}, 302)).reason == "gateway_invalid_response"
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "real",
        "unknown_mode",
        "trading_enabled",
        "terminal_enabled",
        "api_enabled",
        "dll_enabled",
        "numeric_false",
        "numeric_true",
        "blocked_with_data",
        "missing_account",
        "extra_private_field",
        "unknown_reason",
        "nan",
        "oversized_positions",
        "naive_time",
    ],
)
def test_proxy_rejects_bad_or_unverified_payloads(tmp_path: Path, mutation: str) -> None:
    payload = deepcopy(gateway(FakeMT5()).snapshot())
    if mutation == "real":
        payload["account"]["mode"] = "real"
    elif mutation == "unknown_mode":
        payload["account"]["mode"] = "unknown"
    elif mutation == "trading_enabled":
        payload["account"]["account_trading_allowed"] = True
    elif mutation == "terminal_enabled":
        payload["account"]["terminal_trading_allowed"] = True
    elif mutation == "api_enabled":
        payload["account"]["external_api_trading_disabled"] = False
    elif mutation == "dll_enabled":
        payload["account"]["dll_import_allowed"] = True
    elif mutation == "numeric_false":
        payload["account"]["account_trading_allowed"] = 0
    elif mutation == "numeric_true":
        payload["account"]["external_api_trading_disabled"] = 1
    elif mutation == "blocked_with_data":
        payload["status"] = "blocked"
        payload["reason"] = "account_not_demo"
    elif mutation == "missing_account":
        payload["account"] = None
    elif mutation == "extra_private_field":
        payload["account"]["password"] = "secret"
    elif mutation == "unknown_reason":
        payload["reason"] = "private"
    elif mutation == "nan":
        payload["account"]["balance"] = "NaN"
    elif mutation == "oversized_positions":
        payload["positions"] *= 101
    elif mutation == "naive_time":
        payload["captured_at"] = "2025-01-01T12:00:00"
    result = demo_snapshot(configured(tmp_path), transport=transport(payload))
    assert result.reason == "gateway_invalid_response"
    assert result.status == "unavailable"
    assert result.account is None and result.quotes == [] and result.positions == []
    assert "secret" not in result.model_dump_json()


def test_proxy_caps_response_and_rejects_non_json_and_compressed_responses(tmp_path: Path) -> None:
    settings = configured(tmp_path)

    def body_response(
        content: bytes, content_type: str, encoding: str = "identity"
    ) -> httpx.MockTransport:
        return httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                content=content,
                headers={"content-type": content_type, "content-encoding": encoding},
            )
        )

    assert (
        demo_snapshot(
            settings, transport=body_response(b"{" + b"a" * 300_000, "application/json")
        ).reason
        == "gateway_invalid_response"
    )
    assert (
        demo_snapshot(settings, transport=body_response(b"{}", "text/html")).reason
        == "gateway_invalid_response"
    )
    assert (
        demo_snapshot(
            settings, transport=body_response(gzip.compress(b"{}"), "application/json", "gzip")
        ).reason
        == "gateway_invalid_response"
    )
    assert (
        demo_snapshot(settings, transport=body_response(b"not json", "application/json")).reason
        == "gateway_invalid_response"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8766",
        "http://192.168.1.1:8766",
        "http://127.0.0.2:8766",
        "https://127.0.0.1:8766",
        "http://user:pass@127.0.0.1:8766",
        "http://127.0.0.1:8766/path",
        "http://127.0.0.1:8766/?secret=x",
        "http://127.0.0.1:8766/#x",
    ],
)
def test_gateway_url_is_a_literal_loopback_http_origin_only(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(mt5_demo_gateway_url=url)


def test_public_api_is_no_store_and_has_no_order_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/mt5-demo/snapshot")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == empty_snapshot("not_configured", "not_configured")
    assert client.post("/api/v1/mt5-demo/snapshot").status_code == 405
    assert client.post("/api/v1/mt5-demo/order", json={}).status_code in (404, 405)
    paths = client.get("/openapi.json").json()["paths"]
    assert paths["/api/v1/mt5-demo/snapshot"].keys() == {"get"}
    assert not any("/mt5-demo/order" in path for path in paths)


def test_end_to_end_fake_gateway_through_backend_api(client: TestClient, tmp_path: Path) -> None:
    fake = FakeMT5()
    server = GatewayServer(("127.0.0.1", 0), gateway(fake), TOKEN)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    settings = configured(tmp_path, url=f"http://127.0.0.1:{server.server_port}")
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        response = client.get("/api/v1/mt5-demo/snapshot")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        payload = response.json()
        assert payload["status"] == "connected"
        assert payload["account"]["mode"] == "demo"
        assert payload["positions"][0]["ticket"] == "9876543210987654321"
        assert TOKEN not in json.dumps(payload)
        assert "Private Account Name" not in json.dumps(payload)
    finally:
        app.dependency_overrides.pop(get_settings, None)
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
