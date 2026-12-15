"""Local-only Pine research endpoints. No order routing or generated-code execution."""

import json
from threading import Lock
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from atos.api.deps import DbPathDep
from atos.api.intelligence import require_client
from atos.db.connection import managed_connection
from atos.errors import ConflictError, NotFoundError, ValidationError
from atos.services import pine_lab

router = APIRouter(prefix="/api/v1/pine", dependencies=[Depends(require_client)])
_busy = Lock()


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    source: str = Field(min_length=10, max_length=60000)


class Research(Source):
    dataset_id: str = Field(min_length=1, max_length=128)
    tick_size: float = Field(gt=0, le=100000)
    point_value: float = Field(gt=0, le=1e9)
    spread_price: float = Field(0, ge=0, le=100000)
    fee_per_fill: float = Field(0, ge=0, le=100000)
    max_quantity: float = Field(1e9, gt=0, le=1e12)
    overrides: dict[str, float | int] = Field(default_factory=dict, max_length=32)
    search: dict[str, list[float | int]] = Field(default_factory=dict, max_length=8)
    candidates: int = Field(8, ge=1, le=16)
    minimum_trades: int = Field(30, ge=1, le=10000)


@router.post("/inspect")
def inspect(body: Source) -> dict[str, Any]:
    return pine_lab.inspect(body.source)


@router.post("/research")
def research(body: Research, db_path: DbPathDep) -> dict[str, Any]:
    if any(not 1 <= len(values) <= 12 for values in body.search.values()):
        raise ValidationError("Each search input needs 1–12 values")
    if not _busy.acquire(blocking=False):
        raise ConflictError("Another Pine research run is active")
    try:
        return pine_lab.research(db_path, body)
    finally:
        _busy.release()


@router.get("/runs")
def runs(db_path: DbPathDep) -> list[dict[str, Any]]:
    with managed_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT run_id,created_at FROM pine_research "
            "ORDER BY created_at DESC,rowid DESC LIMIT 50"
        ).fetchall()
    return [{"run_id": row[0], "created_at": row[1]} for row in rows]


@router.get("/runs/{run_id}")
def detail(run_id: str, db_path: DbPathDep) -> dict[str, Any]:
    with managed_connection(db_path) as conn:
        row = conn.execute("SELECT report FROM pine_research WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        raise NotFoundError("Unknown Pine research run")
    result: dict[str, Any] = json.loads(row[0])
    return result
