from datetime import UTC, datetime, timedelta

import pytest
from atos.strat.session import SessionConfig
from atos.strat.session.rules import BarView, ModelContext
from atos.strat.session.studio import Rule, StudioStrategy, generate


def test_identity():
    assert Rule().key == "studio.fa06150b1bb91046"
    seed = Rule(version="v2", confirmation="fvg_retest", wait_bars=6)
    assert all(r.confirmation == "fvg_retest" and r.wait_bars == 6 for r in generate(seed, 0))
    for confirmation, wait in [("none", 3), ("fvg_retest", 2), ("fvg", 1), ("close_break", 25)]:
        with pytest.raises(ValueError):
            Rule(version="v2", confirmation=confirmation, wait_bars=wait)


def sequence(kind="fvg_retest", wait=3, mirror=False):
    strategy = StudioStrategy(
        SessionConfig(instrument_id="XAUUSD"),
        (),
        Rule(version="v2", trigger="rejection", threshold=0, confirmation=kind, wait_bars=wait),
    )
    bars = [BarView(100, 101, 99, 100, 0)]

    def step(ohlc, session="London", skip=0):
        i = len(bars)
        o, h, low, c = ohlc
        if mirror:
            o, h, low, c = 200 - o, 200 - low, 200 - h, 200 - c
        bars.append(BarView(o, h, low, c, i))
        ctx = ModelContext(tuple(bars), (101.0,) * 60, (99.0,) * 60, (100.0,) * 60, i)
        return strategy._window_candidates(
            ctx,
            (session, "day"),
            datetime(2025, 1, 1, tzinfo=UTC) + timedelta(minutes=5 * (i + skip)),
        )

    return step


SWEEP = (100, 101, 98, 99.5)
MOVE = (99.5, 104, 99, 103)
GAP = (103, 105, 102, 104)
TOUCH = (104, 105, 101.5, 102)


@pytest.mark.parametrize("mirror", [True, False])
def test_sequence(mirror):
    step = sequence(mirror=mirror)
    assert not step(SWEEP)
    assert not step(MOVE)
    assert not step(GAP)
    (signal,) = step(TOUCH)
    assert signal.side == ("short" if mirror else "long")
    assert signal.details["waited_bars"] == 3
    assert signal.details["gap_bar"] == 4


@pytest.mark.parametrize("kind", ["engulfing", "close_break", "fvg"])
def test_confirmation(kind):
    step = sequence(kind)
    assert not step(SWEEP)
    result = step(MOVE)
    if kind == "fvg":
        assert not result
        result = step(GAP)
    assert result[0].side == "long"


def test_invalidation():
    for kwargs in ({"skip": 1}, {"session": "NewYork"}):
        step = sequence("close_break")
        assert not step(SWEEP)
        assert not step(MOVE, **kwargs)
    for wait, bar in [(3, (104, 105, 103, 104)), (6, (104, 104, 100, 100))]:
        step = sequence(wait=wait)
        for candle in (SWEEP, MOVE, GAP, bar, TOUCH):
            assert not step(candle)


def test_sequence_api(client):
    h = {"X-AMIS-Research": "1"}
    root = "/api/v1/studio/"
    rule = Rule(version="v2", confirmation="close_break", wait_bars=6, threshold=0)
    assert client.post(
        root + "rules", headers=h, json={"label": "Double", "rule": rule.model_dump()}
    ).json() == [rule.key]
    result = client.post(root + "trial", headers=h, json={"rule_id": rule.key})
    assert result.status_code == 200, result.text
    assert result.json()["trade_count"] > 0
    run = client.get("/api/v1/research/runs/" + result.json()["run_id"]).json()
    assert run["manifest"]["manifest"]["rule"] == rule.model_dump()


def test_exact_boundary_counts_as_touch():
    step = sequence()
    for bar in (SWEEP, MOVE, GAP):
        assert not step(bar)
    assert step(GAP)[0].side == "long"
