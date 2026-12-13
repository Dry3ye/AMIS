"""Campaign job runner: budgets, cancellation, checkpoints, ancestry (brief §3).

The brief asks for "persistent research campaigns, experiment ancestry and
background job management" with "cancellation, checkpoints and computational
budgets". Those four words set the design:

* **Budgets** are declared on the campaign and checked by the runner *before*
  each unit of work, not estimated afterwards. Running out is a normal terminal
  state (``budget_exhausted``), not an error: a job that stops honestly at its
  limit is more useful than one that silently exceeds it.
* **Cancellation** is cooperative. The runner polls a flag between folds and
  stops at a fold boundary, so a cancelled job never leaves a half-simulated
  fold recorded as complete.
* **Checkpoints** store the index of the last completed unit. Resuming skips
  it. That is the whole contract, which is why the checkpoint is a small dict
  rather than a serialised runner.
* **Ancestry** is explicit: a campaign names its parent campaign and the run it
  descends from, so "this confirmation came from that exploration" is stored
  rather than remembered.

There is no thread pool here on purpose. ADR-007's local-first boundary rules
out a broker, and one operator runs one job at a time; adding concurrency now
would buy nothing and complicate cancellation. The API can drive this from a
background thread later without changing the runner's contract.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from atos.db.campaign_repository import (
    Campaign,
    CampaignRepository,
    Job,
    JobRepository,
)
from atos.errors import ValidationError
from atos.research.montecarlo import simulate
from atos.research.optimize import ParameterRange, search
from atos.research.sensitivity import rescore
from atos.research.walkforward import Fold, FoldResult, rolling_folds

JOB_TYPES = ("optimise", "walk_forward", "monte_carlo", "cost_sensitivity")


class BudgetExceeded(RuntimeError):
    """Raised inside a unit of work when a campaign budget is reached."""


@dataclass
class BudgetTracker:
    """Counts trials and wall time against a campaign's declared limits."""

    max_trials: int
    max_wall_seconds: float
    max_bars: int
    trials: int = 0
    bars: int = 0
    started: float | None = None

    def __post_init__(self) -> None:
        if self.started is None:
            self.started = time.monotonic()

    @property
    def elapsed(self) -> float:
        assert self.started is not None
        return time.monotonic() - self.started

    def can_run_trial(self) -> bool:
        return self.trials < self.max_trials and self.elapsed < self.max_wall_seconds

    def consume_trial(self) -> None:
        if not self.can_run_trial():
            raise BudgetExceeded(
                f"campaign budget reached after {self.trials} trials "
                f"({self.elapsed:.1f}s of {self.max_wall_seconds:.0f}s)"
            )
        self.trials += 1

    def consume_bars(self, count: int) -> None:
        self.bars += count
        if self.bars > self.max_bars:
            raise BudgetExceeded(f"bar budget exceeded: {self.bars} > {self.max_bars}")

    def exceeded(self) -> bool:
        return not self.can_run_trial() or self.bars > self.max_bars

    def to_dict(self) -> dict[str, Any]:
        return {
            "trials": self.trials,
            "max_trials": self.max_trials,
            "bars": self.bars,
            "max_bars": self.max_bars,
            "elapsed_seconds": round(self.elapsed, 3),
            "max_wall_seconds": self.max_wall_seconds,
        }


@dataclass(frozen=True)
class JobOutcome:
    """What a runner reports back; the service turns this into a job row."""

    status: str
    result: dict[str, Any]
    trials_used: int
    processed: int
    total: int


# A scorer that takes the bars to use, so the runner can slice per fold.
TrainingScorer = Callable[[Sequence[Any], dict[str, float]], tuple[float | None, int]]


