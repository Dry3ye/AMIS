from datetime import UTC, datetime, timedelta

import pytest
from atos.research.execution_costs import ResearchCosts
from atos.research.session_sim import InstrumentEconomics, SizingPolicy, size_quantity

API = "/api/v1"
H = {"X-AMIS-Research": "1"}


@pytest.mark.parametrize("symbol", ["GBPUSD", "EURUSD"])
def test_fx_study(client, symbol):
    start = datetime(2025, 1, 6, tzinfo=UTC)
    content = "timestamp,open,high,low,close\n" + "".join(
        f"{(start + timedelta(minutes=5 * i)).isoformat()},1.201,1.202,1.20,1.201\n"
        for i in range(576)
    )
    client.post(
        API + "/research/datasets",
        json=dict(instrument_id=symbol, dataset_id="fx", filename="test.csv", content=content),
    ).raise_for_status()
    key = client.post(API + "/studio/rules", headers=H, json=dict(rule={}, label="alpha")).json()[0]
    body = dict(
        rule_id=key,
        dataset_id="fx",
        spread_price=0.0001,
        slippage_price=0.00001,
        risk_usd=25,
        fee_per_fill_usd=0.2,
    )
    url = API + "/studio/trial"
    assert client.post(url, headers=H, json=dict(**body, first_day="2025-01-08")).status_code == 422
    ids = []
    for day in ("2025-01-06", "2025-01-07"):
        args = dict(**body, first_day=day, last_day=day)
        run = client.post(url, headers=H, json=args).raise_for_status().json()["run_id"]
        ids.append(run)
        assert client.post(url, headers=H, json=args).json()["run_id"] == run
        chart = API + "/studio/candles/" + run
        assert client.get(chart).status_code == 403
        bars = client.get(chart, headers=H).json()
        assert len(bars) == 288
        assert datetime.fromtimestamp(bars[0][0], UTC).date().isoformat() == day
        manifest = client.get(API + "/research/runs/" + run).json()["manifest"]["manifest"]
        assert manifest["economics"]["multiplier"] == 100000
        assert manifest["sizing"]["risk_usd"] == 25
    assert ids[0] != ids[1]
    forward = client.post(API + "/forward", headers=H, json=dict(**body, provider="csv"))
    assert forward.raise_for_status().json()["sizing"]["risk_usd"] == 25


def test_fixed_fees_do_not_scale_with_quantity():
    quantity, _, risk, reason = size_quantity(
        policy=SizingPolicy(mode="fixed_risk", risk_usd=25),
        economics=InstrumentEconomics("XAUUSD", 0.01, 0.01, 0.01, 1),
        entry_price=100,
        stop_price=99,
        costs=ResearchCosts(fee_per_fill_usd=2),
    )
    assert (quantity, risk, reason) == (21, 25, None)
