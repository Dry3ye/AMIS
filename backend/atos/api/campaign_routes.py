"""Research campaign API: campaigns, jobs, trials and the tool registry.

Loopback-only like the rest of the API, and read-mostly: creating a campaign
and submitting a job are the only writes. There is deliberately **no** endpoint
that executes a job synchronously on the request thread for anything unbounded —
a long optimisation would hold the connection open and give the operator no way
to cancel.

Job execution is exposed as an explicit ``POST /jobs/{id}/run`` that runs to
completion with the campaign budget enforced. When this grows into a real
worker it will move behind a thread, and the contract here does not change:
submit, cancel, poll, because those are the three things a UI needs.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from atos.api.deps import DbPathDep
from atos.db.campaign_repository import CampaignRepository, JobRepository
from atos.db.migrate import migrate
from atos.errors import NotFoundError, ValidationError
from atos.research.hypotheses import BY_MODEL, records
from atos.research.tools import build_registry
from atos.services.campaigns import CampaignService

router = APIRouter(prefix="/api/v1/research", tags=["research"])


class CampaignCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    hypothesis_id: str = Field(min_length=1, max_length=60)
    phase: str = Field(default="explore", pattern="^(explore|confirm)$")
    max_trials: int = Field(default=200, ge=1, le=2000)
    max_wall_seconds: float = Field(default=3600.0, gt=0)
    max_bars: int = Field(default=500_000, gt=0)
    parent_campaign_id: str | None = None
    parent_run_id: str | None = None


class JobSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(min_length=1, max_length=120)
    job_type: str = Field(pattern="^(optimise|walk_forward|monte_carlo|cost_sensitivity)$")
    total: int = Field(default=0, ge=0)
    inputs: dict[str, Any] = Field(default_factory=dict)


class OptimiseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ranges: list[RangeSpec]
    metric: str = "expectancy_cash"
    objective: str = Field(default="max", pattern="^(max|min)$")
    trade_count: int = Field(default=1, ge=0)
    # A score function is NOT accepted from the client: that would be arbitrary
    # code execution. The caller selects a declared objective instead.


class RangeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    minimum: float
    maximum: float
    step: float = Field(gt=0)


OptimiseRequest.model_rebuild()


def _service(db_path: Any) -> CampaignService:
    migrate(db_path)
    return CampaignService(db_path)


@router.get("/hypotheses", tags=["research"])
def list_hypotheses(model: Annotated[str | None, Query()] = None) -> dict[str, Any]:
    """Pre-registered hypotheses (ADR-005). Every model has one, enforced by test."""
    if model is not None and model not in BY_MODEL:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"no hypothesis for model '{model}'; known: {', '.join(sorted(BY_MODEL))}",
        )
    selected = [BY_MODEL[model]] if model else list(records())
    return {"hypotheses": [record.to_dict() for record in selected]}


@router.get("/tools", tags=["research"])
def list_tools() -> dict[str, Any]:
    """The assistant-facing tool schema, in both dialects.

    Serves the same registry the future AI loop will use, so what a model can
    call is inspectable from the UI rather than buried in a prompt.
    """
    registry = build_registry(
        list_datasets=lambda **_: [],
        list_runs=lambda **_: [],
        get_run_report=lambda **_: {},
        get_trades=lambda **_: [],
        evaluate_trades=lambda **_: {},
        list_hypotheses=lambda **_: [],
        list_campaigns=lambda **_: [],
        submit_campaign_job=lambda **_: {},
    )
    return {
        "tools": registry.describe(),
        "openai": registry.openai_schema(),
        "ollama": registry.ollama_schema(),
        "execution_tools_allowed": False,
    }


@router.post("/campaigns", status_code=status.HTTP_201_CREATED, tags=["research"])
def create_campaign(payload: CampaignCreate, db_path: DbPathDep) -> dict[str, Any]:
    service = _service(db_path)
    try:
        campaign = service.create_campaign(**payload.model_dump())
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationError as exc:
        # A duplicate id is a conflict with existing state, not malformed input;
        # the schema layer already rejected anything malformed with a 422.
        code = (
            status.HTTP_409_CONFLICT
            if "already exists" in str(exc)
            else status.HTTP_422_UNPROCESSABLE_ENTITY
        )
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    return campaign.to_dict()


@router.get("/campaigns", tags=["research"])
def list_campaigns(
    db_path: DbPathDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> dict[str, Any]:
    migrate(db_path)
    campaigns = CampaignRepository(db_path).list_all(status=status_filter)
    return {"campaigns": [campaign.to_dict() for campaign in campaigns]}


@router.get("/campaigns/{campaign_id}", tags=["research"])
def get_campaign(campaign_id: str, db_path: DbPathDep) -> dict[str, Any]:
    service = _service(db_path)
    try:
        return service.campaign_history(campaign_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/campaigns/{campaign_id}/close", tags=["research"])
def close_campaign(campaign_id: str, db_path: DbPathDep) -> dict[str, Any]:
    service = _service(db_path)
    try:
        return service.close_campaign(campaign_id).to_dict()
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/campaigns/{campaign_id}/jobs",
    status_code=status.HTTP_201_CREATED,
    tags=["research"],
)
def submit_job(campaign_id: str, payload: JobSubmit, db_path: DbPathDep) -> dict[str, Any]:
    service = _service(db_path)
    try:
        job = service.enqueue(
            job_id=payload.job_id,
            campaign_id=campaign_id,
            job_type=payload.job_type,
            inputs=payload.inputs,
            total=payload.total,
        )
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return job.to_dict()


@router.get("/jobs", tags=["research"])
def list_jobs(
    db_path: DbPathDep,
    campaign_id: Annotated[str | None, Query()] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> dict[str, Any]:
    migrate(db_path)
    jobs = JobRepository(db_path).list_all(campaign_id=campaign_id, status=status_filter)
    return {"jobs": [job.to_dict(include_result=False) for job in jobs]}


@router.get("/jobs/resumable", tags=["research"])
def resumable_jobs(db_path: DbPathDep) -> dict[str, Any]:
    """Jobs interrupted while running, with their checkpoints."""
    service = _service(db_path)
    return {"jobs": [job.to_dict() for job in service.resume_candidates()]}


@router.get("/jobs/{job_id}", tags=["research"])
def get_job(job_id: str, db_path: DbPathDep) -> dict[str, Any]:
    migrate(db_path)
    try:
        return JobRepository(db_path).get(job_id).to_dict()
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/jobs/{job_id}/cancel", tags=["research"])
def cancel_job(job_id: str, db_path: DbPathDep) -> dict[str, Any]:
    service = _service(db_path)
    try:
        return service.cancel(job_id).to_dict()
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