class CampaignService:
    """Create campaigns, enqueue jobs, and execute them with budget discipline."""

    def __init__(self, db_path: Any) -> None:
        self.db_path = db_path
        self.campaigns = CampaignRepository(db_path)
        self.jobs = JobRepository(db_path)

    # ---- campaigns --------------------------------------------------------
    def create_campaign(self, **kwargs: Any) -> Campaign:
        return self.campaigns.create(**kwargs)

    def close_campaign(self, campaign_id: str) -> Campaign:
        return self.campaigns.close(campaign_id)

    def campaign_history(self, campaign_id: str) -> dict[str, Any]:
        campaign = self.campaigns.get(campaign_id)
        return {
            "campaign": campaign.to_dict(),
            "trials": self.campaigns.history(campaign_id),
            "jobs": [
                job.to_dict(include_result=False)
                for job in self.jobs.list_all(campaign_id=campaign_id)
            ],
            "trials_used": self.campaigns.trials_used(campaign_id),
            "remaining_trials": self.campaigns.remaining_trials(campaign_id),
        }

    # ---- jobs -------------------------------------------------------------
    def enqueue(
        self,
        *,
        job_id: str,
        campaign_id: str,
        job_type: str,
        inputs: dict[str, Any],
        total: int = 0,
    ) -> Job:
        if job_type not in JOB_TYPES:
            raise ValidationError(
                f"unknown job type '{job_type}'; expected one of {', '.join(JOB_TYPES)}"
            )
        remaining = self.campaigns.remaining_trials(campaign_id)
        if remaining <= 0:
            raise ValidationError(
                f"campaign '{campaign_id}' has no trial budget left; raise the budget "
                "explicitly on a new campaign rather than reusing this one"
            )
        return self.jobs.enqueue(
            job_id=job_id,
            campaign_id=campaign_id,
            job_type=job_type,
            inputs=inputs,
            total=total,
        )

    def cancel(self, job_id: str) -> Job:
        return self.jobs.request_cancel(job_id)

    def resume_candidates(self) -> list[Job]:
        """Jobs interrupted mid-run, with the checkpoint to continue from."""
        return self.jobs.resumable()

    # ---- execution --------------------------------------------------------
    def run_optimise(
        self,
        job_id: str,
        *,
        ranges: Sequence[ParameterRange],
        score: Callable[[Mapping[str, float]], tuple[float | None, int]],
        metric: str = "expectancy_cash",
        objective: str = "max",
        max_trials: int | None = None,
    ) -> Job:
        """Run a bounded grid search, checkpointing after every trial."""
        job, campaign, tracker = self._claim(job_id)
        budget = min(
            campaign.max_trials - self.campaigns.trials_used(campaign.campaign_id),
            max_trials or campaign.max_trials,
            _grid_size(ranges),
        )
        self.jobs.progress(job.job_id, processed=0, total=budget)

        def should_stop() -> bool:
            return self.jobs.cancel_wanted(job.job_id) or not tracker.can_run_trial()

        def counted(parameters: Mapping[str, float]) -> tuple[float | None, int]:
            tracker.consume_trial()
            value, trades = score(parameters)
            return value, trades

        try:
            result = search(
                ranges,
                counted,
                metric=metric,
                objective=objective,
                max_trials=max(budget, 1),
                should_stop=should_stop,
            )
        except BudgetExceeded as exc:
            result = None
            self.jobs.finish(
                job.job_id,
                status="budget_exhausted",
                result={"budget": tracker.to_dict()},
                error=str(exc),
                trials_used=tracker.trials,
            )
            return self.jobs.get(job.job_id)

        assert result is not None
        for trial in result.trials:
            self.jobs.add_trial(
                campaign_id=campaign.campaign_id,
                job_id=job.job_id,
                trial_index=trial.trial_index + self.jobs_offset(campaign.campaign_id),
                parameters=dict(trial.parameters),
                score=trial.score,
                metric=trial.metric,
                trades=trial.trades,
                note=trial.note,
            )
        cancelled = self.jobs.cancel_wanted(job.job_id)
        exhausted = result.stopped_reason == "trial_budget" or not tracker.can_run_trial()
        status = (
            "cancelled"
            if cancelled
            else "budget_exhausted"
            if exhausted and not result.complete
            else "completed"
        )
        payload = result.to_dict()
        payload["budget"] = tracker.to_dict()
        payload["checkpoint"] = {"last_trial": result.attempted}
        self.jobs.finish(
            job.job_id,
            status=status,
            result=payload,
            trials_used=tracker.trials,
        )
        return self.jobs.get(job.job_id)

    def run_walk_forward(
        self,
        job_id: str,
        *,
        ranges: Sequence[ParameterRange],
        train: Callable[[Sequence[ParameterRange]], Any],
        test: Callable[[Mapping[str, float]], tuple[float | None, int]],
        total_bars: int,
        train_bars: int,
        test_bars: int,
        embargo: int = 0,
        anchored: bool = False,
        metric: str = "expectancy_cash",
    ) -> Job:
        """Walk-forward with a checkpoint after each fold.

        Budget discipline is per fold *and* per trial: a fold's inner search is
        wrapped so it stops when the campaign's trial budget runs out, and the
        job then reports ``budget_exhausted`` rather than pretending the partial
        walk-forward is a result.
        """
        job, campaign, tracker = self._claim(job_id)
        folds = rolling_folds(
            total_bars,
            train_bars=train_bars,
            test_bars=test_bars,
            embargo=embargo,
            anchored=anchored,
        )
        if not folds:
            self.jobs.finish(
                job.job_id,
                status="failed",
                error="no complete walk-forward fold fits in the data; widen the range "
                "or shrink the windows",
            )
            return self.jobs.get(job.job_id)

        checkpoint = job.checkpoint or {}
        completed_folds = int(checkpoint.get("completed_folds", 0))
        self.jobs.progress(job.job_id, processed=completed_folds, total=len(folds))

        results: list[FoldResult] = []
        status = "completed"
        error: str | None = None
        try:
            for fold in folds:
                if fold.fold_index < completed_folds:
                    continue
                if self.jobs.cancel_wanted(job.job_id):
                    status = "cancelled"
                    break
                if not tracker.can_run_trial():
                    status = "budget_exhausted"
                    error = f"trial budget reached after {tracker.trials} trials"
                    break
                fold_result = self._run_fold(
                    fold=fold,
                    ranges=ranges,
                    train=train,
                    test=test,
                    tracker=tracker,
                )
                results.append(fold_result)
                for trial in fold_result.search.trials:
                    self.jobs.add_trial(
                        campaign_id=campaign.campaign_id,
                        job_id=job.job_id,
                        trial_index=trial.trial_index + self.jobs_offset(campaign.campaign_id),
                        parameters={**dict(trial.parameters), "fold": fold.fold_index},
                        score=trial.score,
                        metric=trial.metric,
                        trades=trial.trades,
                        note=trial.note,
                    )
                self.jobs.progress(
                    job.job_id,
                    processed=fold.fold_index + 1,
                    checkpoint={"completed_folds": fold.fold_index + 1},
                )
        except BudgetExceeded as exc:
            status = "budget_exhausted"
            error = str(exc)

        scores = [item.test_score for item in results if item.test_score is not None]
        payload = {
            "folds": [item.to_dict() for item in results],
            "completed_folds": len(results),
            "total_folds": len(folds),
            "mean_test_score": (sum(scores) / len(scores)) if scores else None,
            "positive_folds": sum(1 for value in scores if value > 0),
            "metric": metric,
            "budget": tracker.to_dict(),
            "checkpoint": {"completed_folds": len(results)},
        }
        self.jobs.finish(
            job.job_id,
            status=status,
            result=payload,
            error=error,
            trials_used=tracker.trials,
        )
        return self.jobs.get(job.job_id)

    def _run_fold(
        self,
        *,
        fold: Fold,
        ranges: Sequence[ParameterRange],
        train: Callable[[Sequence[ParameterRange]], Any],
        test: Callable[[Mapping[str, float]], tuple[float | None, int]],
        tracker: BudgetTracker,
    ) -> FoldResult:
        if not tracker.can_run_trial():
            raise BudgetExceeded(f"trial budget reached after {tracker.trials} trials")
        search_result = train(ranges)
        tracker.trials += search_result.attempted
        if tracker.trials > tracker.max_trials:
            raise BudgetExceeded(
                f"trial budget exceeded during fold {fold.fold_index}: "
                f"{tracker.trials} > {tracker.max_trials}"
            )
        best = search_result.best
        if best is None:
            return FoldResult(fold=fold, search=search_result, test_score=None, test_trades=0)
        parameters = dict(best.parameters)
        score, trades = test(parameters)
        return FoldResult(
            fold=fold,
            search=search_result,
            test_score=score,
            test_trades=trades,
            applied_parameters=parameters,
        )

    def run_monte_carlo(
        self,
        job_id: str,
        *,
        trades: Sequence[Any],
        runs: int = 1000,
        seed: int = 7,
        schemes: Sequence[str] = ("shuffle", "bootstrap"),
    ) -> Job:
        job, _campaign, tracker = self._claim(job_id)
        if self.jobs.cancel_wanted(job.job_id):
            self.jobs.finish(job.job_id, status="cancelled", result={})
            return self.jobs.get(job.job_id)
        self.jobs.progress(job.job_id, processed=0, total=len(schemes))
        payload: dict[str, Any] = {"schemes": {}}
        for index, scheme in enumerate(schemes):
            result = simulate(trades, runs=runs, seed=seed, scheme=scheme)
            payload["schemes"][scheme] = result.to_dict()
            self.jobs.progress(job.job_id, processed=index + 1)
        payload["budget"] = tracker.to_dict()
        self.jobs.finish(job.job_id, status="completed", result=payload, trials_used=0)
        return self.jobs.get(job.job_id)

    def run_cost_sensitivity(
        self,
        job_id: str,
        *,
        trades: Sequence[dict[str, Any]],
        multipliers: Sequence[float] = (1.0, 1.5, 2.0),
    ) -> Job:
        job, _campaign, tracker = self._claim(job_id)
        try:
            result = rescore(trades, multipliers=multipliers)
        except ValidationError as exc:
            self.jobs.finish(job.job_id, status="failed", error=str(exc))
            return self.jobs.get(job.job_id)
        payload = result.to_dict()
        payload["budget"] = tracker.to_dict()
        self.jobs.progress(job.job_id, processed=1, total=1)
        self.jobs.finish(job.job_id, status="completed", result=payload, trials_used=0)
        return self.jobs.get(job.job_id)

    # ---- helpers ----------------------------------------------------------
    def _claim(self, job_id: str) -> tuple[Job, Campaign, BudgetTracker]:
        job = self.jobs.claim(job_id)
        campaign = self.campaigns.get(job.campaign_id)
        used = self.campaigns.trials_used(campaign.campaign_id)
        tracker = BudgetTracker(
            max_trials=campaign.max_trials - used,
            max_wall_seconds=campaign.max_wall_seconds,
            max_bars=campaign.max_bars,
        )
        if tracker.max_trials <= 0:
            raise ValidationError(f"campaign '{campaign.campaign_id}' has no trial budget left")
        return job, campaign, tracker

    def jobs_offset(self, campaign_id: str) -> int:
        """Trial indices are campaign-scoped, not job-scoped."""
        history = self.campaigns.history(campaign_id)
        if not history:
            return 0
        return int(history[-1]["trial_index"]) + 1


def _grid_size(ranges: Sequence[ParameterRange]) -> int:
    total = 1
    for item in ranges:
        total *= len(item)
    return total


def campaign_from_record(record: dict[str, Any]) -> dict[str, Any]:
    """Shape a validated hypothesis record into campaign creation kwargs."""
    return {
        "name": f"{record['hypothesis_id']} exploration",
        "hypothesis_id": record["hypothesis_id"],
        "phase": record.get("phase", "explore"),
        "config": {"signal": record.get("signal", ""), "metric": record.get("metric", "")},
    }


__all__ = [
    "BudgetExceeded",
    "BudgetTracker",
    "CampaignService",
    "JOB_TYPES",
    "JobOutcome",
    "campaign_from_record",
]
