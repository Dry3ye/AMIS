"""Recoverable, bounded Pine research. Final data never participates in selection."""

from __future__ import annotations

import difflib
import hashlib
import json
import math
import random
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from atos.db.connection import managed_connection
from atos.errors import ConflictError, NotFoundError, ValidationError
from atos.research.pine import data
from atos.research.pine.language import compile_pine
from atos.research.pine.metrics import score, summarize
from atos.research.pine.models import Plan
from atos.research.pine.runtime import Runtime
from atos.research.pine.variants import SIZING, describe, guard_variant, safety
from atos.services.pine_lab import export_source, validate_overrides

VERSION = "pine-research-1.0"
_workers: dict[str, tuple[threading.Thread, threading.Event]] = {}
_workers_lock = threading.Lock()


def now() -> str:
    return datetime.now(UTC).isoformat()


def economics(plan: Plan, meta: dict[str, Any]) -> dict[str, Any]:
    spec = meta.get("spec", {})
    quote = spec.get("quote_currency")
    if quote and quote != plan.account_currency:
        raise ValidationError("Account and dataset quote currency must match")
    tick = plan.tick_size if plan.tick_size is not None else spec.get("tick_size")
    point = plan.point_value if plan.point_value is not None else spec.get("multiplier")
    if tick is None or point is None:
        raise ValidationError("Supply tick size and point value or import an explicit dataset spec")
    for field, value in (("tick size", tick), ("point value", point)):
        if not math.isfinite(float(value)) or float(value) <= 0:
            raise ValidationError(f"Invalid {field} in dataset specification")
    return {
        "tick_size": float(tick),
        "point_value": float(point),
        "quantity_step": plan.quantity_step
        if plan.quantity_step is not None
        else spec.get("quantity_step"),
        "minimum_quantity": plan.minimum_quantity
        if plan.minimum_quantity is not None
        else spec.get("minimum_quantity", 0),
        "spread": plan.spread_price,
        "fee": plan.fee_per_fill,
        "max_quantity": plan.max_quantity,
        "timeframe": str(meta["audit"]["timeframe_seconds"] // 60),
    }


def candidates(db: Path, plan: Plan) -> list[dict[str, Any]]:
    program = compile_pine(plan.source)
    protected = set(safety(program)["sizing_dependencies"])
    for name, values in plan.search.items():
        entry = next((i for i in program.inputs if i["name"] == name), None)
        if entry is None or name in protected or SIZING.search(name + " " + entry.get("title", "")):
            raise ValidationError(f"Keep position-sizing inputs fixed: {name}")
        for value in values:
            validate_overrides(program, {name: value})
    originals = [
        {
            "label": "Original",
            "source": plan.source,
            "hypothesis": "Unmodified baseline",
            "origin": "baseline",
        }
    ]
    if plan.builtin_rules:
        for mode in ("trend", "momentum", "candle"):
            originals.append(guard_variant(plan.source, mode))
    for variant in plan.variants:
        originals.append(
            describe(plan.source, variant.source, variant.label, variant.hypothesis, "manual")
        )
    if plan.proposal_id:
        with managed_connection(db) as conn:
            row = conn.execute(
                "SELECT parent_hash,proposal FROM pine_proposals WHERE proposal_id=?",
                (plan.proposal_id,),
            ).fetchone()
        if not row or row[0] != hashlib.sha256(plan.source.encode()).hexdigest():
            raise ValidationError("AI proposal belongs to a different source; draft again")
        proposal = json.loads(row[1])
        selected = [c for c in proposal["candidates"] if c["sha256"] in plan.proposal_candidates]
        if len(selected) != len(set(plan.proposal_candidates)):
            raise ValidationError("Unknown reviewed AI candidate")
        originals.extend(selected)
    if len({p["source"] for p in originals}) > plan.candidates:
        raise ValidationError(
            "Candidate budget cannot include all reviewed rule variants; "
            "increase it or disable some variants"
        )
    pool: list[dict[str, Any]] = []
    seen = set()

    def add(parent: dict[str, Any], overrides: dict[str, Any]) -> None:
        source = export_source(compile_pine(parent["source"]), overrides)
        key = hashlib.sha256(source.encode()).hexdigest()
        if key in seen or len(pool) >= plan.candidates:
            return
        seen.add(key)
        pool.append({**parent, "source": source, "overrides": overrides, "sha256": key})

    for parent in originals:
        add(parent, {})
    rng = random.Random(plan.seed)
    for _ in range(plan.candidates * 40):
        if len(pool) >= plan.candidates or not plan.search:
            break
        parent = rng.choice(originals)
        overrides = {k: rng.choice(v) for k, v in plan.search.items()}
        parameters = {i["name"]: overrides.get(i["name"], i["default"]) for i in program.inputs}
        if (
            "stopFib" in parameters
            and "entryFib" in parameters
            and parameters["stopFib"] <= parameters["entryFib"]
        ):
            continue
        add(parent, overrides)
    return pool


def submit(db: Path, plan: Plan) -> str:
    bars, meta = data.load(db, plan.dataset_id, plan.start, plan.end, plan.max_bars)
    options = economics(plan, meta)
    dates = sorted({b.timestamp.date().isoformat() for b in bars})
    if len(dates) < 15:
        raise ValidationError("A major-release study needs at least 15 UTC dates")
    first = max(3, int(len(dates) * 0.6))
    second = max(first + 2, int(len(dates) * 0.8))
    if second >= len(dates) - 1:
        raise ValidationError("Need at least two final-test dates")
    pool = candidates(db, plan)
    if len(pool) * (plan.folds + 1) + 25 > plan.max_evaluations:
        raise ValidationError("Increase the evaluation budget or reduce candidates/folds")
    intrabar_hash = None
    if plan.lower_dataset_id:
        mapped = data.intrabars(db, bars, meta, plan.lower_dataset_id, options["tick_size"])
        intrabar_hash = data.digest([child for children in mapped.values() for child in children])
    key = "pine.job." + uuid4().hex
    start, end = (
        dates[second],
        (bars[-1].timestamp + timedelta(seconds=meta["audit"]["timeframe_seconds"])).isoformat(),
    )
    checkpoint = {
        "pool": pool,
        "cache": {},
        "costs": options,
        "audit": meta["audit"],
        "instrument": meta["symbol"],
        "dataset_hash": meta["audit"]["sha256"],
        "intrabar_hash": intrabar_hash,
        "cuts": [dates[first], dates[second]],
        "phase": "queued",
        "evaluations": 0,
        "total_budget": plan.max_evaluations,
        "reused_final": False,
        "runtime_version": VERSION,
    }
    with managed_connection(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        # Reserve before execution so concurrent submissions cannot silently consume one holdout.
        reused = conn.execute(
            "SELECT job_id FROM pine_final_exposures "
            "WHERE dataset_hash=? AND starts<? AND ends>? LIMIT 1",
            (checkpoint["dataset_hash"], end, start),
        ).fetchone()
        if reused and not plan.allow_reused_final:
            raise ConflictError(
                "This final window is already reserved/exposed by another study. Use "
                "fresh history or explicitly acknowledge reuse; it cannot be called "
                "untouched."
            )
        checkpoint["reused_final"] = bool(reused)
        conn.execute(
            "INSERT INTO pine_jobs(job_id,status,plan,checkpoint) VALUES(?,'queued',?,?)",
            (key, plan.model_dump_json(), json.dumps(checkpoint)),
        )
        conn.execute(
            "INSERT INTO pine_final_exposures(job_id,dataset_hash,starts,ends) VALUES(?,?,?,?)",
            (key, checkpoint["dataset_hash"], start, end),
        )
    return key


def get(db: Path, key: str, *, public: bool = False) -> dict[str, Any]:
    with managed_connection(db) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM pine_jobs WHERE job_id=?", (key,)).fetchone()
    if not row:
        raise NotFoundError("Unknown Pine research job")
    result = dict(row)
    for field in ("plan", "checkpoint", "report"):
        result[field] = json.loads(result[field]) if result[field] else None
    if public:
        cp = result.pop("checkpoint")
        result["progress"] = {
            k: cp.get(k) for k in ("phase", "evaluations", "total_budget", "cuts", "reused_final")
        }
        result["candidate_count"] = len(cp.get("pool", []))
        result.pop("plan")
    return result


def catalog(db: Path) -> list[dict[str, Any]]:
    with managed_connection(db) as conn:
        rows = conn.execute(
            "SELECT job_id,status,created_at,error FROM pine_jobs ORDER BY rowid DESC LIMIT 100"
        ).fetchall()
    return [{"job_id": r[0], "status": r[1], "created_at": r[2], "error": r[3]} for r in rows]


def checkpoint(db: Path, key: str, cp: dict[str, Any]) -> None:
    with managed_connection(db) as conn:
        conn.execute(
            "UPDATE pine_jobs SET checkpoint=?,updated_at=? WHERE job_id=?",
            (json.dumps(cp, allow_nan=False), now(), key),
        )


def cancel(db: Path, key: str) -> None:
    get(db, key)
    with managed_connection(db) as conn:
        conn.execute(
            (
                "UPDATE pine_jobs SET cancel_requested=1,updated_at=? WHERE job_id=? "
                "AND status IN ('queued','running','interrupted')"
            ),
            (now(), key),
        )
        conn.execute(
            (
                "UPDATE pine_jobs SET status='cancelled' WHERE job_id=? AND status "
                "IN ('queued','interrupted')"
            ),
            (key,),
        )
        conn.execute(
            (
                "DELETE FROM pine_final_exposures WHERE job_id=? AND exposed=0 AND "
                "EXISTS(SELECT 1 FROM pine_jobs WHERE job_id=? AND "
                "status='cancelled')"
            ),
            (key, key),
        )


def resume(db: Path, key: str) -> None:
    job = get(db, key)
    if job["status"] not in ("interrupted",):
        raise ConflictError("Only interrupted jobs can resume their immutable plan/checkpoints")
    with managed_connection(db) as conn:
        conn.execute(
            (
                "UPDATE pine_jobs SET status='queued',cancel_requested=0,error=NULL,u"
                "pdated_at=? WHERE job_id=? AND status='interrupted'"
            ),
            (now(), key),
        )


def recover(db: Path) -> None:
    with managed_connection(db) as conn:
        conn.execute(
            (
                "UPDATE pine_jobs SET status='interrupted',error='API restarted; "
                "resume the saved plan',updated_at=? WHERE status='running'"
            ),
            (now(),),
        )


def work(db: Path, key: str, stop: threading.Event | None = None) -> None:
    job = get(db, key)
    if job["status"] not in ("queued", "running"):
        return
    with managed_connection(db) as conn:
        changed = conn.execute(
            "UPDATE pine_jobs SET status='running',updated_at=? WHERE job_id=? AND status='queued'",
            (now(), key),
        ).rowcount
    if not changed and job["status"] != "running":
        return
    plan = Plan.model_validate(job["plan"])
    cp = job["checkpoint"]
    deadline = time.monotonic() + plan.minutes * 60 - cp.get("elapsed_seconds", 0)
    started = time.monotonic()
    initial_elapsed = cp.get("elapsed_seconds", 0)
    last_poll = [0.0, False]

    def cancelled() -> bool:
        if stop and stop.is_set():
            return True
        if time.monotonic() - last_poll[0] > 0.2:
            with managed_connection(db) as conn:
                row = conn.execute(
                    "SELECT cancel_requested FROM pine_jobs WHERE job_id=?", (key,)
                ).fetchone()
            last_poll[:] = [time.monotonic(), bool(row and row[0])]
        return bool(last_poll[1])

    try:
        if cp.get("runtime_version") != VERSION:
            raise ValidationError(
                "Resume requires the recorded Pine runtime version; cached results cannot be mixed"
            )
        bars, meta = data.load(db, plan.dataset_id, plan.start, plan.end, plan.max_bars)
        if meta["audit"]["sha256"] != cp["dataset_hash"]:
            raise ValidationError("Historical data changed; cannot resume or compare this study")
        execution = (
            data.intrabars(db, bars, meta, plan.lower_dataset_id, cp["costs"]["tick_size"])
            if plan.lower_dataset_id
            else {}
        )
        if (
            execution
            and data.digest([b for group in execution.values() for b in group])
            != cp["intrabar_hash"]
        ):
            raise ValidationError("Intrabar data changed")
        cuts = cp["cuts"]
        train = [b for b in bars if b.timestamp.date().isoformat() < cuts[0]]
        validation = [b for b in bars if cuts[0] <= b.timestamp.date().isoformat() < cuts[1]]
        final = [b for b in bars if b.timestamp.date().isoformat() >= cuts[1]]
        pool = cp["pool"]

        def evaluate(
            candidate: dict[str, Any],
            selected: list[Any],
            phase: str,
            *,
            stress: bool = False,
            detail: bool = False,
        ) -> dict[str, Any]:
            identifier = phase + ":" + candidate["sha256"] + (":stress" if stress else "")
            if identifier in cp["cache"]:
                cached: dict[str, Any] = cp["cache"][identifier]
                return cached
            if cancelled():
                raise ValidationError("Research cancelled")
            if time.monotonic() > deadline or cp["evaluations"] >= plan.max_evaluations:
                raise ValidationError(
                    "Research compute budget exhausted; completed trials are preserved"
                )
            cp["phase"] = phase
            checkpoint(db, key, cp)
            options = dict(cp["costs"])
            if stress:
                options["spread"] *= plan.cost_stress
                options["fee"] *= plan.cost_stress
            try:
                runtime = Runtime(
                    compile_pine(candidate["source"]),
                    **options,
                    record_curve=detail,
                    cost_multiplier=plan.cost_stress if stress else 1,
                    max_seconds=min(plan.runtime_seconds, max(1, deadline - time.monotonic())),
                    instruction_limit=100_000_000,
                    cancelled=cancelled,
                    execution_bars=execution,
                )
                result = summarize(runtime.run(selected), detail=detail)
                json.dumps(result, allow_nan=False)
            except (ValidationError, ValueError, OverflowError) as exc:
                if cancelled():
                    raise ValidationError("Research cancelled") from exc
                if candidate is pool[0] or phase.startswith("final"):
                    raise
                result = {
                    "trade_count": 0,
                    "net_pnl": 0,
                    "max_close_drawdown": 0,
                    "rejected_orders": 1,
                    "error": str(exc),
                }
            cp["cache"][identifier] = result
            cp["evaluations"] += 1
            cp["elapsed_seconds"] = initial_elapsed + time.monotonic() - started
            checkpoint(db, key, cp)
            return result

        baseline_training = evaluate(pool[0], train, "training")
        trials = []
        for candidate in pool:
            result = evaluate(candidate, train, "training")
            trials.append({"candidate": candidate, "training": result})
        ranked = sorted(
            trials, key=lambda t: score(t["training"], plan.minimum_trades), reverse=True
        )
        shortlist = [t for t in ranked if score(t["training"], plan.minimum_trades) > 0][:3]
        if not any(t["candidate"]["sha256"] == pool[0]["sha256"] for t in shortlist):
            shortlist.append(trials[0])
        baseline_validation = evaluate(pool[0], validation, "validation")
        for trial in shortlist:
            trial["validation"] = evaluate(trial["candidate"], validation, "validation")
        chosen = max(shortlist, key=lambda t: score(t["validation"], plan.validation_min_trades))
        qualifies = (
            chosen["candidate"]["sha256"] != pool[0]["sha256"]
            and score(chosen["training"], plan.minimum_trades)
            > max(0, score(baseline_training, plan.minimum_trades))
            and score(chosen["validation"], plan.validation_min_trades)
            > max(0, score(baseline_validation, plan.validation_min_trades))
        )
        selected = chosen["candidate"] if qualifies else pool[0]
        # Persist a freeze before touching final observations. Resume retains the same choice.
        if cp.get("selected_hash") and cp["selected_hash"] != selected["sha256"]:
            raise ValidationError("Selection changed across resume; final evaluation is blocked")
        cp["selected_hash"] = selected["sha256"]
        cp["selection_reason"] = (
            "Training and validation objective improved at fixed sizing"
            if qualifies
            else "No qualifying training/validation improvement; retain original"
        )
        checkpoint(db, key, cp)
        walk_forward = []
        development = train + validation
        dev_dates = sorted({b.timestamp.date().isoformat() for b in development})
        for fold in range(plan.folds):
            pivot = max(3, len(dev_dates) * (fold + 1) // (plan.folds + 1))
            end = len(dev_dates) * (fold + 2) // (plan.folds + 1)
            if pivot >= end or end > len(dev_dates):
                continue
            training_dates = set(dev_dates[:pivot])
            evaluation_dates = set(dev_dates[pivot:end])
            prior = [b for b in development if b.timestamp.date().isoformat() in training_dates]
            later = [b for b in development if b.timestamp.date().isoformat() in evaluation_dates]
            fold_training = [evaluate(c, prior, f"fold-{fold}-training") for c in pool]
            best = max(range(len(pool)), key=lambda i: score(fold_training[i], plan.minimum_trades))
            if score(fold_training[best], plan.minimum_trades) <= 0:
                best = 0
            outcome = evaluate(pool[best], later, f"fold-{fold}-test")
            walk_forward.append(
                {
                    "fold": fold + 1,
                    "training_end": dev_dates[pivot - 1],
                    "test_start": dev_dates[pivot],
                    "candidate_hash": pool[best]["sha256"],
                    "result": outcome,
                }
            )
        sensitivity = []
        selected_program = compile_pine(selected["source"])
        for name, value in list(selected.get("overrides", {}).items())[:4]:
            spec = next(i for i in selected_program.inputs if i["name"] == name)
            for factor in (0.9, 1.1):
                perturbed_value: Any = max(
                    spec.get("minval", -1e12), min(spec.get("maxval", 1e12), value * factor)
                )
                new_value = (
                    int(round(perturbed_value)) if spec["kind"] == "int" else float(perturbed_value)
                )
                source = export_source(selected_program, {name: new_value})
                perturb = {
                    **selected,
                    "source": source,
                    "sha256": hashlib.sha256(source.encode()).hexdigest(),
                }
                sensitivity.append(
                    {
                        "input": name,
                        "value": new_value,
                        "validation": evaluate(perturb, validation, "sensitivity"),
                    }
                )
        if cancelled():
            raise ValidationError("Research cancelled")
        with managed_connection(db) as conn:
            conn.execute("UPDATE pine_final_exposures SET exposed=1 WHERE job_id=?", (key,))
        original_final = evaluate(pool[0], final, "final-original", detail=True)
        selected_final = (
            original_final
            if selected["sha256"] == pool[0]["sha256"]
            else evaluate(selected, final, "final-selected", detail=True)
        )
        stressed = evaluate(selected, final, "final-stress", stress=True, detail=True)
        # Parameter edits deliberately differ from the strict rule-edit sizing dependency graph.
        difference = "".join(
            difflib.unified_diff(
                plan.source.splitlines(keepends=True),
                selected["source"].splitlines(keepends=True),
                fromfile="original.pine",
                tofile="selected.pine",
            )
        )
        report = {
            "chart_bars": [
                {
                    "time": b.timestamp.isoformat(),
                    "open": b.open,
                    "high": b.high,
                    "low": b.low,
                    "close": b.close,
                }
                for b in final[-2000:]
            ],
            "runtime_version": VERSION,
            "job_id": key,
            "status": "candidate_evaluated" if qualifies else "no_improvement_found",
            "selection_reason": cp["selection_reason"],
            "dataset_id": plan.dataset_id,
            "dataset_hash": cp["dataset_hash"],
            "instrument": cp["instrument"],
            "audit": cp["audit"],
            "costs": cp["costs"],
            "split": {
                "training_bars": len(train),
                "validation_bars": len(validation),
                "final_bars": len(final),
                "validation_start": cuts[0],
                "final_start": cuts[1],
                "final_end": (
                    final[-1].timestamp + timedelta(seconds=meta["audit"]["timeframe_seconds"])
                ).isoformat(),
            },
            "baseline_training": baseline_training,
            "baseline_validation": baseline_validation,
            "baseline_final": original_final,
            "selected_validation": evaluate(selected, validation, "validation"),
            "selected_final": selected_final,
            "cost_stress": stressed,
            "cost_stress_multiplier": plan.cost_stress,
            "walk_forward": walk_forward,
            "sensitivity": sensitivity,
            "selected": selected,
            "trials": [
                {
                    "label": t["candidate"]["label"],
                    "sha256": t["candidate"]["sha256"],
                    "overrides": t["candidate"].get("overrides", {}),
                    "origin": t["candidate"]["origin"],
                    "training": t["training"],
                }
                for t in trials
            ],
            "exported_source": selected["source"],
            "original_source": plan.source,
            "diff": difference,
            "reused_final": cp["reused_final"],
            "evaluations": cp["evaluations"],
            "final_passed_exploratory_screen": selected_final["trade_count"]
            >= plan.validation_min_trades
            and selected_final["net_pnl"] > 0
            and stressed["net_pnl"] > 0
            and not selected_final["rejected_orders"],
            "warnings": [
                (
                    "Pine subset; compare the exported strategy with TradingView. "
                    "Compiler and fill parity are not certified."
                ),
                (
                    "Training/validation select one candidate before final tests; final "
                    "performance cannot change its parameters."
                ),
                (
                    "Repeated/external inspection can contaminate a holdout; reuse "
                    "detection only covers matching AMIS dataset fingerprints."
                ),
                "Equity drawdown is sampled at bar closes; open positions are "
                "excluded from closed P&L.",
                (
                    "Walk-forward folds select using earlier bars only. Candidate "
                    "hypotheses and adaptive searches still need independent "
                    "confirmation."
                ),
                "No live broker orders are routed. Profitability is not guaranteed.",
            ],
        }
        if cancelled():
            raise ValidationError("Research cancelled")
        cp["phase"] = "completed"
        cp["elapsed_seconds"] = initial_elapsed + time.monotonic() - started
        with managed_connection(db) as conn:
            conn.execute(
                "UPDATE pine_jobs SET status='completed',report=?,checkpoint=?,updated_at=? "
                "WHERE job_id=?",
                (json.dumps(report, allow_nan=False), json.dumps(cp, allow_nan=False), now(), key),
            )
    except Exception as exc:
        interrupted = bool(stop and stop.is_set())
        status = "interrupted" if interrupted else "cancelled" if cancelled() else "failed"
        cp["elapsed_seconds"] = initial_elapsed + time.monotonic() - started
        with managed_connection(db) as conn:
            conn.execute(
                "UPDATE pine_jobs SET status=?,error=?,checkpoint=?,updated_at=? WHERE job_id=?",
                (status, str(exc)[:2000], json.dumps(cp), now(), key),
            )
            if status != "interrupted":
                conn.execute(
                    "DELETE FROM pine_final_exposures WHERE job_id=? AND exposed=0", (key,)
                )


def start_worker(db: Path) -> None:
    name = str(db.resolve())
    with _workers_lock:
        if name in _workers and _workers[name][0].is_alive():
            return
        stopping = threading.Event()

        def loop() -> None:
            while not stopping.is_set():
                with managed_connection(db) as conn:
                    row = conn.execute(
                        "SELECT job_id FROM pine_jobs WHERE status='queued' AND NOT "
                        "EXISTS(SELECT 1 FROM pine_jobs WHERE status='running') ORDER BY "
                        "rowid LIMIT 1"
                    ).fetchone()
                if row:
                    work(db, row[0], stopping)
                else:
                    stopping.wait(0.5)

        thread = threading.Thread(target=loop, name="amis-pine-worker", daemon=True)
        _workers[name] = (thread, stopping)
        thread.start()


def stop_worker(db: Path) -> None:
    with _workers_lock:
        item = _workers.get(str(db.resolve()))
    if item:
        item[1].set()
        item[0].join(timeout=3)
