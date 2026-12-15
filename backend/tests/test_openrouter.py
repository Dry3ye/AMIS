"""Free-only OpenRouter transport; requests are mocked and no real API key is used."""

import json

import httpx
import pytest
from atos.errors import ValidationError
from atos.main import app
from atos.research.pine.models import Proposal
from atos.services import pine_ai
from fastapi.testclient import TestClient

SOURCE = """//@version=6
strategy("Provider test", initial_capital=1000)
if close > open
    strategy.entry("L", strategy.long, qty=1)
"""
OUTPUT = {
    "interpretation": "Try a stricter entry condition.",
    "candidates": [
        {
            "label": "Rising close",
            "hypothesis": "Require confirmation from the previous close.",
            "edits": [
                {"find": "if close > open", "replace": "if close > open and close > close[1]"}
            ],
        }
    ],
}


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-only-placeholder")
    monkeypatch.delenv("ATOS_OPENROUTER_MODEL", raising=False)
    return monkeypatch


def test_free_router_request_and_resolved_model_are_recorded(key):
    calls = []

    def post(self, url, **kwargs):
        calls.append(url)
        assert url == "https://openrouter.ai/api/v1/chat/completions"
        payload = kwargs["json"]
        assert payload["model"] == "openrouter/free"
        assert payload["reasoning"] == {"max_tokens": 1024}
        schema = payload["response_format"]["json_schema"]["schema"]
        assert schema["properties"]["candidates"]["maxItems"] == 1
        assert schema["$defs"]["Candidate"]["properties"]["edits"]["maxItems"] == 3
        assert payload["provider"]["max_price"] == {"prompt": 0, "completion": 0, "request": 0}
        assert payload["provider"]["require_parameters"]
        assert payload["response_format"]["type"] == "json_schema"
        assert "models" not in payload and "plugins" not in payload
        assert kwargs["headers"]["Authorization"] == "Bearer test-only-placeholder"
        assert set(json.loads(payload["messages"][1]["content"])) == {"source", "goal"}
        return httpx.Response(
            200,
            json={
                "model": "example/free-model:free",
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(OUTPUT)}}],
            },
            request=httpx.Request("POST", url),
        )

    key.setattr(httpx.Client, "post", post)
    result = pine_ai.propose(SOURCE, "Test entry changes", "openrouter", True)
    assert result["provider"] == "openrouter"
    assert result["resolved_model"] == "example/free-model:free"
    assert result["candidates"][0]["origin"] == "openrouter"
    assert len(calls) == 1


@pytest.mark.parametrize("consent,has_key", [(False, True), (True, False)])
def test_no_source_sent_without_consent_and_key(key, consent, has_key):
    if not has_key:
        key.delenv("OPENROUTER_API_KEY")
    key.setattr(httpx.Client, "post", lambda *a, **k: pytest.fail("Unexpected network request"))
    with pytest.raises(ValidationError, match="consent"):
        pine_ai.propose(SOURCE, "Test", "openrouter", consent)


@pytest.mark.parametrize(
    "model", ["openrouter/auto", "openai/example-model", "example/free:free:online"]
)
def test_paid_models_and_paid_routing_are_rejected_before_network(key, model):
    key.setenv("ATOS_OPENROUTER_MODEL", model)
    key.setattr(httpx.Client, "post", lambda *a, **k: pytest.fail("Unexpected network request"))
    with pytest.raises(ValidationError, match="free-only"):
        pine_ai.propose(SOURCE, "Test", "openrouter", True)


@pytest.mark.parametrize("status", [401, 402, 403, 404, 429, 503])
def test_provider_errors_never_trigger_paid_fallback_or_leak_key(key, status):
    calls = []

    def post(self, url, **kwargs):
        calls.append(url)
        return httpx.Response(
            status,
            json={"error": {"message": "Provider detail not echoed"}},
            request=httpx.Request("POST", url),
        )

    key.setattr(httpx.Client, "post", post)
    with pytest.raises(ValidationError) as exc:
        pine_ai.propose(SOURCE, "Test", "openrouter", True)
    assert str(status) in str(exc.value)
    assert "paid model" in str(exc.value)
    assert "test-only-placeholder" not in str(exc.value)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "content,finish", [(json.dumps(OUTPUT), "length"), ("not JSON", "stop"), (None, "stop")]
)
def test_invalid_or_truncated_drafts_fail_closed(key, content, finish):
    key.setattr(
        httpx.Client,
        "post",
        lambda self, url, **k: httpx.Response(
            200,
            json={"choices": [{"finish_reason": finish, "message": {"content": content}}]},
            request=httpx.Request("POST", url),
        ),
    )
    with pytest.raises(
        ValidationError, match="output-token limit" if finish == "length" else "invalid JSON"
    ):
        pine_ai.propose(SOURCE, "Test", "openrouter", True)


def test_explicit_free_model_and_provider_capabilities(key):
    key.setenv("ATOS_OPENROUTER_MODEL", "example/model:free")

    def post(self, url, **kwargs):
        assert kwargs["json"]["model"] == "example/model:free"
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(OUTPUT)}}]
            },
            request=httpx.Request("POST", url),
        )

    key.setattr(httpx.Client, "post", post)
    assert pine_ai.propose(SOURCE, "Test", "openrouter", True)["candidates"]
    assert Proposal(source=SOURCE, provider="openrouter").provider == "openrouter"
    result = TestClient(app).get(
        "/api/v1/pine-workbench/capabilities", headers={"X-AMIS-Research": "1"}
    )
    assert "openrouter" in result.json()["providers"]
    key.delenv("OPENROUTER_API_KEY")
    assert "openrouter" not in pine_ai.providers()


def test_timeout_has_actionable_error_without_retry(key):
    def post(self, url, **kwargs):
        raise httpx.ReadTimeout("private provider detail")

    key.setattr(httpx.Client, "post", post)
    with pytest.raises(ValidationError, match="drafting timed out") as exc:
        pine_ai.propose(SOURCE, "Test", "openrouter", True)
    assert "private provider detail" not in str(exc.value)


def test_router_rejects_multiple_candidates_even_if_schema_is_ignored(key):
    output = {**OUTPUT, "candidates": OUTPUT["candidates"] * 2}
    key.setattr(
        httpx.Client,
        "post",
        lambda self, url, **k: httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(output)}}]
            },
            request=httpx.Request("POST", url),
        ),
    )
    with pytest.raises(ValidationError, match="one concise candidate"):
        pine_ai.propose(SOURCE, "Test", "openrouter", True)
