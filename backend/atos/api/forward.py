"""Closed M5 paper experiments. Replay the immutable tape on each append."""

import json
import time
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, PositiveFloat

from atos.api.deps import DbPathDep
from atos.api.intelligence import require_client
from atos.api.studio import Trial
from atos.connectivity.repository import _parse_db_timestamp
from atos.db.connection import managed_connection
from atos.domain.bar_validation import is_m5
from atos.errors import ConflictError, NotFoundError, ValidationError
from atos.research.evaluation import evaluate
from atos.research.execution_costs import ResearchCosts
from atos.research.session_sim import (
    ExecutionPolicy,
    InstrumentEconomics,
    SessionBar,
    SessionSimulator,
    SizingPolicy,
)
from atos.services.session_backtest import _economics
from atos.strat.session import SessionConfig, SessionStrategy
from atos.strat.session.strategy import validate_session_bar_spacing
from atos.strat.session.studio import Rule, StudioStrategy

router = APIRouter(prefix="/api/v1/forward", dependencies=[Depends(require_client)])
Record = dict[str, Any]


class Start(Trial):
    dataset_id: str = Field(min_length=1, max_length=128)
    provider: Literal["csv", "mt5"]
    folds: int = Field(3, ge=2, le=8, strict=True)


class Candle(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    ts: int = Field(ge=0, le=4102444800)
    open: PositiveFloat
    high: PositiveFloat
    low: PositiveFloat
    close: PositiveFloat

    def bar(self) -> SessionBar:
        if self.ts % 300:
            raise ValidationError("Use UTC M5 open timestamps in seconds")
        return SessionBar(
            datetime.fromtimestamp(self.ts, UTC), self.open, self.high, self.low, self.close
        )


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["csv", "mt5"]
    instrument: str
    bars: list[Candle] = Field(min_length=1, max_length=1000)


def simulate(snapshot: Record, bars: list[SessionBar]) -> Record:
    rule = Rule.model_validate(snapshot["rule"])
    config = SessionConfig(
        instrument_id=snapshot["instrument"], target_r=rule.target_r, stop_max_atr=2.51
    )
    sessions = SessionStrategy(config).sessions
    validate_session_bar_spacing(bars, config.timeframe)
    engine = SessionSimulator(
        economics=InstrumentEconomics(**snapshot["economics"]),
        costs=ResearchCosts(**snapshot["costs"]),
        sizing=SizingPolicy(**snapshot.get("sizing", {})),
        execution=ExecutionPolicy(end_of_data="leave_open"),
        timeframe=config.timeframe,
        sessions=sessions,
    )
    result = engine.run(bars, StudioStrategy(config, sessions, rule))
    rs = [t.net_r for t in result.trades if t.net_r is not None]
    return dict(
        bars=len(bars),
        first=int(bars[0].timestamp.timestamp()),
        last=int(bars[-1].timestamp.timestamp()),
        trades=len(result.trades),
        pnl=round(sum(t.net_pnl for t in result.trades), 2),
        expectancy_r=round(sum(rs) / len(rs), 4) if rs else None,
        drawdown=round(result.max_closed_drawdown, 2),
        open_position=result.open_position,
        gaps=sum(
            b.timestamp.timestamp() - a.timestamp.timestamp() > 300
            for a, b in zip(bars, bars[1:], strict=False)
        ),
        ledger=[t.to_dict() for t in result.trades],
    )


@router.post("")
def start(body: Start, db_path: DbPathDep) -> Record:
    # Read the rule, specification and OHLC in a single WAL snapshot.
    # Avoid decoding unused provenance JSON for every historical candle.
    with managed_connection(db_path) as db:
        db.execute("BEGIN")
        row = db.execute(
            "SELECT definition,label FROM studio_rules WHERE rule_id=?", (body.rule_id,)
        ).fetchone()
        if not row:
            raise NotFoundError("Unknown Studio rule")
        dataset = db.execute(
            """SELECT s.spec,d.canonical_instrument_id FROM dataset_specs s
               JOIN datasets d USING(dataset_id) WHERE dataset_id=?""",
            (body.dataset_id,),
        ).fetchone()
        if not dataset:
            raise NotFoundError("Choose a registered M5 dataset")
        spec = json.loads(dataset[0])
        symbol = dataset[1]
        if (
            symbol not in ("XAUUSD", "US30", "US100", "GBPUSD", "EURUSD")
            or spec["instrument_id"] != symbol
            or not is_m5(spec["timeframe"])
        ):
            raise ValidationError("Choose XAUUSD, GBPUSD, EURUSD, US30 or US100 M5 history")
        if body.provider == "mt5" and spec.get("price_basis", "mid") not in ("mid", "bid"):
            raise ValidationError("MT5 requires bid or midpoint history")
        prices = db.execute(
            """SELECT occurred_at,open,high,low,close FROM market_bars
               WHERE dataset_id=? ORDER BY occurred_at,sequence LIMIT 100001""",
            (body.dataset_id,),
        )
        bars = [
            SessionBar(_parse_db_timestamp(ts), open_price, high, low, close)
            for ts, open_price, high, low, close in prices
        ]
    if len(bars) > 100000:
        raise ValidationError("Select at most 100,000 bars")
    if len(bars) < body.folds * 48 or bars[-1].timestamp.timestamp() + 300 > time.time():
        raise ValidationError("Need at least 48 closed historical bars per window")
    snapshot = dict(
        id=uuid4().hex,
        label=row[1],
        rule_id=body.rule_id,
        rule=json.loads(row[0]),
        dataset_id=body.dataset_id,
        provider=body.provider,
        instrument=symbol,
        fixture=spec.get("origin") == "synthetic" or spec.get("source") == "fixture",
        revision=spec["source_checksum"],
        sizing=asdict(body.sizing()),
        economics=asdict(_economics(spec, "5m")),
        costs=body.model_dump(include={"spread_price", "slippage_price", "fee_per_fill_usd"}),
    )
    baseline = simulate(snapshot, bars)
    baseline.pop("ledger")
    windows = []
    # Freeze the gate before looking at any candle in the next fold.
    prior_trades = 0
    prior_pnl = 0.0
    gated_pnl = 0.0
    for i in range(body.folds):
        decision = (
            "train" if not i else ("include" if prior_trades >= 30 and prior_pnl > 0 else "skip")
        )
        window = simulate(
            snapshot, bars[i * len(bars) // body.folds : (i + 1) * len(bars) // body.folds]
        )
        window.pop("ledger")
        window.update(decision=decision, prior_trades=prior_trades, prior_pnl=round(prior_pnl, 2))
        if decision == "include":
            gated_pnl += window["pnl"]
        prior_trades += window["trades"]
        prior_pnl += window["pnl"]
        windows.append(window)
    snapshot.update(
        baseline=baseline,
        windows=windows,
        gated_pnl=round(gated_pnl, 2),
        starts_at=(int(time.time()) // 300 + 1) * 300,
    )
    with managed_connection(db_path) as db:
        db.execute(
            "INSERT INTO forward_runs(id,state,snapshot,report) VALUES(?,'active',?,'{}')",
            (snapshot["id"], json.dumps(snapshot)),
        )
    return {**snapshot, "state": "active", "paper": {}}


@router.get("")
def runs(db_path: DbPathDep) -> list[Record]:
    with managed_connection(db_path) as db:
        rows = db.execute("""SELECT snapshot,state,json_remove(report,'$.ledger')
                          FROM forward_runs ORDER BY rowid DESC""")
        return [dict(**json.loads(s), state=status, paper=json.loads(r)) for s, status, r in rows]


@router.get("/{key}")
def detail(key: str, db_path: DbPathDep) -> Record:
    with managed_connection(db_path) as db:
        row = db.execute(
            "SELECT snapshot,state,report FROM forward_runs WHERE id=?", (key,)
        ).fetchone()
    if not row:
        raise NotFoundError("Unknown experiment")
    return dict(**json.loads(row[0]), state=row[1], paper=json.loads(row[2]))


@router.post("/{key}/stop")
def stop(key: str, db_path: DbPathDep) -> Record:
    with managed_connection(db_path) as db:
        db.execute("UPDATE forward_runs SET state='stopped' WHERE id=?", (key,))
    return detail(key, db_path)


@router.post("/{key}/bars")
def append(key: str, body: Batch, db_path: DbPathDep) -> Record:
    now = int(time.time())
    with managed_connection(db_path) as db:
        row = db.execute(
            "SELECT snapshot,state,revision,report FROM forward_runs WHERE id=?", (key,)
        ).fetchone()
        if not row:
            raise NotFoundError("Unknown experiment")
        snap = json.loads(row[0])
        if row[1] != "active" or (body.provider, body.instrument) != (
            snap["provider"],
            snap["instrument"],
        ):
            raise ConflictError("Stopped run or feed mismatch")
        tape = {
            ts: raw
            for ts, raw in db.execute(
                "SELECT ts,candle FROM forward_bars WHERE run_id=? ORDER BY ts", (key,)
            )
        }
    latest = max(tape, default=0)
    added = []
    previous = -1
    for c in body.bars:
        if c.ts <= previous or c.ts < snap["starts_at"] or c.ts + 300 > now:
            raise ValidationError("Expected ordered closed bars after activation")
        previous = c.ts
        raw = c.model_dump_json()
        if c.ts in tape:
            if tape[c.ts] != raw:
                raise ConflictError("Cannot revise a recorded candle")
            continue
        if c.ts <= latest:
            raise ConflictError("Cannot insert into a recorded gap")
        tape[c.ts] = raw
        added.append((key, c.ts, raw, now))
    if not added:
        return dict(json.loads(row[3]))
    if len(tape) > 20000:
        raise ConflictError("Tape limit reached. Start a new experiment")
    report = simulate(snap, [Candle.model_validate_json(raw).bar() for raw in tape.values()])
    previous_report = json.loads(row[3])
    prior = previous_report.get("evaluation")
    if prior and previous_report["ledger"] != report["ledger"][: len(previous_report["ledger"])]:
        raise ConflictError("Recorded trades changed during replay. Start a new experiment.")
    report["evaluation"] = evaluate(snap, report["ledger"], prior)
    report.update(received=now, lag_seconds=now - report["last"] - 300)
    with managed_connection(db_path) as db:
        changed = db.execute(
            """UPDATE forward_runs SET revision=revision+1,report=?
            WHERE id=? AND revision=? AND state='active'""",
            (json.dumps(report), key, row[2]),
        )
        if not changed.rowcount:
            raise ConflictError("Run changed. Refresh before retrying")
        db.executemany("INSERT INTO forward_bars VALUES(?,?,?,?)", added)
    return report


@router.post("/{key}/evaluate")
def review(key: str, db_path: DbPathDep) -> Record:
    """Backfill a saved M11 run without modifying its feed or replaying prices."""
    with managed_connection(db_path) as db:
        row = db.execute(
            "SELECT snapshot,report,revision FROM forward_runs WHERE id=?", (key,)
        ).fetchone()
        if not row:
            raise NotFoundError("Unknown experiment")
        report = json.loads(row[1])
        assessment = evaluate(json.loads(row[0]), report.get("ledger", []))
        if report.get("evaluation") != assessment:
            report["evaluation"] = assessment
            changed = db.execute(
                "UPDATE forward_runs SET report=?,revision=revision+1 WHERE id=? AND revision=?",
                (json.dumps(report), key, row[2]),
            )
            if not changed.rowcount:
                raise ConflictError("Run changed. Refresh before retrying")
    return assessment
