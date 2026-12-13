from atos.strat.session.studio import Rule, generate

H = {"X-AMIS-Research": "1"}
URL = "/api/v1/studio/"


def test_studio(client):
    assert client.get(URL + "rules").status_code == 403

    def post(path, **data):
        return client.post(URL + path, json=data, headers=H)

    assert post("rules", label="bad", rule={"python": "pass"}).status_code == 422
    ids = post("rules", label="idea", rule={}, generation=0).json()
    assert len(set(ids)) == 5
    assert post("rules", label="again", rule={}, generation=0).json() == ids
    rows = client.get(URL + "rules", headers=H).json()
    assert len(rows) == 5 and rows[0]["parent_id"] == ids[0]
    result = post("trial", rule_id=ids[0])
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["trade_count"] > 0 and data["is_fixture"]
    assert post("trial", rule_id=ids[0]).json() == data
    assert post("trial", rule_id=ids[1]).json()["run_id"] != data["run_id"]
    assert post("trial", rule_id=ids[0], spread_price=1).json()["run_id"] != data["run_id"]


def test_generation():
    seed = Rule(direction="short", session="NewYork", target_r=2)
    assert generate(seed, 0) == generate(seed, 0)
    assert all(
        r.direction == "short" and r.session == "NewYork" and r.target_r == 2
        for r in generate(seed, 1)
    )


def test_import_and_export(client, settings):
    from atos.research.demo import _fixture_csv
    from atos.research.session_fixtures import mixed_fixture
    from atos.services.imports import ImportService

    ImportService(settings.db_path).import_csv(
        _fixture_csv(mixed_fixture()),
        dataset_id="ds",
        filename="x.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
        origin="synthetic",
    )
    keys = client.post(
        URL + "rules",
        json={"label": "Demo", "rule": {"direction": "long", "session": "London"}, "generation": 1},
        headers=H,
    ).json()
    for key in keys:
        result = client.post(URL + "trial", json={"rule_id": key, "dataset_id": "ds"}, headers=H)
        assert result.status_code == 200, result.text
        data = result.json()
        assert data["is_fixture"] and data["dataset_id"] == "ds"
        run = client.get("/api/v1/research/runs/" + data["run_id"])
        assert run.status_code == 200, run.text
        assert run.json()["manifest"]["manifest"]["rule"]["session"] == "London"
        for trade in run.json()["trades"]:
            assert trade["side"] == "long" and trade["session_name"] == "London"
            assert trade["entry_time"] > trade["signal_time"]


def test_trigger_directions_and_ambiguous_rejection():
    from atos.strat.session import SessionConfig
    from atos.strat.session.rules import BarView, ModelContext
    from atos.strat.session.studio import StudioStrategy

    def match(trigger, bar, **filters):
        rule = Rule(trigger=trigger, threshold=0, **filters)
        strategy = StudioStrategy(SessionConfig(instrument_id="XAUUSD"), (), rule)
        ctx = ModelContext((bar,), (101.0,) * 60, (99.0,) * 60, (100.0,) * 60, 1)
        return [x.side for x in strategy._candidates(ctx)]

    high = BarView(100, 103, 100, 102, 1)
    low = BarView(100, 100, 97, 98, 1)
    for trigger in ("momentum", "breakout"):
        assert match(trigger, high) == ["long"]
        assert match(trigger, low) == ["short"]
        assert match(trigger, high, direction="short") == []
        assert match(trigger, high, location="value") == []
    assert match("reversion", high, location="value") == ["short"]
    assert match("reversion", low, location="extension") == []
    assert match("rejection", BarView(100, 100, 98, 99.5, 1)) == ["long"]
    assert match("rejection", BarView(100, 102, 98, 99.5, 1)) == []
