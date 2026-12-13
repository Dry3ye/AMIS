"""Immutable research definitions and bounded offline candidate searches."""

import json
import sqlite3
from threading import Lock

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from atos.api.deps import DbPathDep
from atos.api.intelligence import require_client
from atos.db.connection import managed_connection
from atos.errors import ConflictError, NotFoundError
from atos.research.execution_costs import ResearchCosts
from atos.services.intelligence import FIELDS, Question, scope
from atos.services.session_backtest import SessionRunRequest, SessionRunService
from atos.strat.session import SessionConfig
from atos.strat.session.studio import Rule, generate

router = APIRouter(prefix="/api/v1/studio", dependencies=[Depends(require_client)])
_busy = Lock()


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=80)
    rule: Rule
    generation: int | None = Field(None, ge=0, le=15, strict=True)


class Trial(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    rule_id: str = Field(pattern=r"^studio\.[a-f0-9]{16}$")
    dataset_id: str | None = Field(None, min_length=1, max_length=128)
    spread_price: float = Field(0.3, ge=0, le=10000)
    slippage_price: float = Field(0.05, ge=0, le=10000)
    fee_per_fill_usd: float = Field(0.05, ge=0, le=10000)


@router.post("/rules")
def register(body: Registration, db_path: DbPathDep) -> list[str]:
    rules = [body.rule]
    if body.generation is not None:
        rules.extend(generate(body.rule, body.generation))
    with managed_connection(db_path) as conn:
        for i, rule in enumerate(rules):
            conn.execute(
                """INSERT INTO studio_rules
                (rule_id,label,definition,hypothesis,parent_id,generation)
                VALUES(?,?,?,?,?,?) ON CONFLICT(rule_id) DO NOTHING""",
                (
                    rule.key,
                    body.label if i == 0 else f"{body.label} · {rule.trigger} G{body.generation}",
                    rule.model_dump_json(),
                    rule.hypothesis(),
                    body.rule.key if i else None,
                    body.generation if i else None,
                ),
            )
    return [r.key for r in rules]


@router.get("/rules")
def library(db_path: DbPathDep) -> list[dict[str, object]]:
    with managed_connection(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM studio_rules ORDER BY rowid DESC").fetchall()
    return [{**dict(row), "definition": json.loads(row["definition"])} for row in rows]


@router.post("/trial")
def trial(body: Trial, db_path: DbPathDep) -> dict[str, object]:
    if not _busy.acquire(blocking=False):
        raise ConflictError("A Studio simulation is already running")
    try:
        with managed_connection(db_path) as conn:
            row = conn.execute(
                "SELECT definition FROM studio_rules WHERE rule_id=?", (body.rule_id,)
            ).fetchone()
        if not row:
            raise NotFoundError("Unknown rule")
        rule = Rule.model_validate_json(row[0])
        q = Question(prompt=rule.key, **body.model_dump(exclude={"rule_id"}))
        ctx = scope(db_path, q)
        instrument = ctx["instrument"]
        result = SessionRunService(db_path).run(
            SessionRunRequest(
                instrument_id=instrument,
                dataset_id=q.dataset_id,
                use_fixture=q.dataset_id is None,
                model=rule.key,
                rule=rule,
                config=SessionConfig(
                    instrument_id=instrument, target_r=rule.target_r, stop_max_atr=2.51
                ),
                costs=ResearchCosts(**q.costs()),
            )
        )
        report = result.report
        if q.dataset_id and report["dataset_checksum"] != ctx["revision"]:
            raise ConflictError("Dataset changed")
        verdict = (
            "incomplete"
            if result.status != "completed"
            else "fixture"
            if report["is_fixture"]
            else "insufficient"
            if result.trades < 30 or report["expectancy_r"] is None
            else "reject"
            if report["expectancy_r"] <= 0
            else "exploratory"
        )
        return {**{k: report[k] for k in FIELDS}, "verdict": verdict, "dataset_id": q.dataset_id}
    finally:
        _busy.release()
