"""Immutable research definitions and bounded offline candidate searches."""

import json
import sqlite3
from datetime import date, datetime, timedelta
from threading import Lock

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from atos.api.deps import DbPathDep
from atos.api.intelligence import require_client
from atos.connectivity.repository import _parse_db_timestamp
from atos.db.connection import managed_connection
from atos.db.spec_repository import ResearchRunRepository
from atos.errors import ConflictError, NotFoundError, ValidationError
from atos.research.execution_costs import ResearchCosts
from atos.research.session_fixtures import FIXTURE_SOURCE, mixed_fixture
from atos.research.session_sim import SizingPolicy
from atos.services.intelligence import FIELDS, Question, scope
from atos.services.session_backtest import SessionRunRequest, SessionRunService, _fixture_checksum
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

    risk_usd: float | None = Field(None, gt=0, le=1000000)

    def sizing(self) -> SizingPolicy:
        if self.risk_usd is None:
            return SizingPolicy()
        return SizingPolicy(mode="fixed_risk", risk_usd=self.risk_usd)


class Study(Trial):
    first_day: date | None = None
    last_day: date | None = None


def bounds(body: Study, db_path: DbPathDep) -> tuple[datetime | None, datetime | None]:
    if not (body.first_day or body.last_day):
        return None, None
    if not body.dataset_id:
        raise ValidationError("Select imported history for date filtering")
    with managed_connection(db_path) as db:
        dates = [
            _parse_db_timestamp(row[0])
            for row in db.execute(
                "SELECT occurred_at FROM market_bars WHERE dataset_id=? ORDER BY occurred_at",
                (body.dataset_id,),
            )
        ]
    selected = [
        ts
        for ts in dates
        if (not body.first_day or ts.date() >= body.first_day)
        and (not body.last_day or ts.date() <= body.last_day)
    ]
    if len(selected) < 48:
        raise ValidationError("Choose a UTC date range with at least 48 five-minute bars")
    return selected[0], selected[-1] + timedelta(minutes=5)


@router.get("/candles/{run_id}")
def candles(run_id: str, db_path: DbPathDep) -> list[list[float]]:
    record = ResearchRunRepository(db_path).get_manifest(run_id)
    if not record:
        raise NotFoundError("Unknown run")
    m = record["manifest"]
    start = datetime.fromisoformat(m["evaluation"]["start"])
    end = datetime.fromisoformat(m["evaluation"]["end"])
    dataset = m["dataset"]
    key = dataset.get("dataset_id")
    if dataset.get("is_fixture") and dataset["source"] == FIXTURE_SOURCE:
        bars = mixed_fixture()
        if _fixture_checksum(bars) != dataset["source_checksum"]:
            raise ConflictError("Sample changed. The recorded ledger is still available.")
        return [
            [b.timestamp.timestamp(), b.open, b.high, b.low, b.close]
            for b in bars
            if start <= b.timestamp < end
        ]
    with managed_connection(db_path) as db:
        db.execute("BEGIN")
        row = db.execute("SELECT spec FROM dataset_specs WHERE dataset_id=?", (key,)).fetchone()
        if not row or json.loads(row[0])["source_checksum"] != dataset["source_checksum"]:
            raise ConflictError(
                "Original prices unavailable. The recorded ledger is still available."
            )
        return [
            [ts.timestamp(), o, h, low, c]
            for t, o, h, low, c in db.execute(
                "SELECT occurred_at,open,high,low,close FROM market_bars "
                "WHERE dataset_id=? ORDER BY occurred_at",
                (key,),
            )
            if start <= (ts := _parse_db_timestamp(t)) < end
        ]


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
def trial(body: Study, db_path: DbPathDep) -> dict[str, object]:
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
        q = Question(
            prompt=rule.key,
            **body.model_dump(
                include={"dataset_id", "spread_price", "slippage_price", "fee_per_fill_usd"}
            ),
        )
        ctx = scope(db_path, q)
        instrument = ctx["instrument"]
        start, end = bounds(body, db_path)
        result = SessionRunService(db_path).run(
            SessionRunRequest(
                instrument_id=instrument,
                dataset_id=q.dataset_id,
                use_fixture=q.dataset_id is None,
                model=rule.key,
                sizing=body.sizing(),
                start=start,
                end=end,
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
