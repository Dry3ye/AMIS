"""M6 acceptance tests. No outbound requests or broker permissions."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
import pytest
from atos.db.campaign_repository import JobRepository
from atos.errors import ValidationError
from atos.research.demo import _fixture_csv
from atos.research.pointintime import CompletedBars, PointInTimeView
from atos.research.session_fixtures import mixed_fixture
from atos.research.walkforward import rolling_folds
from atos.services import intelligence as ai
from atos.services.campaigns import CampaignService
from atos.services.imports import ImportService
from atos.services.verification import VerificationService

PATH = "/api/v1/intelligence/threads/session1"
HEAD = {"X-AMIS-Research": "1"}


def test_offline_study_and_replay(client):
    assert client.get(PATH).status_code == 403
    req = {"prompt": "compare", "model": "all"}
    r = client.post(PATH, headers=HEAD, json=req)
    assert r.status_code == 202, r.text
    t = client.get(PATH, headers=HEAD).json()[0]
    assert t["status"] == "complete", t
    assert [x["model"] for x in t["evidence"]] == list(ai.MODELS)
    assert all(x["is_fixture"] for x in t["evidence"])
    assert t["evidence"][-1]["trade_count"] == 10
    assert t["evidence"][-1]["net_pnl"] == pytest.approx(-1.12284)
    assert t["evidence"][-1]["expectancy_r"] == pytest.approx(0.274591)
    assert client.post(PATH, headers=HEAD, json={**req, "model": "auto"}).status_code == 202
    assert client.get(PATH, headers=HEAD).json()[1]["evidence"] == t["evidence"][-1:]
    assert client.post(PATH, headers=HEAD, json={**req, "code": "run"}).status_code == 422


def test_queue_and_cancellation(db_path):
    q = ai.Question(prompt="explore")
    t = ai.submit(db_path, "a", q)
    with pytest.raises(ai.ConflictError):
        ai.submit(db_path, "b", q)
    ai.cancel(db_path, "a", t)
    ai.work(db_path, "a", t, q)
    assert ai.turns(db_path, "a")[0]["status"] == "cancelled"


def test_cloud_permission(db_path, monkeypatch):
    monkeypatch.setenv("ATOS_OPENAI_MODEL", "demo")
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    with pytest.raises(ValidationError):
        ai.submit(db_path, "thread", ai.Question(prompt="run", provider="openai"))


@pytest.mark.parametrize("cloud", [True, False])
def test_tool_roundtrip(monkeypatch, cloud):
    monkeypatch.setenv("ATOS_OLLAMA_MODEL", "demo")
    monkeypatch.setenv("ATOS_OPENAI_MODEL", "demo")
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    q = ai.Question(prompt="test", provider="openai" if cloud else "ollama", cloud_consent=cloud)
    args = {"model": "opening_break", "target_r": "1.5"}
    seen = []

    def reply(self, url, **kwargs):
        seen.append(kwargs["json"])
        assert "place_order" not in str(kwargs)
        if cloud:
            assert kwargs["json"]["store"] is False
            if len(seen) == 1:
                assert kwargs["json"]["tools"][0]["name"] == "run_session"
                output = [
                    {
                        "type": "function_call",
                        "name": "run_session",
                        "arguments": json.dumps(args),
                        "call_id": "f1",
                    }
                ]
            else:
                assert kwargs["json"]["input"][-1]["call_id"] == "f1"
                output = [{"type": "message", "content": [{"type": "output_text", "text": "OK"}]}]
            data = {"status": "completed", "output": output}
        else:
            assert not kwargs["headers"]
            msg = {"role": "assistant", "content": "OK"}
            if len(seen) == 1:
                msg["tool_calls"] = [{"function": {"name": "run_session", "arguments": args}}]
            data = {"message": msg}
        return httpx.Response(200, json=data, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", reply)
    reg = ai.registry_for(q, lambda **kw: kw)
    assert ai.chat(q, [], {"instrument": "XAUUSD", "fixture": True}, reg) == "OK"
    assert len(seen) == 2 and "tools" not in seen[-1]
    with pytest.raises(ValidationError):
        reg.call("run_session", {**args, "model": "place_order"})


def test_snapshots_are_stable():
    source = [1, 2, 3]
    view = PointInTimeView(source)
    source[0] = 42
    view.advance_to(0)
    assert view.series == (1,)
    p = CompletedBars()
    for i in range(550):
        old = p
        p = p.append_bar(i)
        with pytest.raises(IndexError):
            _ = old[i]
    assert p[254:258] == (254, 255, 256, 257)
    assert p[-1] == 549
    with pytest.raises(ValidationError):
        rolling_folds(total_bars=30, train_bars=15, test_bars=5, step_bars=0)


def test_seal_race_and_fixture_identity(db_path):
    ImportService(db_path).import_csv(
        _fixture_csv(mixed_fixture()),
        dataset_id="ds",
        filename="fixture.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        origin="synthetic",
        acknowledge_naive_utc=True,
    )
    q = ai.Question(dataset_id="ds", model="auto", prompt="check")
    turn = ai.submit(db_path, "t", q)
    ai.work(db_path, "t", turn, q)
    assert ai.turns(db_path, "t")[0]["evidence"][0]["is_fixture"]
    svc = CampaignService(db_path)
    for n in ("1", "2"):
        svc.create_campaign(campaign_id=n, hypothesis_id="H-1-v" + n, name="check", phase="confirm")
        svc.enqueue(
            job_id=n,
            campaign_id=n,
            job_type="walk_forward",
            inputs={"dataset_id": "ds", "start": "2026-01-01T00:00Z", "end": "2026-02-01T00:00Z"},
        )

    def race(n):
        try:
            JobRepository(db_path).claim(n)
            return True
        except ValidationError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(race, ("1", "2"))) == 1
    assert not race("1") and not race("2")


def test_no_false_verification(db_path):
    ImportService(db_path).import_csv(
        _fixture_csv(mixed_fixture()),
        dataset_id="ds",
        filename="broker.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=True,
    )
    s = VerificationService(db_path)
    rows = s.bars("ds")
    assert not s.verify_dataset("ds", candidate=rows, reference=rows, reference_source="copy")[
        "promoted"
    ]
    with pytest.raises(ValidationError):
        s.verify_dataset(
            "ds", candidate=[(datetime.now(UTC), 1)], reference=rows, reference_source="x"
        )


def test_variants_have_bounded_arguments():
    reg = ai.registry_for(ai.Question(prompt="new", model="trend_pullback"), lambda **kw: kw)
    assert reg.call("test_trend_pullback", {"threshold": "0.4", "target_r": "2"}) == {
        "model": "trend_pullback",
        "target_r": "2",
        "change": {"trend_efficiency_min": 0.4},
    }
    with pytest.raises(ValidationError):
        reg.call("test_trend_pullback", {"threshold": "0.9", "target_r": "2"})
    with pytest.raises(ValidationError):
        reg.call("test_opening_break", {"threshold": "0.8", "target_r": "2"})


def test_compare_trace_and_reject_duplicates(tmp_path, capsys):
    from atos.research.compare_pine import main

    bars = tmp_path / "bars.csv"
    bars.write_text("timestamp,open,high,low,close\n2026-12-01T08:15:00Z,100,102,99,101\n")
    signals = tmp_path / "signals.csv"
    line = "2026-12-01T08:15:00Z,opening_break,long,101,99,104\n"
    signals.write_text("timestamp,model,side,entry_reference,stop_price,target_price\n" + line)
    args = [str(bars), str(signals), "--instrument", "XAUUSD", "--model", "auto", "--target", "1.5"]
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["mismatch_count"] == 1
    signals.write_text(signals.read_text() + line)
    with pytest.raises(ValidationError, match="duplicate"):
        main(args)
