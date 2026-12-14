import sqlite3

import pytest
from atos.errors import ValidationError
from atos.research.demo import _fixture_csv
from atos.research.discovery import Plan
from atos.research.session_fixtures import mixed_fixture
from atos.services import atlas
from atos.services import discovery as d
from atos.services.imports import ImportService

URL = "/api/v1/discovery"
H = {"X-AMIS-Research": "1"}


@pytest.fixture()
def index(tmp_path, monkeypatch):
    monkeypatch.setenv("ATOS_ATLAS_ROOT", str(tmp_path))
    (tmp_path / "local").mkdir()
    path = tmp_path / "local/atlas.sqlite"
    db = sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE files(id,name,kind,repo,path,terms,tags,sha256,paired);
    CREATE TABLE sources(repo,commit_hash);
    CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,name,body);
    INSERT INTO sources VALUES('author/demo','abc');
    INSERT INTO files VALUES('a','Sweep','Strategy','demo','a','MIT','','123',null),
    ('b','Engulfing','Indicator','demo','b','MIT','','456',null);
    INSERT INTO search VALUES('a','Sweep','liquidity sweep strategy.entry("L")'),
    ('b','Engulfing','momentum engulfing');
    """)
    db.close()
    return path


def test_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("ATOS_ATLAS_ROOT", str(tmp_path))
    with pytest.raises(ValidationError):
        atlas.search("sweep", "", 0)
    assert not (tmp_path / "local").exists()


def test_read(client, index):
    route = URL + "/atlas/search?q=liquidity%20sweep"
    assert client.get(route).status_code == 403
    assert client.get(route, headers=H).json()[0]["commit_hash"] == "abc"
    assert client.get(route + "&kind=Indicator", headers=H).json() == []
    assert atlas.search("OR *", "", 0) == []
    for keys in [["a", "a"], ["missing"]]:
        with pytest.raises(ValidationError):
            atlas.blend(keys)
    assert atlas.blend(["b", "a"])["rule"]["trigger"] == "momentum"


def load(db):
    for symbol in ["XAUUSD", "US30", "US100"]:
        ImportService(db).import_csv(
            _fixture_csv(mixed_fixture()),
            dataset_id=symbol.lower(),
            filename=symbol + ".csv",
            instrument_id=symbol,
            timeframe="5m",
            acknowledge_naive_utc=False,
            origin="synthetic",
        )


def test_atlas_campaign(client, settings, index):
    load(settings.db_path)
    draft = client.get(URL + "/atlas/blend?ids=a&ids=b", headers=H).json()
    assert draft["rule"]["confirmation"] == "engulfing"
    assert draft["rule"]["trigger"] == "rejection"
    plan = dict(
        name="Test",
        dataset_id="xauusd",
        candidates=4,
        atlas_ids=["a", "b"],
        atlas_digest=draft["digest"],
        markets=[
            dict(dataset_id=k, spread_price=0.2, slippage_price=0.1, fee_per_fill_usd=0.02)
            for k in ["us30", "us100"]
        ],
    )
    with pytest.raises(ValidationError):
        d.submit(settings.db_path, Plan(**{**plan, "atlas_digest": "0" * 64}))
    response = client.post(URL, json=plan, headers=H)
    assert response.status_code == 202, response.text
    index.unlink()
    result = client.get(URL + "/" + response.json()["id"], headers=H).json()
    assert result["status"] == "completed", result["error"]
    assert result["inputs"]["atlas"] == draft
    assert len(result["rows"]) == 4
    assert result["rows"][0]["rule"] == draft["rule"]
    for row in result["rows"]:
        assert [m["instrument"] for m in row["markets"]] == ["XAUUSD", "US30", "US100"]
        assert len({m["run_id"] for m in row["markets"]}) == 3
    assert result["result"]["outcome"] == "Synthetic rehearsal only"


def test_gate():
    a = dict(reason="eligible", score=0.01)
    b = dict(reason="coverage", score=0.3)
    assert d.combine([a, b])["reason"] == "coverage"
    assert d.combine([a, b])["score"] == 0.01
    assert d.combine([a, dict(reason="insufficient", score=None)])["score"] is None


def test_indicators():
    from atos.strat.session.studio import Rule, indicator_gate

    sma = Rule(average="sma20")
    assert indicator_gate(sma, [3] * 19, 4, True)
    assert not indicator_gate(sma, [3] * 18, 4, True)
    assert not indicator_gate(sma, [3] * 19, 4, False)
    rsi = Rule(oscillator="cutler14")
    assert indicator_gate(rsi, list(range(14)), 14, False)
    assert indicator_gate(rsi, list(range(14, 0, -1)), 0, True)
    assert not indicator_gate(rsi, [3] * 14, 3, True)
    both = Rule(average="sma20", oscillator="cutler14")
    assert not indicator_gate(both, list(range(19)), 19, False)
    assert indicator_gate(both, [1] * 5 + list(range(100, 86, -1)), 86, True)


def test_frozen_across_markets(db_path, monkeypatch):
    load(db_path)
    original = d.scope

    def context(db, q):
        return {**original(db, q), "fixture": False}

    monkeypatch.setattr(d, "scope", context)
    keys = []

    def run(db, inputs, plan, rule, stage):
        keys.append((rule.key, stage, inputs["cut"], plan.dataset_id))
        i = (len(keys) - 1) // 2
        score = (
            ([0.2, 0.3, 0.4, 0.8] if plan.dataset_id == "us30" else [0.9, 0.8, 0.7, 0.1])[i]
            if i < 4
            else 0.2
        )
        return dict(
            rule_id=rule.key,
            rule=rule.model_dump(),
            stage=stage,
            reason="eligible",
            trades=45,
            score=score,
        )

    monkeypatch.setattr(d, "simulate", run)
    plan = Plan.model_validate(
        dict(
            name="test",
            dataset_id="xauusd",
            candidates=4,
            markets=[
                dict(dataset_id="us30", spread_price=0.2, slippage_price=0.1, fee_per_fill_usd=0)
            ],
        )
    )
    key = d.submit(db_path, plan)
    d.execute(db_path, key)
    assert len({k[2] for k in keys}) == 1
    assert [k[1] for k in keys] == ["train"] * 8 + ["validation"] * 2 + ["stress"] * 2
    assert all(k[0] == keys[4][0] for k in keys[8:])
