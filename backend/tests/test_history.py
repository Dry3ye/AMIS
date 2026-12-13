from datetime import date

import pytest
from atos.data import dukascopy as duk
from atos.errors import ValidationError

HEAD = {"X-AMIS-Research": "1"}
URL = "/api/v1/history/"
BODY = {"instrument": "XAUUSD", "start": "2025-01-06", "end": "2025-01-07"}


def sample(side):
    base = 100 if side == "bid" else 101
    return (
        "timestamp,open,high,low,close,volume\n"
        + "".join(
            f"2025-01-06T00:{i:02}:00Z,{base},{base + 1},{base - 1},{base},{int(i != 6)}\n"
            for i in range(15)
            if i != 8 or side == "bid"
        )
    ).encode()


def test_history(client, monkeypatch):
    calls = []

    def remote(symbol, start, end, side):
        calls.append((symbol, side))
        return sample(side)

    monkeypatch.setattr(duk, "fetch", remote)

    def send(action="step", **kwargs):
        return client.post(URL + action, json={**BODY, **kwargs}, headers=HEAD)

    assert client.post(URL + "step", json=BODY).status_code == 403
    assert send(instrument="other").status_code == 422
    assert send("import", revision="0" * 64).status_code == 409
    assert send().json()["completed"] == 1
    assert send().json()["completed"] == 2
    preview = send().json()
    assert preview["ready"] and preview["rows"] == 2 and preview["partial"] == 1
    assert preview["unmatched"] == 1 and preview["median_spread"] == 1
    assert send().json() == preview
    assert send("import", revision="0" * 64).status_code == 409
    assert client.get("/api/v1/research/datasets").json() == []
    saved = send("import", revision=preview["revision"])
    assert saved.status_code == 201, saved.text
    assert saved.json()["checksum"] == preview["checksum"]
    spec = saved.json()["spec"]
    assert spec["origin"] == "imported" and spec["provider_symbol"] == "xauusd"
    assert spec["price_basis"] == "mid" and spec["source"] == "dukascopy_mid_estimate"
    assert send("import", revision=preview["revision"]).status_code == 409
    assert calls == [("xauusd", "bid"), ("xauusd", "ask")]
    audit = client.get(URL + "audit", params={"dataset_id": preview["dataset_id"]}, headers=HEAD)
    assert audit.json()["flat"] == 0


def test_malformed_and_ranges():
    a = date(2025, 1, 6)
    b = date(2025, 1, 7)
    raw = sample("ask")
    for broken in (
        raw.replace(b"101", b"nan"),
        raw.replace(b"00:01:", b"00:00:"),
        raw.replace(b"Z", b""),
    ):
        with pytest.raises(ValidationError):
            duk.parse(broken, a, b)
    with pytest.raises(ValidationError):
        duk.Window(instrument="US30", start=b, end=a).chunks()
    chunks = duk.Window(instrument="US100", start="2024-01-01", end="2025-01-01").chunks()
    assert len(chunks) == 27 and sum((y - x).days for x, y in chunks) == 366


def test_resume_after_outage_and_detect_cache_corruption(client, settings, monkeypatch):
    from atos.db.connection import managed_connection

    calls = []

    def remote(symbol, start, end, side):
        calls.append(side)
        if len(calls) == 2:
            raise ValidationError("Temporary outage")
        return sample(side)

    monkeypatch.setattr(duk, "fetch", remote)

    def send():
        return client.post(URL + "step", json=BODY, headers=HEAD)

    assert send().status_code == 200
    assert send().status_code == 422
    assert send().json()["completed"] == 2
    assert calls == ["bid", "ask", "ask"]
    with managed_connection(settings.db_path) as conn:
        conn.execute("UPDATE history_parts SET checksum='corrupt'")
    assert send().status_code == 409
    assert client.get("/api/v1/research/datasets").json() == []
