"""Campaigns, background jobs, budgets, cancellation and the tool registry."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from atos.db.campaign_repository import CampaignRepository, JobRepository
from atos.db.migrate import migrate
from atos.errors import NotFoundError, ValidationError
from atos.research.evaluate import TradeOutcome
from atos.research.optimize import ParameterRange
from atos.research.tools import (
    ToolRegistry,
    ToolSpec,
    assert_no_execution_tools,
    build_registry,
    validate_arguments,
)
from atos.services.campaigns import BudgetExceeded, BudgetTracker, CampaignService


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    path = tmp_path / "campaigns.db"
    migrate(path)
    return path


@pytest.fixture()
def service(db: Path) -> CampaignService:
    return CampaignService(db)


class TestCampaignRepository:
    def test_create_and_read(self, db: Path) -> None:
        repo = CampaignRepository(db)
        campaign = repo.create(
            campaign_id="cmp.1", name="OB", hypothesis_id="H-2026-001-v1", max_trials=50
        )
        assert campaign.status == "open"
        assert campaign.max_trials == 50
        assert repo.get("cmp.1").campaign_id == "cmp.1"

    def test_duplicate_campaign_is_refused(self, db: Path) -> None:
        repo = CampaignRepository(db)
        repo.create(campaign_id="cmp.1", name="OB", hypothesis_id="H-2026-001-v1")
        with pytest.raises(ValidationError, match="already exists"):
            repo.create(campaign_id="cmp.1", name="OB", hypothesis_id="H-2026-001-v1")

    def test_unknown_campaign_is_not_found(self, db: Path) -> None:
        with pytest.raises(NotFoundError):
            CampaignRepository(db).get("cmp.missing")

    def test_invalid_phase(self, db: Path) -> None:
        with pytest.raises(ValidationError, match="phase"):
            CampaignRepository(db).create(
                campaign_id="cmp.1", name="OB", hypothesis_id="H-1", phase="confirm2"
            )

    def test_non_positive_budget(self, db: Path) -> None:
        with pytest.raises(ValidationError, match="budgets must be positive"):
            CampaignRepository(db).create(
                campaign_id="cmp.1", name="OB", hypothesis_id="H-1", max_trials=0
            )

    def test_ancestry_records_the_parent(self, db: Path) -> None:
        repo = CampaignRepository(db)
        repo.create(campaign_id="cmp.parent", name="E", hypothesis_id="H-2026-001-v1")
        child = repo.create(
            campaign_id="cmp.child",
            name="C",
            hypothesis_id="H-2026-001-v2",
            phase="confirm",
            parent_campaign_id="cmp.parent",
            parent_run_id="run.abc",
        )
        assert child.parent_campaign_id == "cmp.parent"
        assert child.parent_run_id == "run.abc"
        assert child.to_dict()["parent_campaign_id"] == "cmp.parent"

    def test_missing_parent_is_refused(self, db: Path) -> None:
        with pytest.raises(NotFoundError, match="parent campaign"):
            CampaignRepository(db).create(
                campaign_id="cmp.x",
                name="C",
                hypothesis_id="H-1",
                parent_campaign_id="cmp.nope",
            )

    def test_close_is_one_way(self, db: Path) -> None:
        repo = CampaignRepository(db)
        repo.create(campaign_id="cmp.1", name="OB", hypothesis_id="H-1")
        assert repo.close("cmp.1").status == "closed"
        with pytest.raises(ValidationError, match="already closed"):
            repo.close("cmp.1")

    def test_remaining_budget_decreases_with_trials(self, db: Path) -> None:
        campaigns = CampaignRepository(db)
        jobs = JobRepository(db)
        campaigns.create(campaign_id="cmp.1", name="OB", hypothesis_id="H-1", max_trials=10)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        jobs.claim("job.1")
        jobs.finish("job.1", status="completed", trials_used=4)
        assert campaigns.trials_used("cmp.1") == 4
        assert campaigns.remaining_trials("cmp.1") == 6


class TestJobs:
    def _job(self, db: Path) -> tuple[JobRepository, Any]:
        CampaignRepository(db).create(campaign_id="cmp.1", name="OB", hypothesis_id="H-1")
        return JobRepository(db), None

    def test_enqueue_and_claim(self, db: Path) -> None:
        jobs, _ = self._job(db)
        job = jobs.enqueue(
            job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={"a": 1}
        )
        assert job.status == "queued"
        assert jobs.claim("job.1").status == "running"

    def test_double_claim_is_refused(self, db: Path) -> None:
        # Two workers must not both believe they own the job.
        jobs, _ = self._job(db)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        jobs.claim("job.1")
        with pytest.raises(ValidationError, match="already running"):
            jobs.claim("job.1")

    def test_finish_requires_a_claim(self, db: Path) -> None:
        jobs, _ = self._job(db)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        with pytest.raises(ValidationError, match="claim it first"):
            jobs.finish("job.1", status="completed")

    def test_terminal_status_is_required(self, db: Path) -> None:
        jobs, _ = self._job(db)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        with pytest.raises(ValidationError, match="not a terminal job status"):
            jobs.finish("job.1", status="running")

    def test_progress_is_derived_from_processed(self, db: Path) -> None:
        jobs, _ = self._job(db)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={}, total=10)
        jobs.claim("job.1")
        job = jobs.progress("job.1", processed=3)
        assert job.progress == pytest.approx(0.3)

    def test_checkpoint_is_persisted(self, db: Path) -> None:
        jobs, _ = self._job(db)
        jobs.enqueue(
            job_id="job.1", campaign_id="cmp.1", job_type="walk_forward", inputs={}, total=4
        )
        jobs.claim("job.1")
        jobs.progress("job.1", processed=2, checkpoint={"completed_folds": 2})
        assert jobs.get("job.1").checkpoint == {"completed_folds": 2}

    def test_cancel_is_cooperative_and_recorded(self, db: Path) -> None:
        jobs, _ = self._job(db)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        assert jobs.request_cancel("job.1").cancel_requested is True
        assert jobs.cancel_wanted("job.1") is True

    def test_cancel_refuses_a_finished_job(self, db: Path) -> None:
        jobs, _ = self._job(db)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        jobs.claim("job.1")
        jobs.finish("job.1", status="completed")
        with pytest.raises(ValidationError, match="already completed"):
            jobs.request_cancel("job.1")

    def test_finish_from_a_cancelled_job_still_works(self, db: Path) -> None:
        # A cancelled job is not terminal until the runner writes its final row.
        jobs, _ = self._job(db)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        jobs.claim("job.1")
        jobs.request_cancel("job.1")
        assert jobs.finish("job.1", status="cancelled").status == "cancelled"

    def test_enqueue_into_a_closed_campaign_is_refused(self, db: Path) -> None:
        campaigns = CampaignRepository(db)
        campaigns.create(campaign_id="cmp.1", name="OB", hypothesis_id="H-1")
        campaigns.close("cmp.1")
        with pytest.raises(ValidationError, match="is closed"):
            JobRepository(db).enqueue(
                job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={}
            )

    def test_resumable_lists_running_jobs(self, db: Path) -> None:
        jobs, _ = self._job(db)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        jobs.claim("job.1")
        assert [job.job_id for job in jobs.resumable()] == ["job.1"]

    def test_trial_ledger_rejects_duplicates(self, db: Path) -> None:
        jobs, _ = self._job(db)
        jobs.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        kwargs = {
            "campaign_id": "cmp.1",
            "job_id": "job.1",
            "trial_index": 0,
            "parameters": {"x": 1.0},
            "score": 1.0,
            "metric": "expectancy_cash",
        }
        jobs.add_trial(**kwargs)
        with pytest.raises(ValidationError, match="already recorded"):
            jobs.add_trial(**kwargs)


class TestBudgetTracker:
    def test_consumes_until_the_limit(self) -> None:
        tracker = BudgetTracker(max_trials=2, max_wall_seconds=60, max_bars=100)
        tracker.consume_trial()
        tracker.consume_trial()
        assert not tracker.can_run_trial()
        with pytest.raises(BudgetExceeded, match="budget reached"):
            tracker.consume_trial()

    def test_bar_budget(self) -> None:
        tracker = BudgetTracker(max_trials=10, max_wall_seconds=60, max_bars=5)
        with pytest.raises(BudgetExceeded, match="bar budget"):
            tracker.consume_bars(6)

    def test_wall_clock_budget(self) -> None:
        tracker = BudgetTracker(max_trials=10, max_wall_seconds=0.001, max_bars=100)
        import time

        time.sleep(0.01)
        assert not tracker.can_run_trial()

    def test_serialises(self) -> None:
        payload = BudgetTracker(max_trials=5, max_wall_seconds=30, max_bars=10).to_dict()
        assert payload["max_trials"] == 5
        assert "elapsed_seconds" in payload


class TestCampaignService:
    def test_optimise_records_every_trial(self, service: CampaignService) -> None:
        service.create_campaign(
            campaign_id="cmp.1", name="OB", hypothesis_id="H-2026-001-v1", max_trials=20
        )
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        job = service.run_optimise(
            "job.1",
            ranges=[ParameterRange("a", 0, 1, 1), ParameterRange("b", 0, 1, 1)],
            score=lambda p: (p["a"] + p["b"], 3),
        )
        assert job.status == "completed"
        history = service.campaign_history("cmp.1")
        assert len(history["trials"]) == 4
        assert history["trials_used"] == 4

    def test_budget_stop_is_reported_not_hidden(self, service: CampaignService) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1", max_trials=3)
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        job = service.run_optimise(
            "job.1",
            ranges=[ParameterRange("a", 0, 4, 1)],
            score=lambda p: (p["a"], 1),
        )
        assert job.status == "budget_exhausted"
        assert job.trials_used == 3
        # Every trial that was attempted is still in the ledger.
        assert len(service.campaign_history("cmp.1")["trials"]) == 3

    def test_cancellation_stops_between_trials(self, service: CampaignService) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1", max_trials=50)
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        calls = {"n": 0}

        def score(parameters: dict[str, float]) -> tuple[float, int]:
            calls["n"] += 1
            if calls["n"] == 2:
                service.cancel("job.1")
            return (parameters["a"], 1)

        job = service.run_optimise("job.1", ranges=[ParameterRange("a", 0, 9, 1)], score=score)
        assert job.status == "cancelled"
        assert calls["n"] < 10

    def test_walk_forward_checkpoints_each_fold(self, service: CampaignService) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1", max_trials=500)
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="walk_forward", inputs={})
        from atos.research.optimize import search

        job = service.run_walk_forward(
            "job.1",
            ranges=[ParameterRange("a", 0, 1, 1)],
            train=lambda ranges: search(ranges, lambda p: (p["a"], 5)),
            test=lambda params: (params["a"], 2),
            total_bars=600,
            train_bars=200,
            test_bars=100,
        )
        assert job.status == "completed"
        assert job.result is not None
        assert job.result["completed_folds"] == job.result["total_folds"] == 4
        assert job.checkpoint == {"completed_folds": 4}
        assert job.progress == 1.0

    def test_walk_forward_without_a_fitting_fold_fails_clearly(
        self, service: CampaignService
    ) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1")
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="walk_forward", inputs={})
        job = service.run_walk_forward(
            "job.1",
            ranges=[ParameterRange("a", 0, 1, 1)],
            train=lambda ranges: None,
            test=lambda params: (0.0, 0),
            total_bars=100,
            train_bars=200,
            test_bars=100,
        )
        assert job.status == "failed"
        assert job.error is not None and "no complete walk-forward fold" in job.error

    def test_monte_carlo_job(self, service: CampaignService) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1")
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="monte_carlo", inputs={})
        trades = [
            TradeOutcome(net_pnl=value, risk=10.0, session_date="2026-01-05")
            for value in (4.0, -2.0, 3.0)
        ]
        job = service.run_monte_carlo("job.1", trades=trades, runs=100)
        assert job.status == "completed"
        assert job.result is not None
        assert set(job.result["schemes"]) == {"shuffle", "bootstrap"}

    def test_cost_sensitivity_job_labels_the_method(self, service: CampaignService) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1")
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="cost_sensitivity", inputs={})
        rows = [
            {
                "net_pnl": 2.0,
                "spread_cost": 0.5,
                "slippage_cost": 0.2,
                "fees": 0.3,
                "planned_risk": 5.0,
            }
        ]
        job = service.run_cost_sensitivity("job.1", trades=rows)
        assert job.status == "completed"
        assert job.result is not None
        assert job.result["method"] == "rescored"

    def test_cost_sensitivity_failure_is_recorded(self, service: CampaignService) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1")
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="cost_sensitivity", inputs={})
        job = service.run_cost_sensitivity("job.1", trades=[{"net_pnl": 1.0}])
        assert job.status == "failed"
        assert job.error is not None and "cost components" in job.error

    def test_unknown_job_type_is_refused(self, service: CampaignService) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1")
        with pytest.raises(ValidationError, match="unknown job type"):
            service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="trade", inputs={})

    def test_exhausted_campaign_refuses_new_work(self, service: CampaignService) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1", max_trials=2)
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="optimise", inputs={})
        service.run_optimise(
            "job.1", ranges=[ParameterRange("a", 0, 5, 1)], score=lambda p: (p["a"], 1)
        )
        with pytest.raises(ValidationError, match="no trial budget left"):
            service.enqueue(job_id="job.2", campaign_id="cmp.1", job_type="optimise", inputs={})

    def test_history_includes_jobs_and_remaining_budget(self, service: CampaignService) -> None:
        service.create_campaign(campaign_id="cmp.1", name="OB", hypothesis_id="H-1", max_trials=5)
        service.enqueue(job_id="job.1", campaign_id="cmp.1", job_type="monte_carlo", inputs={})
        service.run_monte_carlo(
            "job.1", trades=[TradeOutcome(net_pnl=1.0, session_date="2026-01-05")], runs=20
        )
        history = service.campaign_history("cmp.1")
        assert len(history["jobs"]) == 1
        assert history["remaining_trials"] == 5


def _stub(**kwargs: Any) -> Any:
    return {"called": True}


def _registry() -> ToolRegistry:
    return build_registry(
        list_datasets=_stub,
        list_runs=_stub,
        get_run_report=_stub,
        get_trades=_stub,
        evaluate_trades=_stub,
        list_hypotheses=_stub,
        list_campaigns=_stub,
        submit_campaign_job=_stub,
    )


class TestToolRegistry:
    def test_registry_exposes_the_research_surface(self) -> None:
        assert set(_registry().names()) == {
            "list_datasets",
            "list_runs",
            "get_run_report",
            "get_trades",
            "evaluate_trades",
            "list_hypotheses",
            "list_campaigns",
            "submit_campaign_job",
        }

    def test_no_tool_can_execute(self) -> None:
        # ADR-008 §2: the model has no execution authority. This is the test that
        # stops a convenience "place_order" tool from ever landing.
        registry = _registry()
        assert_no_execution_tools(registry)
        assert all(tool.kind in ("read", "submit") for tool in registry.tools())

    def test_an_execute_tool_is_rejected_at_construction(self) -> None:
        with pytest.raises(ValidationError, match="forbids"):
            ToolSpec(
                name="place_order",
                description="send an order to the broker",
                parameters={"type": "object", "properties": {}},
                kind="execute",
                handler=_stub,
            )

    def test_openai_schema_is_well_formed(self) -> None:
        for entry in _registry().openai_schema():
            assert entry["type"] == "function"
            assert entry["function"]["parameters"]["type"] == "object"
            assert entry["function"]["description"]

    def test_ollama_schema_is_well_formed(self) -> None:
        assert len(_registry().ollama_schema()) == len(_registry().names())

    def test_required_arguments_are_validated(self) -> None:
        with pytest.raises(ValidationError, match="missing required"):
            _registry().call("get_run_report", {})

    def test_unknown_arguments_are_refused(self) -> None:
        with pytest.raises(ValidationError, match="unknown argument"):
            _registry().call("get_run_report", {"run_id": "run.1", "sql": "drop table"})

    def test_argument_types_are_validated(self) -> None:
        with pytest.raises(ValidationError, match="must be integer"):
            _registry().call("list_runs", {"limit": "twenty"})

    def test_enum_is_enforced(self) -> None:
        with pytest.raises(ValidationError, match="must be one of"):
            _registry().call("get_trades", {"run_id": "run.1", "model": "magic"})

    def test_a_valid_call_reaches_the_handler(self) -> None:
        calls: list[dict[str, Any]] = []

        def handler(**kwargs: Any) -> dict[str, Any]:
            calls.append(kwargs)
            return {"ok": True}

        registry = build_registry(
            list_datasets=handler,
            list_runs=_stub,
            get_run_report=_stub,
            get_trades=_stub,
            evaluate_trades=_stub,
            list_hypotheses=_stub,
            list_campaigns=_stub,
            submit_campaign_job=_stub,
        )
        assert registry.call("list_datasets", {"instrument_id": "XAUUSD"}) == {"ok": True}
        assert calls == [{"instrument_id": "XAUUSD"}]

    def test_unknown_tool_names_the_alternatives(self) -> None:
        with pytest.raises(ValidationError, match="unknown tool"):
            _registry().get("run_everything")

    def test_duplicate_registration_is_refused(self) -> None:
        registry = ToolRegistry()
        tool = ToolSpec(
            name="ping",
            description="ping",
            parameters={"type": "object", "properties": {}},
            handler=_stub,
        )
        registry.register(tool)
        with pytest.raises(ValidationError, match="already registered"):
            registry.register(tool)

    def test_parameters_must_be_an_object_schema(self) -> None:
        with pytest.raises(ValidationError, match="JSON object schema"):
            ToolSpec(
                name="bad",
                description="bad",
                parameters={"type": "string"},
                handler=_stub,
            )

    def test_required_must_be_declared(self) -> None:
        with pytest.raises(ValidationError, match="does not declare"):
            ToolSpec(
                name="bad",
                description="bad",
                parameters={"type": "object", "properties": {}, "required": ["x"]},
                handler=_stub,
            )

    def test_tool_without_a_handler_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="requires a handler"):
            ToolSpec(
                name="bad",
                description="bad",
                parameters={"type": "object", "properties": {}},
                handler=None,
            )

    def test_validate_arguments_accepts_nullable(self) -> None:
        tool = ToolSpec(
            name="opt",
            description="optional arg",
            parameters={
                "type": "object",
                "properties": {"x": {"type": "string", "nullable": True}},
            },
            handler=_stub,
        )
        validate_arguments(tool, {"x": None})
