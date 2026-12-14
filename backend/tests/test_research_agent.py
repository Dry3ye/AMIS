"""Core checks run without optional packages. No network or model credentials."""

import json
from types import SimpleNamespace

import pytest
from atos.research import agent
from atos.research.discovery import Plan
from atos.services import discovery as d
from atos.strat.session.studio import Rule

H = {"X-AMIS-Research": "1"}
URL = "/api/v1/discovery"


def test_ai_requires_explicit_opt_in(client, monkeypatch):
    monkeypatch.setattr(
        d, "capabilities", lambda: dict(missing=[], providers=["offline", "openai"])
    )
    q = dict(dataset_id="a", name="test", provider="openai")
    assert client.get(URL + "/capabilities").status_code == 403
    assert client.get(URL + "/capabilities", headers=H).json()["missing"] == []
    for extra, reason in [
        ({}, "Enable AI"),
        (dict(ai=True), "Approve sharing"),
        (dict(ai=True, cloud_consent=True, candidates=4), "at least five"),
        (dict(ai=True, capital=1), "Risk must exceed"),
    ]:
        response = client.post(URL, headers=H, json={**q, **extra})
        assert response.status_code == 422 and reason in response.text
    monkeypatch.setattr(d, "capabilities", lambda: dict(missing=["optuna"], providers=["offline"]))
    assert "amis.sh --ai" in client.post(URL, headers=H, json=dict(**q, ai=True)).text


def test_advice_payload_and_resume(monkeypatch):
    a = object.__new__(agent.Agent)
    a.plan = Plan(name="test", dataset_id="private", ai=True, provider="ollama")
    a.base = None
    a.profile = {"regime": "down"}
    a.symbol = "GBPUSD"
    calls = []

    def draft(idea):
        calls.append(idea)
        return SimpleNamespace(rule=Rule(trigger="breakout"))

    monkeypatch.setattr(agent.ideas, "draft", draft)
    monkeypatch.setattr(agent, "options", lambda *_: [(Rule(), "local", None)])
    rows = [dict(rule_id="private", rule={}, score=-1.0, run_id="secret") for _ in range(4)]
    state = dict(rows=rows, resumed=False)
    assert a.generate(state)["pool"][0][1] == "ollama"
    assert a.generate(dict(state, resumed=True))["pool"][0][1] == "local"
    a.plan = a.plan.model_copy(update={"provider": "offline"})
    assert a.generate(state)["pool"][0][1] == "local"
    assert len(calls) == 1
    assert "private" not in calls[0].notes and "secret" not in calls[0].notes
    assert len(json.loads(calls[0].notes)["examples"]) == 4


@pytest.mark.skipif(bool(d.capabilities()["missing"]), reason="Optional AI environment")
def test_offline_search(db_path):
    from atos.research.demo import _fixture_csv
    from atos.research.session_fixtures import mixed_fixture
    from atos.services.imports import ImportService

    ImportService(db_path).import_csv(
        _fixture_csv(mixed_fixture()[:1500]),
        dataset_id="test",
        filename="sample.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
        origin="synthetic",
    )
    plan = Plan(name="offline", dataset_id="test", ai=True, candidates=10, parallel=True)
    key = d.submit(db_path, plan)
    d.execute(db_path, key)
    rows = d.history(db_path, key)
    job = d.find(db_path, key)
    assert job.status == "completed" and len(rows) == 10
    assert len({r["rule_id"] for r in rows}) == 10
    assert all(r["stage"] == "train" for r in rows)
    assert all(r["agent"]["profile"]["bars"] == job.inputs["train_bars"] for r in rows)
    assert rows[-1]["agent"]["tracking"]
    assert (db_path.parent / "ai-tracking" / "experiments.db").exists()
