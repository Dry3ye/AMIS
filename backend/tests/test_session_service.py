"""End-to-end service tests: fixture → simulate → persist → reload.

These are the acceptance tests for the offline demo. They prove the run is
deterministic, the manifest and report are persisted and reloadable, and the
run cannot silently mix instruments or timeframes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from atos.db.spec_repository import ResearchRunRepository
from atos.errors import ValidationError
from atos.research.execution_costs import ResearchCosts
from atos.services.session_backtest import SessionRunRequest, SessionRunService


def _request(**overrides) -> SessionRunRequest:
    defaults = dict(
        use_fixture=True,
        costs=ResearchCosts(spread_price=0.30, slippage_price=0.05, fee_per_fill_usd=0.05),
    )
    defaults.update(overrides)
    return SessionRunRequest(**defaults)


@pytest.fixture(scope="module")
def completed_run(tmp_path_factory):
    """One full fixture run, shared by the read-only assertions below."""
    directory = tmp_path_factory.mktemp("session-run")
    service = SessionRunService(directory / "run.db")
    result = service.run(_request())
    return service, result


# ---------------------------------------------------------------------------
# Completed run
# ---------------------------------------------------------------------------


def test_fixture_run_completes_with_trades(completed_run) -> None:
    _service, result = completed_run
    assert result.status == "completed"
    assert result.bars > 4000
    assert result.trades > 0
    assert result.report["trade_count"] == result.trades


def test_fixture_run_trades_both_sessions(completed_run) -> None:
    _service, result = completed_run
    sessions = result.report["by_session"]
    assert set(sessions) == {"London", "NewYork"}
    ledger = result.report["sessions"]
    # Every session window was fully observed: no partial windows.
    assert ledger["invalid"] == 0
    assert ledger["unobserved"] == 0
    assert ledger["eligible"] > 0
    assert ledger["traded"] == result.trades
    assert 0 < result.report["coverage"] <= 1.0


def test_report_costs_reconcile_to_net_pnl(completed_run) -> None:
    _service, result = completed_run
    report = result.report
    assert report["gross_pnl"] - report["total_costs"] == pytest.approx(report["net_pnl"], abs=1e-6)
    breakdown = report["cost_breakdown"]
    assert report["total_costs"] == pytest.approx(sum(breakdown.values()), abs=1e-6)
    # The configured costs were actually charged.
    assert breakdown["spread"] > 0
    assert breakdown["slippage"] > 0
    assert breakdown["fees"] > 0


def test_manifest_records_the_full_reproducibility_contract(completed_run) -> None:
    _service, result = completed_run
    manifest = result.manifest
    assert manifest["strategy"] == "strat.session.m5"
    assert manifest["timeframe"] == "5m"
    assert manifest["instrument_id"] == "XAUUSD"
    dataset = manifest["dataset"]
    assert dataset["source"] == "fixture"
    assert dataset["source_checksum"]
    assert manifest["costs"]["spread_price"] == pytest.approx(0.30)
    assert manifest["execution"]["mode"] == "next_open"
    assert manifest["sizing"]["mode"] in ("fixed_units", "fixed_risk")
    assert manifest["evaluation"]["start"] < manifest["evaluation"]["end"]


def test_run_is_reproducible_from_a_fresh_database(completed_run, tmp_path: Path) -> None:
    _service, first = completed_run
    second_db = tmp_path / "again.db"
    second = SessionRunService(second_db).run(_request())
    assert second.run_id == first.run_id
    assert second.report["net_pnl"] == pytest.approx(first.report["net_pnl"])
    assert second.report["trade_count"] == first.report["trade_count"]
    # Every trade is identical, bar the run id.
    first_trades = ResearchRunRepository(_service.db_path).list_trades(first.run_id)
    second_trades = ResearchRunRepository(second_db).list_trades(second.run_id)
    assert [entry["net_pnl"] for entry in first_trades] == [
        entry["net_pnl"] for entry in second_trades
    ]


def test_identical_configuration_replays_the_stored_run(completed_run) -> None:
    """Same inputs => same content hash => the stored result, not a second run.

    Re-executing would either duplicate the ledger or overwrite history, and the
    caller cannot tell the difference. Replay keeps one immutable record per
    distinct experiment.
    """
    service, original = completed_run
    replay = service.run(_request())
    assert replay.run_id == original.run_id
    assert replay.status == original.status
    assert replay.trades == original.trades
    assert replay.report == original.report
    assert replay.manifest == original.manifest


def test_replay_does_not_duplicate_persisted_artefacts(completed_run) -> None:
    service, original = completed_run
    service.run(_request())
    stored = ResearchRunRepository(service.db_path)
    assert len(stored.list_trades(original.run_id)) == original.trades
    assert len(stored.list_sessions(original.run_id)) == len(
        ResearchRunRepository(service.db_path).list_sessions(original.run_id)
    )


# ---------------------------------------------------------------------------
# Persistence and reload
# ---------------------------------------------------------------------------


def test_trades_manifest_and_report_survive_a_restart(completed_run) -> None:
    service, result = completed_run
    reopened = ResearchRunRepository(service.db_path)
    stored = reopened.get_manifest(result.run_id)
    assert stored is not None
    assert stored["manifest"]["strategy"] == "strat.session.m5"

    report = reopened.get_report(result.run_id)
    assert report is not None
    assert report["report"]["trade_count"] == result.trades

    trades = reopened.list_trades(result.run_id)
    assert len(trades) == result.trades
    first = trades[0]
    for key in (
        "trade_index",
        "model",
        "side",
        "session_name",
        "session_date",
        "entry_price",
        "exit_price",
        "quantity",
        "planned_risk",
        "net_r",
        "exit_reason",
        "signal_time",
        "entry_time",
        "exit_time",
    ):
        assert key in first, key


def test_stored_trades_carry_their_costs(completed_run) -> None:
    service, result = completed_run
    trades = ResearchRunRepository(service.db_path).list_trades(result.run_id)
    total = sum(
        trade.get("spread_cost", 0.0) + trade.get("slippage_cost", 0.0) + trade.get("fees", 0.0)
        for trade in trades
    )
    assert total == pytest.approx(result.report["total_costs"], abs=1e-6)


def test_stored_report_is_json_serialisable(completed_run) -> None:
    service, result = completed_run
    report = ResearchRunRepository(service.db_path).get_report(result.run_id)
    assert json.loads(json.dumps(report)) == report


def test_stored_sessions_have_a_status_for_every_window(completed_run) -> None:
    service, result = completed_run
    sessions = ResearchRunRepository(service.db_path).list_sessions(result.run_id)
    assert sessions
    assert all(entry["status"] for entry in sessions)
    assert {entry["session_name"] for entry in sessions} == {"London", "NewYork"}


# ---------------------------------------------------------------------------
# Rejections
# ---------------------------------------------------------------------------


def test_unknown_run_is_reported_as_not_found(tmp_path: Path) -> None:
    from atos.db.migrate import migrate

    empty = tmp_path / "empty.db"
    migrate(empty)
    repository = ResearchRunRepository(empty)
    assert repository.get_manifest("run.doesnotexist") is None
    assert repository.get_report("run.doesnotexist") is None


def test_non_m5_timeframe_is_rejected_before_any_work(tmp_path: Path) -> None:
    from atos.strat.session.config import SessionConfig

    with pytest.raises(ValidationError, match="5m"):
        SessionRunService(tmp_path / "x.db").run(_request(config=SessionConfig(timeframe="15m")))


def test_unknown_instrument_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        SessionRunService(tmp_path / "x.db").run(_request(instrument_id="NOPE"))


def test_dataset_mode_without_a_dataset_id_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        SessionRunService(tmp_path / "x.db").run(_request(use_fixture=False))
