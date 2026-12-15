"""Forward-only paper sessions using the same interpreter and immutable completed bars."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from atos.db.connection import managed_connection
from atos.domain.bar_validation import parse_timeframe
from atos.errors import ConflictError, NotFoundError, ValidationError
from atos.research.pine import data
from atos.research.pine.language import compile_pine
from atos.research.pine.metrics import summarize
from atos.research.pine.runtime import Runtime
from atos.research.pine.variants import names, walk
from atos.research.session_sim import SessionBar
from atos.services.pine_workbench import get


def encode(bars: list[SessionBar]) -> list[dict[str, Any]]:
    return [
        {
            "time": b.timestamp.isoformat(),
            "open": b.open,
            "high": b.high,
            "low": b.low,
            "close": b.close,
        }
        for b in bars
    ]


def decode(rows: list[dict[str, Any]]) -> list[SessionBar]:
    return [
        SessionBar(data.stamp(r["time"]), r["open"], r["high"], r["low"], r["close"]) for r in rows
    ]


def create(db: Path, job_id: str, clock: datetime | None = None) -> str:
    job = get(db, job_id)
    if job["status"] != "completed":
        raise ValidationError("Complete the research job before starting paper tracking")
    report = job["report"]
    program = compile_pine(report["exported_source"])
    if any("barstate.islast" in names(s.value) for s in walk(program.statements)) or any(
        "barstate.islast" in names(body) for _, body in program.functions.values()
    ):
        raise ValidationError(
            "Paper sessions require prefix-stable logic; barstate.islast is unsupported"
        )
    if job["plan"].get("lower_dataset_id"):
        raise ValidationError(
            "Paper feed accepts parent bars only. Use a study without "
            "lower-timeframe fill data so research and paper assumptions match."
        )
    plan = job["plan"]
    bars, meta = data.load(db, plan["dataset_id"], plan.get("start"), plan.get("end"))
    clock = clock or datetime.now(UTC)
    interval = meta["audit"]["timeframe_seconds"]
    seed = [b for b in bars if b.timestamp + timedelta(seconds=interval) <= clock][-1000:]
    if not seed:
        raise ValidationError("No completed historical bars for paper warmup")
    key = "pine.paper." + uuid4().hex
    settings = {
        "job_id": job_id,
        "costs": report["costs"],
        "interval": interval,
        "instrument": report["instrument"],
        "feed": "completed bars supplied through the local API/CSV; "
        "no automatic live provider connection",
    }
    with managed_connection(db) as conn:
        conn.execute(
            (
                "INSERT INTO pine_paper_sessions(session_id,source,settings,seed,crea"
                "ted_at) VALUES(?,?,?,?,?)"
            ),
            (
                key,
                report["exported_source"],
                json.dumps(settings),
                json.dumps(encode(seed)),
                clock.isoformat(),
            ),
        )
    return key


def read(db: Path, key: str) -> dict[str, Any]:
    with managed_connection(db) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM pine_paper_sessions WHERE session_id=?", (key,)
        ).fetchone()
    if not row:
        raise NotFoundError("Unknown paper session")
    result = dict(row)
    for name in ("settings", "seed", "bars", "report"):
        result[name] = json.loads(result[name])
    return result


def catalog(db: Path) -> list[dict[str, Any]]:
    with managed_connection(db) as conn:
        rows = conn.execute(
            "SELECT session_id,active,created_at,revision FROM "
            "pine_paper_sessions ORDER BY rowid DESC LIMIT 100"
        ).fetchall()
    return [
        {"session_id": r[0], "active": bool(r[1]), "created_at": r[2], "revision": r[3]}
        for r in rows
    ]


def append(
    db: Path,
    key: str,
    csv: str,
    timezone: str = "UTC",
    clock: datetime | None = None,
    instrument: str | None = None,
    timeframe: str | None = None,
) -> dict[str, Any]:
    session = read(db, key)
    if not session["active"]:
        raise ConflictError("Paper session is stopped")
    clock = clock or datetime.now(UTC)
    incoming = [b for b, _ in data.read_csv(csv, timezone)]
    previous = decode(session["bars"])
    seed = decode(session["seed"])
    interval = session["settings"]["interval"]
    if instrument is not None and instrument != session["settings"]["instrument"]:
        raise ValidationError("Paper instrument does not match this session")
    if timeframe is not None and parse_timeframe(timeframe) != interval:
        raise ValidationError("Paper timeframe does not match this session")
    by_time = {b.timestamp: b for b in previous}
    fresh = []
    for bar in incoming:
        if bar.timestamp in by_time:
            if by_time[bar.timestamp] != bar:
                raise ConflictError(
                    "An already accepted paper candle changed; create a new session instead"
                )
            continue
        if bar.timestamp < data.stamp(session["created_at"]):
            raise ValidationError(
                "Paper feed cannot accept bars predating session creation; "
                "use historical replay for those"
            )
        if bar.timestamp + timedelta(seconds=interval) > clock:
            raise ValidationError("Paper feed accepts completed bars only")
        if bar.timestamp <= (previous[-1].timestamp if previous else seed[-1].timestamp):
            raise ValidationError("New paper bars must follow accepted history")
        fresh.append(bar)
    if not fresh:
        return {"accepted": 0, "revision": session["revision"], "report": session["report"]}
    combined = previous + fresh
    if len(combined) > 250000:
        raise ValidationError("Paper session bar limit reached; archive and start a new session")
    data.audit(seed + combined, str(interval // 60) + "m")
    runtime = Runtime(
        compile_pine(session["source"]),
        **session["settings"]["costs"],
        record_curve=True,
        trade_start=len(seed),
        max_seconds=180,
        instruction_limit=100_000_000,
    )
    result = summarize(runtime.run(seed + combined), detail=True)
    result["equity_curve"] = [
        p for p in result["equity_curve"] if p["time"] >= session["created_at"]
    ]
    result["forward_bar_count"] = len(combined)
    result["last_bar"] = combined[-1].timestamp.isoformat()
    result["assumption"] = (
        "All accepted bars are appended after session creation; paper replay "
        "uses the research runtime. No broker orders are sent."
    )
    with managed_connection(db) as conn:
        updated = conn.execute(
            (
                "UPDATE pine_paper_sessions SET bars=?,report=?,revision=revision+1 "
                "WHERE session_id=? AND revision=? AND active=1"
            ),
            (
                json.dumps(encode(combined)),
                json.dumps(result, allow_nan=False),
                key,
                session["revision"],
            ),
        ).rowcount
    if updated != 1:
        raise ConflictError("Paper feed changed concurrently; refresh before retrying")
    return {"accepted": len(fresh), "revision": session["revision"] + 1, "report": result}


def stop(db: Path, key: str) -> None:
    read(db, key)
    with managed_connection(db) as conn:
        conn.execute("UPDATE pine_paper_sessions SET active=0 WHERE session_id=?", (key,))
