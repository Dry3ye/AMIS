import time

import pytest
from atos.forward_feed import poll
from atos.research.demo import _fixture_csv
from atos.research.session_fixtures import mixed_fixture
from atos.services.imports import ImportService

URL = "/api/v1/forward"
H = {"X-AMIS-Research": "1"}


@pytest.fixture()
def run(client, settings):
    ImportService(settings.db_path).import_csv(
        _fixture_csv(mixed_fixture()[:500]),
        dataset_id="gold",
        filename="gold.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
        origin="synthetic",
    )
    rule = client.post(
        "/api/v1/studio/rules", headers=H, json={"label": "test", "rule": {}}
    ).json()[0]
    result = client.post(URL, headers=H, json=dict(rule_id=rule, dataset_id="gold", provider="csv"))
    assert result.is_success, result.text
    return result.json()


def test_activation(client, run, monkeypatch):
    assert client.get(URL).status_code == 403
    assert run["fixture"] and sum(w["bars"] for w in run["windows"]) == 500
    url = URL + "/" + run["id"]
    t = run["starts_at"]
    bar = dict(ts=t, open=2400, high=2401, low=2399, close=2400)

    def send(*bars, symbol="XAUUSD"):
        return client.post(
            url + "/bars", headers=H, json=dict(instrument=symbol, provider="csv", bars=bars)
        )

    assert send(bar).is_error
    monkeypatch.setattr(time, "time", lambda: t + 1200)
    assert send(bar, symbol="US30").status_code == 409
    for bad in [dict(bar, ts=t - 300), dict(bar, ts=t + 1), dict(bar, high=1)]:
        assert send(bad).is_error
    assert send(bar, bar).is_error
    result = send(bar).json()
    assert result["evaluation"]["stage"] == "excluded"
    assert client.get(url, headers=H).json()["paper"]["evaluation"] == result["evaluation"]
    assert send(bar).json() == result
    assert send(dict(bar, close=2401)).status_code == 409
    assert send(dict(bar, ts=t + 600)).json()["gaps"] == 1
    assert send(dict(bar, ts=t + 300)).status_code == 409
    assert client.get(URL, headers=H).json()[0]["paper"]["bars"] == 2
    assert client.post(url + "/stop", headers=H).json()["state"] == "stopped"
    assert send(bar).status_code == 409


def test_csv_restart(client, run, tmp_path, monkeypatch):
    from datetime import UTC, datetime

    t = run["starts_at"]
    monkeypatch.setattr(time, "time", lambda: t + 600)
    path = tmp_path / "live.csv"
    path.write_text(
        "instrument,timestamp,open,high,low,close\n"
        + "".join(
            f"XAUUSD,{datetime.fromtimestamp(t + i * 300, UTC).isoformat()},2400,2402,2399,2401\n"
            for i in range(3)
        )
    )
    client.headers.update(H)
    url = URL + "/" + run["id"]
    assert poll(client, url, path)
    assert poll(client, url, path)
    assert client.get(url).json()["paper"]["bars"] == 2


def test_replay_matches_one_batch_and_freezes_prior_decisions(client, run, monkeypatch):
    from datetime import UTC, datetime

    t = run["starts_at"]
    stamp = datetime.fromtimestamp(t, UTC)
    future = mixed_fixture(start=stamp.replace(hour=0, minute=0, second=0))
    bars = [
        dict(ts=int(b.timestamp.timestamp()), open=b.open, high=b.high, low=b.low, close=b.close)
        for b in future
        if b.timestamp.timestamp() >= t
    ][:900]
    monkeypatch.setattr(time, "time", lambda: bars[-1]["ts"] + 300)
    url = URL + "/" + run["id"]

    def send(part):
        data = dict(provider="csv", instrument="XAUUSD", bars=part)
        return client.post(url + "/bars", headers=H, json=data).raise_for_status().json()

    send(bars[:450])
    result = send(bars[450:])
    from atos.api.forward import Candle, simulate

    assert result["ledger"] == simulate(run, [Candle(**b).bar() for b in bars])["ledger"]
    assert result["trades"] > 0
    assert run["windows"][0]["decision"] == "train"
    assert run["windows"][1]["prior_trades"] == run["windows"][0]["trades"]


def test_mt5_read_only(monkeypatch):
    from types import SimpleNamespace

    from atos.forward_feed import read_mt5

    events = []
    fake = SimpleNamespace(
        initialize=lambda: True,
        symbol_select=lambda s, on: s == "XAUUSD",
        TIMEFRAME_M5=5,
        shutdown=lambda: events.append("shutdown"),
        copy_rates_range=lambda *args: [
            dict(time=t, open=10, high=11, low=8, close=9) for t in [300, 600]
        ],
    )
    monkeypatch.setattr("atos.forward_feed.importlib.import_module", lambda name: fake)
    assert read_mt5("XAUUSD", 300, 600, 0.5) == [
        dict(ts=300, open=10.5, high=11.5, low=8.5, close=9.5)
    ]
    assert events == ["shutdown"]


def test_saved_review(client, run):
    url = URL + "/" + run["id"]
    client.post(url + "/stop", headers=H).raise_for_status()
    assert client.post(url + "/evaluate").status_code == 403
    result = client.post(url + "/evaluate", headers=H).raise_for_status().json()
    assert result["stage"] == "excluded"
    assert client.post(url + "/evaluate", headers=H).json() == result
    saved = client.get(url, headers=H).json()
    assert saved["state"] == "stopped"
    assert saved["paper"] == {"evaluation": result}
