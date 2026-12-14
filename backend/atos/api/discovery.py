"""Local discovery control plane. Campaigns are strictly exploratory."""

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from pydantic import BaseModel

from atos.api.deps import DbPathDep
from atos.api.intelligence import require_client
from atos.db.campaign_repository import JobRepository
from atos.research.discovery import Plan
from atos.services import atlas
from atos.services import discovery as engine
from atos.strat.session.studio import Rule

router = APIRouter(prefix="/api/v1/discovery", dependencies=[Depends(require_client)])


@router.post("", status_code=202)
def start(plan: Plan, db_path: DbPathDep, background: BackgroundTasks) -> dict[str, str]:
    key = engine.submit(db_path, plan)
    background.add_task(engine.execute, db_path, key)
    return {"id": key}


@router.get("")
def catalog(db_path: DbPathDep) -> list[dict[str, str]]:
    return engine.catalog(db_path)


class AtlasHit(BaseModel):
    id: str
    name: str
    kind: str
    repo: str
    path: str
    tags: str
    terms: str
    sha256: str
    paired: str | None
    commit_hash: str


class MappingEvidence(BaseModel):
    field: str
    value: str
    match: str
    used: bool


class AtlasSource(AtlasHit):
    evidence: list[MappingEvidence]
    lines: list[str]


class AtlasDraft(BaseModel):
    sources: list[AtlasSource]
    hypothesis: str
    digest: str
    supported: bool
    rule: Rule


@router.get("/atlas/search", response_model=list[AtlasHit])
def atlas_search(
    q: str = Query(min_length=1, max_length=120),
    kind: str = Query("", max_length=40),
    offset: int = Query(0, ge=0, le=40000),
) -> list[dict[str, Any]]:
    return atlas.search(q, kind, offset)


@router.get("/atlas/blend", response_model=AtlasDraft)
def atlas_blend(ids: list[str] = Query(min_length=1, max_length=3)) -> dict[str, Any]:
    return atlas.blend(ids)


@router.get("/capabilities")
def capabilities() -> dict[str, Any]:
    return engine.capabilities()


@router.get("/{key}")
def detail(key: str, db_path: DbPathDep) -> dict[str, Any]:
    job = engine.find(db_path, key)
    return {**job.to_dict(), "rows": engine.history(db_path, key)}


@router.post("/{key}/cancel")
def cancel(key: str, db_path: DbPathDep) -> dict[str, str]:
    job = engine.find(db_path, key)
    JobRepository(db_path).request_cancel(job.job_id)
    return {"id": key}


@router.post("/{key}/resume", status_code=202)
def resume(key: str, db_path: DbPathDep, background: BackgroundTasks) -> dict[str, str]:
    engine.resume(db_path, key)
    background.add_task(engine.execute, db_path, key)
    return {"id": key}
