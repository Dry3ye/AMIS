"""The `research` CLI commands, exercised on a real persisted run."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from atos.cli import main
from atos.research.demo import _fixture_csv
from atos.research.session_fixtures import mixed_fixture
from atos.services.imports import ImportService
from atos.services.session_backtest import SessionRunRequest, SessionRunService
from atos.strat.session import SessionConfig


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> dict:
    directory = tmp_path_factory.mktemp("research-cli")
    db_path = directory / "atos.db"
    ImportService(db_path).import_csv(
        _fixture_csv(mixed_fixture()),
        dataset_id="ds.cli",
        filename="xau.csv",
        instrument_id="XAUUSD",
        timeframe="5m",
        acknowledge_naive_utc=False,
        origin="synthetic",
    )
    result = SessionRunService(db_path).run(
        SessionRunRequest(
            instrument_id="XAUUSD",
            dataset_id="ds.cli",
            config=SessionConfig(instrument_id="XAUUSD"),
        )
    )
    return {"db": str(db_path), "run_id": result.run_id}


class TestEvaluateCommand:
    def test_prints_the_metrics(self, prepared: dict, capsys) -> None:
        code = main(
            [
                "research",
                "evaluate",
                prepared["run_id"],
                "--db-path",
                prepared["db"],
            ]
        )
        assert code == 0
        out = capsys.readouterr().out
        assert "closed trades" in out
        assert "profit factor" in out
        assert "max closed DD" in out

    def test_bootstrap_adds_an_interval(self, prepared: dict, capsys) -> None:
        code = main(
            [
                "research",
                "evaluate",
                prepared["run_id"],
                "--bootstrap",
                "--resamples",
                "200",
                "--db-path",
                prepared["db"],
            ]
        )
        assert code == 0
        out = capsys.readouterr().out
        assert "resampling" in out
        assert "confidence interval that straddles zero" in out

    def test_json_is_machine_readable(self, prepared: dict, capsys) -> None:
        code = main(
            [
                "research",
                "evaluate",
                prepared["run_id"],
                "--json",
                "--db-path",
                prepared["db"],
            ]
        )
        assert code == 0
        # Logging goes to stderr, so stdout is pure JSON (pretty-printed, hence
        # multi-line -- parse the whole thing, not the last line).
        payload = json.loads(capsys.readouterr().out)
        assert payload["run_id"] == prepared["run_id"]
        assert payload["evaluation"]["trades"] > 0

    def test_unknown_run_exits_non_zero(self, prepared: dict) -> None:
        with pytest.raises(SystemExit):
            main(["research", "evaluate", "run.missing", "--db-path", prepared["db"]])


class TestMonteCarloCommand:
    def test_reports_both_schemes(self, prepared: dict, capsys) -> None:
        code = main(
            [
                "research",
                "monte-carlo",
                prepared["run_id"],
                "--runs",
                "100",
                "--db-path",
                prepared["db"],
            ]
        )
        assert code == 0
        out = capsys.readouterr().out
        assert "shuffle:" in out
        assert "bootstrap:" in out
        assert "P(loss)" in out

    def test_json_payload(self, prepared: dict, capsys) -> None:
        assert (
            main(
                [
                    "research",
                    "monte-carlo",
                    prepared["run_id"],
                    "--runs",
                    "50",
                    "--json",
                    "--db-path",
                    prepared["db"],
                ]
            )
            == 0
        )
        payload = json.loads(capsys.readouterr().out)
        assert set(payload["schemes"]) == {"shuffle", "bootstrap"}


class TestSensitivityCommand:
    def test_reports_each_multiplier(self, prepared: dict, capsys) -> None:
        code = main(["research", "sensitivity", prepared["run_id"], "--db-path", prepared["db"]])
        assert code == 0
        out = capsys.readouterr().out
        assert "x1.0" in out and "x1.5" in out and "x2.0" in out
        assert "rescored" in out

    def test_custom_multipliers(self, prepared: dict, capsys) -> None:
        assert (
            main(
                [
                    "research",
                    "sensitivity",
                    prepared["run_id"],
                    "--multipliers",
                    "1",
                    "3",
                    "--db-path",
                    prepared["db"],
                ]
            )
            == 0
        )
        out = capsys.readouterr().out
        assert "x3.0" in out

    def test_a_losing_run_can_have_no_breakeven(self, prepared: dict, capsys) -> None:  # noqa: ARG002
        # The fixture run loses money, so the edge is already gone at 1x; the
        # command must not crash formatting a missing breakeven.
        assert (
            main(["research", "sensitivity", prepared["run_id"], "--db-path", prepared["db"]]) == 0
        )


class TestVerifyCommand:
    def test_a_synthetic_dataset_is_not_promoted(
        self, prepared: dict, tmp_path: Path, capsys
    ) -> None:
        reference = tmp_path / "reference.csv"
        reference.write_bytes(_fixture_csv(mixed_fixture()))
        code = main(
            [
                "research",
                "verify",
                "ds.cli",
                "--reference",
                str(reference),
                "--reference-source",
                "self",
                "--db-path",
                prepared["db"],
            ]
        )
        # Exit code 2 explicitly means "not promoted", so a script can branch.
        assert code == 2
        out = capsys.readouterr().out
        assert "synthetic" in out.lower()
        assert "promoted" in out


class TestCommandSurface:
    def test_research_commands_are_listed(self) -> None:
        from atos.cli import build_parser

        parser = build_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(["research", "nonsense"])
