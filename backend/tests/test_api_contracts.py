"""The generated frontend contract must match the live API.

A stale contract is the exact failure this guards against: the server renames a
field, TypeScript still compiles, and the UI renders `undefined` for a value
that exists. That happened once in the M0-M4 work (`max_drawdown` was guessed
as `max_drawdown_usd`); regenerating and diffing makes it a build error.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = REPO_ROOT / "frontend" / "src" / "contracts.ts"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
from gen_api_contracts import build_contract, load_schema, render  # noqa: E402


@pytest.fixture(scope="module")
def contract() -> dict:
    return build_contract(load_schema())


class TestGeneratedFileIsCurrent:
    def test_contracts_ts_exists(self) -> None:
        assert CONTRACTS.exists(), (
            "frontend/src/contracts.ts is missing; run python scripts/gen_api_contracts.py"
        )

    def test_contracts_ts_matches_the_live_api(self, contract: dict) -> None:
        committed = CONTRACTS.read_text(encoding="utf-8")
        assert committed == render(contract), (
            "frontend/src/contracts.ts is stale. The API shape changed: "
            "run `python scripts/gen_api_contracts.py` and commit the result."
        )


class TestContractContent:
    def test_research_endpoints_are_present(self, contract: dict) -> None:
        paths = {endpoint["path"] for endpoint in contract["endpoints"]}
        for required in (
            "/api/v1/research/datasets",
            "/api/v1/research/runs",
            "/api/v1/research/sessions",
            "/api/v1/research/campaigns",
            "/api/v1/research/tools",
            "/api/v1/research/hypotheses",
        ):
            assert required in paths, required

    def test_every_endpoint_has_a_success_status(self, contract: dict) -> None:
        missing = [
            endpoint["path"]
            for endpoint in contract["endpoints"]
            if endpoint["success_status"] is None
        ]
        assert missing == []

    def test_run_trade_fields_are_pinned(self, contract: dict) -> None:
        # The UI reads these; a rename here must be a build error.
        components = contract["components"]
        properties = {
            name: component.get("properties", {})
            for name, component in components.items()
            if component["kind"] == "object"
        }
        flattened = set()
        for props in properties.values():
            flattened.update(props)
        for field in ("net_pnl", "planned_risk", "session_date", "exit_reason", "gross_pnl"):
            assert field in flattened, f"{field} disappeared from the API surface"

    def test_report_wrapper_is_typed(self, contract: dict) -> None:
        # The report *body* is a versioned document, so OpenAPI describes the
        # wrapper only. The body's keys are pinned by the live-payload test
        # below instead, which is the honest place for a free-form document.
        wrappers = [
            component
            for name, component in contract["components"].items()
            if component["kind"] == "object" and name.startswith("Run")
        ]
        assert wrappers
        assert any("report" in component["properties"] for component in wrappers)


class TestLivePayloadShape:
    """Pin the report keys the UI actually reads, against a real run."""

    def test_report_contains_the_fields_the_ui_reads(self, client) -> None:
        from tests.test_research_api import _import, _run

        _import(client)
        created = _run(client)
        payload = client.get(f"/api/v1/research/runs/{created['run_id']}").json()
        report = payload["report"]["report"]
        for field in (
            "max_closed_drawdown",
            "profit_factor",
            "coverage",
            "net_pnl",
            "gross_pnl",
            "expectancy_r",
        ):
            assert field in report, f"{field} disappeared from the report body"

    def test_trade_rows_match_the_typed_contract(self, client) -> None:
        from tests.test_research_api import _import, _run

        _import(client)
        created = _run(client)
        payload = client.get(f"/api/v1/research/runs/{created['run_id']}").json()
        assert payload["trades"]
        row = payload["trades"][0]
        for field in ("net_pnl", "planned_risk", "session_date", "exit_reason", "gross_pnl"):
            assert field in row, f"{field} disappeared from the trade row"

    def test_there_is_no_live_execution_endpoint(self, contract: dict) -> None:
        # ADR-008 §8 / the brief: no live execution surface exists.
        forbidden = ("order", "execute", "trade/submit", "live")
        for endpoint in contract["endpoints"]:
            path = endpoint["path"].lower()
            assert not any(word in path for word in forbidden), path
