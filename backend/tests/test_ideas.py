import json
from pathlib import Path

import httpx
import pytest
from atos.errors import ValidationError
from atos.services import ideas
from atos.strat.session.studio import Rule

H = {"X-AMIS-Research": "1"}
URL = "/api/v1/ideas/"
DRAFT = {
    "name": "Follow",
    "interpretation": "Use completed closes.",
    "rule": Rule().model_dump(),
    "evidence": ["Close above prior"],
    "assumptions": [],
    "questions": [],
    "unsupported": [],
}


def test_sources(client, monkeypatch):
    assert ideas.canonical("https://youtu.be/12345678901?tracking=2")[0].endswith("v=12345678901")
    assert ideas.canonical("https://www.instagram.com/reel/abcde/?igsh=12") == (
        "https://www.instagram.com/reel/abcde/",
        False,
    )
    for url in (
        "http://127.0.0.1",
        "https://youtube.com.example.com/watch?v=12345678901",
        "https://instagram.com@localhost/reel/abcde",
        "file:///tmp",
    ):
        with pytest.raises(ValidationError):
            ideas.canonical(url)
    monkeypatch.setattr(ideas, "find_spec", lambda _: True)

    def fake(cmd, **kwargs):
        assert cmd[-1] == "https://www.youtube.com/watch?v=12345678901"
        assert "--ignore-config" in cmd and "--no-cookies" in cmd
        (Path(kwargs["cwd"]) / "clip.en.json3").write_text(
            json.dumps({"events": [{"tStartMs": 2000, "segs": [{"utf8": "Close above"}]}]})
        )

    monkeypatch.setattr(ideas.subprocess, "run", fake)
    result = client.post(
        URL + "source", headers=H, json={"url": "https://youtube.com/shorts/12345678901?foo=1"}
    )
    assert result.text == "[2s] Close above"


def test_no_cloud_without_consent(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "example")
    monkeypatch.setenv("ATOS_OPENAI_MODEL", "test")
    assert client.get(URL + "options").status_code == 403
    assert (
        client.post(
            URL + "draft", headers=H, json={"provider": "openai", "notes": "long"}
        ).status_code
        == 422
    )
    assert client.post(URL + "transcribe?ext=mp4", headers=H, content=b"test").status_code == 422


@pytest.mark.parametrize("provider", ["openai", "ollama"])
def test_draft_and_blockers(client, monkeypatch, provider):
    monkeypatch.setenv("OPENAI_API_KEY", "example")
    monkeypatch.setenv("ATOS_OPENAI_MODEL", "test")
    monkeypatch.setenv("ATOS_OLLAMA_MODEL", "test")
    draft = DRAFT.copy()

    def fake(self, url, **kwargs):
        payload = kwargs["json"]
        assert "tools" not in payload
        if provider == "openai":
            assert not payload["store"] and payload["text"]["format"]["strict"]
            result = {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": json.dumps(draft)}],
                    }
                ],
            }
        else:
            assert "127.0.0.1" in url and not kwargs["headers"]
            result = {"message": {"content": json.dumps(draft)}}
        return httpx.Response(200, json=result, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", fake)

    def submit():
        return client.request(
            "POST",
            URL + "draft",
            headers=H,
            json={"provider": provider, "cloud_consent": True, "notes": "Test"},
        )

    assert submit().json()["rule"]["trigger"] == "momentum"
    draft["rule"] = Rule(version="v2", confirmation="fvg_retest", wait_bars=6).model_dump()
    assert submit().json()["rule"]["confirmation"] == "fvg_retest"
    draft["rule"] = Rule(bias="H1", structure="bos", management="half_be").model_dump()
    assert submit().json()["rule"] == draft["rule"]
    draft["unsupported"] = ["FVG midpoint limit"]
    assert submit().json()["rule"] is None
    draft["rule"] = {"python": "run()"}
    assert submit().status_code == 422
