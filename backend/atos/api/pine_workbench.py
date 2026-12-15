"""Pine Research workbench: local source editing, queued studies and paper-only feeds."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from atos.api.deps import DbPathDep
from atos.api.intelligence import require_client
from atos.db.connection import managed_connection
from atos.db.spec_repository import SpecRepository
from atos.errors import ValidationError
from atos.research.pine import data, reproduce, tradingview
from atos.research.pine.indicators import NAMES
from atos.research.pine.language import CALLS, compile_pine
from atos.research.pine.models import ChartImport, Comparison, Plan, Proposal, Source
from atos.research.pine.variants import describe, safety
from atos.services import pine_ai, pine_paper
from atos.services import pine_workbench as service

router = APIRouter(
    prefix="/api/v1/pine-workbench",
    tags=["Pine Research 1.0"],
    dependencies=[Depends(require_client)],
)


@router.get("/capabilities")
def capabilities() -> dict[str, Any]:
    return {
        "version": service.VERSION,
        "providers": pine_ai.providers(),
        "supported_calls": sorted(CALLS | NAMES),
        "max_bars": 250000,
        "max_candidates": 128,
        "supported": (
            "Pine v6 scalar expressions, state, conditionals, bounded loops, "
            "pure one-expression helpers, arrays, session windows, selected "
            "indicators, single-position market/limit entries and absolute "
            "bracket exits."
        ),
        "unsupported": [
            "request.security and multi-timeframe expressions",
            "pyramiding and automatic reversal",
            "partial/trailing/relative exits",
            "on-close or tick recalculation",
            "margin calls and FX conversion",
            "arbitrary Pine libraries and imports",
        ],
        "privacy": (
            "Source stays in the local database. The selected cloud provider "
            "receives source and goal "
            "only with explicit cloud consent. OpenRouter routes to an upstream "
            "model provider. Ollama stays on "
            "loopback; builtin rules use no model."
        ),
        "paper": "Completed bars through local CSV/API; "
        "no automatic live feed or broker execution.",
        "parity": "CSV trade comparison is available. "
        "TradingView compiler and feed parity are not certified.",
    }


@router.post("/inspect")
def inspect(body: Source) -> dict[str, Any]:
    program = compile_pine(body.source)
    from atos.research.pine.variants import walk

    entries = [
        s.line
        for s in walk(program.statements)
        if s.kind == "expression" and s.value[:2] == ("call", "strategy.entry")
    ]
    return {
        "inputs": program.inputs,
        "protected_inputs": [
            i["name"] for i in program.inputs if i["name"] in safety(program)["sizing_dependencies"]
        ],
        "entry_lines": entries,
        "source_hash": hashlib.sha256(body.source.encode()).hexdigest(),
        "parsed": True,
        "execution_verified": False,
        "note": (
            "Syntax/call compatibility checked. Research execution validates "
            "dynamic arguments. This is not TradingView compilation."
        ),
    }


@router.get("/datasets")
def datasets(db_path: DbPathDep) -> list[dict[str, Any]]:
    with managed_connection(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT dataset_id,symbol,timeframe,source,rows,first_ts,last_ts "
            "FROM datasets WHERE rows>0 ORDER BY rowid DESC LIMIT 200"
        ).fetchall()
    return [
        {
            **dict(row),
            "spec": (SpecRepository(db_path).get_spec(row["dataset_id"]) or {}).get("spec", {}),
        }
        for row in rows
    ]


@router.post("/datasets/import")
def import_chart(body: ChartImport, db_path: DbPathDep) -> dict[str, Any]:
    return data.import_chart(db_path, body)


@router.get("/datasets/{dataset_id}")
def dataset_detail(
    dataset_id: str, db_path: DbPathDep, start: str | None = None, end: str | None = None
) -> dict[str, Any]:
    _, meta = data.load(db_path, dataset_id, start, end)
    return meta


@router.post("/proposals")
def propose(body: Proposal, db_path: DbPathDep) -> dict[str, Any]:
    result = pine_ai.propose(body.source, body.goal, body.provider, body.cloud_consent)
    key = "pine.proposal." + uuid4().hex
    parent = hashlib.sha256(body.source.encode()).hexdigest()
    with managed_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO pine_proposals(proposal_id,parent_hash,proposal) VALUES(?,?,?)",
            (key, parent, json.dumps(result)),
        )
    return {"proposal_id": key, "parent_hash": parent, **result}


@router.post("/preview")
def preview(body: dict[str, str]) -> dict[str, Any]:
    if set(body) != {"source", "candidate"}:
        raise ValidationError("Provide source and candidate Pine")
    return describe(
        body["source"],
        body["candidate"],
        "Manual rule edit",
        "Operator-reviewed experiment",
        "manual",
    )


@router.post("/jobs", status_code=202)
def submit(body: Plan, db_path: DbPathDep) -> dict[str, str]:
    key = service.submit(db_path, body)
    service.start_worker(db_path)
    return {"job_id": key, "status": "queued"}


@router.get("/jobs")
def jobs(db_path: DbPathDep) -> list[dict[str, Any]]:
    return service.catalog(db_path)


@router.get("/jobs/{job_id}")
def job(job_id: str, db_path: DbPathDep) -> dict[str, Any]:
    return service.get(db_path, job_id, public=True)


@router.post("/jobs/{job_id}/cancel")
def cancel(job_id: str, db_path: DbPathDep) -> dict[str, str]:
    service.cancel(db_path, job_id)
    return {"job_id": job_id}


@router.post("/jobs/{job_id}/resume")
def resume(job_id: str, db_path: DbPathDep) -> dict[str, str]:
    service.resume(db_path, job_id)
    service.start_worker(db_path)
    return {"job_id": job_id}


@router.get("/jobs/{job_id}/bundle")
def bundle(job_id: str, db_path: DbPathDep) -> Response:
    return Response(
        reproduce.bundle(db_path, job_id),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="AMIS_Experiment.zip"'},
    )


@router.get("/jobs/{job_id}/pine")
def pine(job_id: str, db_path: DbPathDep) -> Response:
    report = service.get(db_path, job_id)["report"]
    if not report:
        raise ValidationError("Research has not completed")
    return Response(
        report["exported_source"],
        media_type="text/plain",
        headers={"Content-Disposition": 'attachment; filename="AMIS_Selected_Strategy.pine"'},
    )


@router.post("/compare")
def compare(body: Comparison, db_path: DbPathDep) -> dict[str, Any]:
    job = service.get(db_path, body.job_id)
    if job["status"] != "completed":
        raise ValidationError("Complete research before importing reference trades")
    reference = tradingview.parse(body.csv, body.timezone)
    report = job["report"]
    first = data.stamp(report["split"]["final_start"])
    last = data.stamp(report["split"]["final_end"])
    if any(not first <= data.stamp(t["entry_time"]) < last for t in reference):
        raise ValidationError(
            "Reference must contain only trades entered in this study's final-test window"
        )
    result = tradingview.compare(
        reference,
        report["selected_final"]["trades"],
        price=body.price_tolerance,
        seconds=body.time_tolerance_seconds,
        quantity=body.quantity_tolerance,
        pnl=body.pnl_tolerance,
    )
    key = "pine.compare." + uuid4().hex
    checksum = hashlib.sha256(body.csv.encode()).hexdigest()
    result.update(comparison_id=key, csv_sha256=checksum, settings=body.model_dump(exclude={"csv"}))
    with managed_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO pine_comparisons(comparison_id,job_id,csv_hash,report) VALUES(?,?,?,?)",
            (key, body.job_id, checksum, json.dumps(result)),
        )
    return result


@router.get("/jobs/{job_id}/comparisons")
def comparisons(job_id: str, db_path: DbPathDep) -> list[dict[str, Any]]:
    service.get(db_path, job_id)
    with managed_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT report FROM pine_comparisons WHERE job_id=? ORDER BY rowid DESC", (job_id,)
        ).fetchall()
    return [json.loads(r[0]) for r in rows]


class PaperStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str = Field(min_length=1, max_length=100)


class Feed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instrument: str = Field(min_length=1, max_length=60)
    timeframe: str = Field(pattern=r"^[1-9][0-9]*(m|h)$")
    csv: str = Field(min_length=10, max_length=10_000_000)
    timezone: str = Field("UTC", max_length=80)


@router.post("/paper", status_code=201)
def paper(body: PaperStart, db_path: DbPathDep) -> dict[str, str]:
    return {"session_id": pine_paper.create(db_path, body.job_id)}


@router.get("/paper")
def paper_list(db_path: DbPathDep) -> list[dict[str, Any]]:
    return pine_paper.catalog(db_path)


@router.get("/paper/{session_id}")
def paper_read(session_id: str, db_path: DbPathDep) -> dict[str, Any]:
    result = pine_paper.read(db_path, session_id)
    result.pop("seed")
    result.pop("bars")
    return result


@router.post("/paper/{session_id}/bars")
def feed(session_id: str, body: Feed, db_path: DbPathDep) -> dict[str, Any]:
    return pine_paper.append(
        db_path,
        session_id,
        body.csv,
        body.timezone,
        instrument=body.instrument,
        timeframe=body.timeframe,
    )


@router.post("/paper/{session_id}/stop")
def stop(session_id: str, db_path: DbPathDep) -> dict[str, str]:
    pine_paper.stop(db_path, session_id)
    return {"session_id": session_id}
