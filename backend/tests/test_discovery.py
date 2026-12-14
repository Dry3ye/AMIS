from datetime import UTC, datetime, timedelta

import pytest
from atos.db.campaign_repository import JobRepository
from atos.db.connection import managed_connection
from atos.errors import ConflictError
from atos.research.demo import _fixture_csv
from atos.research.discovery import Plan, assess, propose
from atos.research.session_fixtures import mixed_fixture
from atos.services import discovery as d
from atos.services.imports import ImportService
from atos.strat.session.studio import Rule

URL = "/api/v1/discovery"
H = {"X-AMIS-Research": "1"}
P = Plan(name="Gold", dataset_id="gold", candidates=4)


def seed(db):
    ImportService(db).import_csv(
        _fixture_csv(mixed_fixture()),
        dataset_id="gold",
        filename="x.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
        origin="synthetic",
    )


def test_api_history(client, settings):
    seed(settings.db_path)
    assert client.get(URL).status_code == 403
    assert (
        client.post(URL, json={**P.model_dump(), "candidates": 129}, headers=H).status_code == 422
    )
    response = client.post(URL, json=P.model_dump(), headers=H)
    assert response.status_code == 202, response.text
    detail = client.get(URL + "/" + response.json()["id"], headers=H).json()
    assert detail["status"] == "completed", detail
    assert detail["result"]["outcome"] == "Synthetic rehearsal only"
    assert len(detail["rows"]) == 4
    assert len({r["rule"]["trigger"] for r in detail["rows"]}) == 4
    assert client.get(URL, headers=H).json()[0]["status"] == "completed"
    for row in detail["rows"]:
        data = client.get("/api/v1/research/runs/" + row["run_id"]).json()
        assert data["manifest"]["manifest"]["evaluation"]["end"] == detail["inputs"]["cut"]
        assert all(t["entry_time"] < detail["inputs"]["cut"] for t in data["trades"])


def test_cancel_timeout_restart(db_path):
    seed(db_path)
    key = d.submit(db_path, P)
    with pytest.raises(ConflictError):
        d.submit(db_path, P)
    d.recover(db_path)
    assert d.find(db_path, key).status == "interrupted"
    d.resume(db_path, key)
    JobRepository(db_path).request_cancel(key)
    d.execute(db_path, key)
    assert d.find(db_path, key).status == "cancelled"
    assert not d.history(db_path, key)
    key = d.submit(db_path, P)
    with managed_connection(db_path) as conn:
        conn.execute(
            "UPDATE research_jobs SET created_at=? WHERE job_id=?",
            ((datetime.now(UTC) - timedelta(days=2)).isoformat(), key),
        )
    d.execute(db_path, key)
    assert d.find(db_path, key).status == "budget_exhausted"


def test_evolve():
    base = Rule(direction="short", session="London")
    rows = []
    for _ in range(48):
        r, parent = propose(11, base, rows)
        assert (r, parent) == propose(11, base, rows)
        assert r.direction == "short" and r.session == "London"
        rows.append(
            dict(rule_id=r.key, rule=r.model_dump(), score=0.01, reason="eligible", parent=parent)
        )
    assert rows[0]["rule_id"] == base.key
    assert any(r["parent"] == base.key for r in rows)
    assert len({r["rule_id"] for r in rows}) == 48


def test_penalty():
    report = {
        "status": "completed",
        "sessions": {
            "by_name": {"London": {"coverage": 1}, "NewYork": {"coverage": 0.5}},
            "both_session_days": 15,
        },
        "expectancy_r": 0.5,
        "run_id": "a",
        "net_pnl": 40,
        "max_closed_drawdown": 5,
    }
    trades = [
        dict(
            session_date=str(i),
            net_pnl=0.5 + i % 2,
            planned_risk=1,
            spread_cost=0.4,
            slippage_cost=0,
            fees=0,
        )
        for i in range(40)
    ]
    assert assess(P, Rule(), report, trades, "train")["reason"] == "coverage"
    rule = Rule(session="London")
    x = assess(P, rule, report, trades, "train")
    assert x["reason"] == "eligible" and x["adjusted_r"] == pytest.approx(0.8)
    assert (
        assess(P.model_copy(update={"candidates": 128}), rule, report, trades, "train")["score"]
        < x["score"]
    )
    assert assess(P, rule, report, trades[:10], "train")["reason"] == "insufficient"


@pytest.mark.parametrize("passing", [True, False])
def test_only_one_frozen_finalist(db_path, monkeypatch, passing):
    seed(db_path)
    monkeypatch.setattr(d, "scope", lambda *_: {"fixture": False})
    key = d.submit(db_path, P)
    calls = []

    def trial(db, inputs, plan, rule, stage):
        calls.append((stage, rule.key))
        return {
            "rule_id": rule.key,
            "rule": rule.model_dump(),
            "reason": "eligible" if passing else "costs",
            "score": len(calls),
            "trades": 40,
            "stage": stage,
        }

    monkeypatch.setattr(d, "simulate", trial)
    d.execute(db_path, key)
    assert len(calls) == (6 if passing else 4)
    if passing:
        assert calls[-2:] == [("validation", calls[3][1]), ("stress", calls[3][1])]
    assert d.find(db_path, key).trials_used == len(calls)


def test_checkpoint_recovery(db_path, monkeypatch):
    seed(db_path)
    key = d.submit(db_path, P)
    JobRepository(db_path).claim(key)
    first, _ = propose(P.seed, None, [])
    d.record(db_path, key, first, None, 0, "train")
    d.checkpoint(
        db_path,
        key,
        0,
        dict(
            rule_id=first.key,
            rule=first.model_dump(),
            score=None,
            stage="train",
            trades=0,
            reason="insufficient",
        ),
    )
    d.recover(db_path)
    d.resume(db_path, key)
    calls = []

    def trial(db, inputs, plan, rule, stage):
        calls.append(rule.key)
        return dict(
            rule_id=rule.key,
            rule=rule.model_dump(),
            score=None,
            stage=stage,
            trades=0,
            reason="insufficient",
        )

    monkeypatch.setattr(d, "simulate", trial)
    d.execute(db_path, key)
    assert first.key not in calls and len(calls) == 3
    assert len(d.history(db_path, key)) == 4


def test_context_campaign(client, settings):
    seed(settings.db_path)
    response = client.post(URL, json={**P.model_dump(), "explore_context": True}, headers=H)
    assert response.status_code == 202
    detail = client.get(URL + "/" + response.json()["id"], headers=H).json()
    assert detail["status"] == "completed", detail
    assert len(detail["rows"]) == 4
    for row in detail["rows"]:
        rule = row["rule"]
        assert {"bias", "structure", "zone"}.intersection(rule)
        data = client.get("/api/v1/research/runs/" + row["run_id"]).json()
        assert data["manifest"]["manifest"]["rule"] == rule
