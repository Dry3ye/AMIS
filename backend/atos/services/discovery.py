"""Single-worker discovery campaigns using the AMIS campaign, trial and run ledgers."""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from atos.db.campaign_repository import Job, JobRepository
from atos.db.connection import managed_connection
from atos.db.spec_repository import ResearchRunRepository
from atos.errors import ConflictError, NotFoundError, ValidationError
from atos.research.agent import Agent
from atos.research.discovery import Plan, assess, propose
from atos.research.execution_costs import ResearchCosts
from atos.research.session_sim import SizingPolicy
from atos.services import atlas
from atos.services.intelligence import Question, providers, scope
from atos.services.session_backtest import SessionRunRequest, SessionRunService
from atos.strat.session import SessionConfig
from atos.strat.session.studio import Rule

KIND = "discovery_v1"
logger = logging.getLogger(__name__)


def now() -> str:
    return datetime.now(UTC).isoformat()


def catalog(db: Path) -> list[dict[str, str]]:
    with managed_connection(db) as conn:
        return [
            {"id": key, "name": name, "status": status}
            for key, name, status in conn.execute(
                """SELECT j.job_id,c.name,j.status FROM research_jobs j
               JOIN research_campaigns c USING(campaign_id)
               WHERE j.job_type=? ORDER BY j.created_at DESC LIMIT 100""",
                (KIND,),
            )
        ]


def find(db: Path, key: str) -> Job:
    job = JobRepository(db).get(key)
    if job.job_type != KIND:
        raise NotFoundError("Unknown discovery campaign")
    return job


def capabilities() -> dict[str, Any]:
    packages = [
        "optuna",
        "vectorbt",
        "deap",
        "sklearn",
        "xgboost",
        "lightgbm",
        "shap",
        "polars",
        "duckdb",
        "mlflow",
        "quantstats",
        "langgraph",
    ]
    missing = [name for name in packages if find_spec(name) is None]
    return {"missing": missing, "providers": providers()}


def submit(db: Path, plan: Plan) -> str:
    if plan.ai:
        available = capabilities()
        if available["missing"]:
            raise ValidationError("Start AMIS with bash amis.sh --ai to install research libraries")
        if plan.risk_usd >= plan.capital or 2 * plan.fee_per_fill_usd >= plan.risk_usd:
            raise ValidationError("Risk must exceed two fees and stay below the initial balance")
        if plan.markets:
            raise ValidationError("Choose one dataset for AI research")
        if plan.provider != "offline" and (
            plan.candidates < 5 or plan.provider not in available["providers"]
        ):
            raise ValidationError("Configure your adviser and request at least five trials")
        if plan.provider == "openai" and not plan.cloud_consent:
            raise ValidationError("Approve sharing the objective and training summary with OpenAI")
    elif plan.parallel or plan.provider != "offline":
        raise ValidationError("Enable AI research first")
    ctx = scope(db, Question(dataset_id=plan.dataset_id, prompt="discovery"))
    extra = [scope(db, Question(dataset_id=m.dataset_id, prompt="discovery")) for m in plan.markets]
    if extra and len({c["instrument"] for c in [ctx, *extra]}) != 1 + len(extra):
        raise ValidationError("Choose one dataset per instrument")
    if any(c["fixture"] != ctx["fixture"] for c in extra):
        raise ValidationError("Keep synthetic rehearsals separate from imported history")
    recipe = None
    if plan.atlas_ids or plan.atlas_digest:
        recipe = atlas.blend(plan.atlas_ids)
        if (
            plan.seed_rule
            or plan.explore_context
            or not recipe["supported"]
            or recipe["digest"] != plan.atlas_digest
        ):
            raise ValidationError("Review the current Atlas proposal as the sole seed")
    key = "search." + uuid.uuid4().hex[:16]
    with managed_connection(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute(
            "SELECT 1 FROM research_jobs WHERE job_type=? AND status IN ('queued','running')",
            (KIND,),
        ).fetchone():
            raise ConflictError("A discovery campaign is active")
        base = recipe["rule"] if recipe else None
        if plan.seed_rule:
            row = conn.execute(
                "SELECT definition FROM studio_rules WHERE rule_id=?", (plan.seed_rule,)
            ).fetchone()
            if not row:
                raise NotFoundError("Seed rule not found")
            base = json.loads(row[0])
        dates = conn.execute(
            """SELECT MIN(occurred_at),COUNT(*) FROM market_bars
            WHERE dataset_id=? GROUP BY substr(occurred_at,1,10) ORDER BY 1""",
            (plan.dataset_id,),
        ).fetchall()
        if len(dates) < 5:
            raise ValidationError("Select at least five UTC dates")
        pivot = len(dates) * 7 // 10
        cut = dates[pivot][0] if not extra else dates[pivot][0][:10] + "T00:00:00+00:00"
        train = sum(x[1] for x in dates[:pivot])
        later = sum(x[1] for x in dates[pivot:])
        for market in plan.markets:
            counts = conn.execute(
                """SELECT occurred_at>=?, COUNT(*),
                COUNT(DISTINCT substr(occurred_at,1,10)) FROM market_bars
                WHERE dataset_id=? GROUP BY 1 ORDER BY 1""",
                (cut, market.dataset_id),
            ).fetchall()
            if len(counts) != 2 or counts[0][2] < 3 or counts[1][2] < 2:
                raise ValidationError("Need three training dates and two later dates per market")
            train += counts[0][1]
            later += counts[1][1]
        start = now()
        inputs = {
            "plan": plan.model_dump(),
            "context": ctx,
            "base": base,
            "cut": cut,
            "atlas": recipe,
            "additional": extra,
            "train_bars": train,
            "later_bars": later,
            "policy": "v1: 30 trades, 20 dates, per-session coverage, positive score. "
            "Freeze one candidate before later data.",
        }
        budget = inputs["train_bars"] * plan.candidates + 2 * inputs["later_bars"]
        payload = json.dumps(inputs, sort_keys=True)
        conn.execute(
            """INSERT INTO research_campaigns(campaign_id,name,hypothesis_id,max_trials,
        max_wall_seconds,max_bars,config,created_at) VALUES(?,?,?,?,?,?,?,?)""",
            (key, plan.name, KIND, plan.candidates + 2, plan.minutes * 60, budget, payload, start),
        )
        conn.execute(
            """INSERT INTO research_jobs(job_id,campaign_id,job_type,status,
            inputs_hash,inputs,total,created_at) VALUES(?,?,?,'queued',?,?,?,?)""",
            (
                key,
                key,
                KIND,
                hashlib.sha256(payload.encode()).hexdigest(),
                payload,
                plan.candidates + 2,
                start,
            ),
        )
    return key


def record(db: Path, key: str, rule: Rule, parent: str | None, index: int, stage: str) -> None:
    with managed_connection(db) as conn:
        conn.execute(
            """INSERT OR IGNORE INTO studio_rules
        (rule_id,label,definition,hypothesis,parent_id,generation)
        VALUES(?,?,?,?,?,?)""",
            (
                rule.key,
                f"{rule.trigger} · {key[-6:]} #{index + 1}",
                rule.model_dump_json(),
                rule.hypothesis(),
                parent,
                index,
            ),
        )
        conn.execute(
            """UPDATE research_jobs SET checkpoint=? WHERE job_id=?""",
            (
                json.dumps(
                    {
                        "rule": rule.model_dump(),
                        "hypothesis": rule.hypothesis(),
                        "stage": stage,
                        "parent": parent,
                    }
                ),
                key,
            ),
        )


def history(db: Path, key: str) -> list[dict[str, Any]]:
    with managed_connection(db) as conn:
        return [
            json.loads(r[0])
            for r in conn.execute(
                "SELECT note FROM research_trials WHERE campaign_id=? ORDER BY trial_index", (key,)
            )
        ]


def checkpoint(db: Path, key: str, i: int, row: dict[str, Any]) -> None:
    with managed_connection(db) as conn:
        conn.execute(
            """INSERT INTO research_trials(campaign_id,job_id,trial_index,parameters,score,
          metric,trades,discarded,note,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                key,
                key,
                i,
                json.dumps(row["rule"]),
                row["score"],
                "adjusted_lower_r",
                row["trades"],
                int(row["reason"] != "eligible"),
                json.dumps(row),
                now(),
            ),
        )
        conn.execute(
            """UPDATE research_jobs SET processed=?,trials_used=?,progress=?*1.0/total,
         checkpoint=NULL WHERE job_id=?""",
            (i + 1, i + 1, i + 1, key),
        )


def simulate(
    db: Path, inputs: dict[str, Any], plan: Plan, rule: Rule, stage: str
) -> dict[str, Any]:
    ctx = inputs["context"]
    if scope(db, Question(dataset_id=plan.dataset_id, prompt="discovery")) != ctx:
        raise ConflictError("Dataset changed")
    cut = datetime.fromisoformat(inputs["cut"])
    symbol = ctx["instrument"]
    result = SessionRunService(db).run(
        SessionRunRequest(
            instrument_id=symbol,
            dataset_id=plan.dataset_id,
            start=None if stage == "train" else cut,
            end=cut if stage == "train" else None,
            model=rule.key,
            sizing=SizingPolicy(mode="fixed_risk", risk_usd=plan.risk_usd) if plan.ai else None,
            rule=rule,
            config=SessionConfig(instrument_id=symbol, target_r=rule.target_r, stop_max_atr=2.51),
            costs=ResearchCosts(**plan.costs(1.5 if stage == "stress" else 1)),
        )
    )
    if result.report["dataset_checksum"] != ctx["revision"]:
        raise ConflictError("Dataset changed")
    trades = ResearchRunRepository(db).list_trades(result.run_id)
    row = assess(plan, rule, result.report, trades, stage)
    if plan.ai:
        row.update(
            profit_factor=result.report["profit_factor"],
            intrabar_dd_pct=100 * result.report["max_intrabar_drawdown"] / plan.capital,
            winning_only=bool(trades) and all(t["net_pnl"] > 0 for t in trades),
        )
        if row["reason"] == "eligible":
            if row["trades"] < plan.min_trades:
                row["reason"] = "insufficient"
            elif not row["winning_only"] and (row["profit_factor"] or 0) < plan.min_pf:
                row["reason"] = "profit_factor"
            elif row["intrabar_dd_pct"] > plan.max_dd_pct:
                row["reason"] = "drawdown"
    return row


def campaign_open(db: Path, key: str) -> bool:
    with managed_connection(db) as conn:
        return bool(
            conn.execute(
                "SELECT 1 FROM research_campaigns WHERE campaign_id=? AND status='open'", (key,)
            ).fetchone()
        )


def execute(db: Path, key: str) -> None:
    jobs = JobRepository(db)
    job = jobs.claim(key)
    rows = history(db, key)
    status = "completed"
    outcome = "No candidate qualified"
    error = None
    agent = None
    resumed = bool(rows)
    try:
        plan = Plan.model_validate(job.inputs["plan"])
        base = Rule.model_validate(job.inputs["base"]) if job.inputs["base"] else None
        if plan.ai:
            agent = Agent(db, key, plan, job.inputs)
        for i in range(len(rows), plan.candidates + 2):
            if jobs.cancel_wanted(key) or not campaign_open(db, key):
                status = outcome = "cancelled"
                break
            if (
                datetime.now(UTC) - datetime.fromisoformat(job.created_at)
            ).total_seconds() >= plan.minutes * 60:
                status = outcome = "budget_exhausted"
                break
            info = None
            if i < plan.candidates:
                if agent:
                    proposal = agent.graph.invoke(dict(rows=rows, resumed=resumed))
                    rule, parent, info = proposal["rule"], proposal["parent"], proposal["agent"]
                else:
                    rule, parent = propose(
                        plan.seed, base, rows, explore_context=plan.explore_context
                    )
                stage = "train"
            else:
                if job.inputs["context"]["fixture"]:
                    outcome = "Synthetic rehearsal only"
                    break
                eligible = [x for x in rows if x["stage"] == "train" and x["reason"] == "eligible"]
                if not eligible:
                    break
                winner = max(eligible, key=lambda x: x["score"])
                rule = Rule.model_validate(winner["rule"])
                parent = None
                stage = "validation" if i == plan.candidates else "stress"
            if agent and jobs.cancel_wanted(key):
                status = outcome = "cancelled"
                break
            if (
                agent
                and (datetime.now(UTC) - datetime.fromisoformat(job.created_at)).total_seconds()
                >= plan.minutes * 60
            ):
                status = outcome = "budget_exhausted"
                break
            record(db, key, rule, parent, i, stage)
            row = simulate(db, job.inputs, plan, rule, stage)
            if plan.markets:
                results = [dict(row, instrument=job.inputs["context"]["instrument"])]
                for market, context in zip(plan.markets, job.inputs["additional"], strict=True):
                    if jobs.cancel_wanted(key) or not campaign_open(db, key):
                        status = outcome = "cancelled"
                        break
                    if (
                        datetime.now(UTC) - datetime.fromisoformat(job.created_at)
                    ).total_seconds() >= plan.minutes * 60:
                        status = outcome = "budget_exhausted"
                        break
                    trial = simulate(
                        db,
                        {**job.inputs, "context": context},
                        plan.model_copy(update=market.model_dump()),
                        rule,
                        stage,
                    )
                    results.append(dict(trial, instrument=context["instrument"]))
                if status != "completed":
                    break
                row = combine(results)
            row.update(parent=parent, index=i + 1)
            if agent:
                row["agent"] = info or {"source": "Frozen finalist", "tracking": agent.run}
                agent.log(row, ResearchRunRepository(db).list_trades(row["run_id"]))
            checkpoint(db, key, i, row)
            rows.append(row)
        if status == "completed" and rows and rows[-1]["stage"] == "stress":
            outcome = (
                "Further research only"
                if all(x["reason"] == "eligible" for x in rows[-2:])
                else "Forward screen failed"
            )
    except Exception as exc:
        logger.exception("Discovery interrupted")
        status = outcome = "failed"
        error = f"{type(exc).__name__}. Check the dataset and API log."
    if status == "completed" and jobs.cancel_wanted(key):
        status = outcome = "cancelled"
    if agent:
        try:
            agent.close(status)
        except Exception:
            logger.exception("Tracking cleanup failed")
    jobs.finish(key, status=status, result={"outcome": outcome}, trials_used=len(rows), error=error)
    with managed_connection(db) as conn:
        conn.execute(
            "UPDATE research_campaigns SET status='closed',closed_at=? WHERE campaign_id=?",
            (now(), key),
        )


def recover(db: Path) -> None:
    """One API worker owns this local database. Never silently restart compute on boot."""
    with managed_connection(db) as conn:
        conn.execute(
            """UPDATE research_jobs SET status='interrupted'
         WHERE job_type=? AND status IN ('queued','running')""",
            (KIND,),
        )


def resume(db: Path, key: str) -> None:
    with managed_connection(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute(
            "SELECT 1 FROM research_jobs WHERE job_type=? AND status IN ('queued','running')",
            (KIND,),
        ).fetchone():
            raise ConflictError("A discovery campaign is active")
        if not conn.execute(
            """UPDATE research_jobs SET status='queued' WHERE job_id=?
        AND job_type=? AND status='interrupted'""",
            (key, KIND),
        ).rowcount:
            raise ConflictError("Only interrupted discovery campaigns can resume")


def combine(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Report the failing market first, then the lowest confidence bound."""
    weakest = min(
        results,
        key=lambda r: (
            r["reason"] == "eligible",
            r["score"] if r["score"] is not None else float("-inf"),
        ),
    )
    scores = [r["score"] for r in results]
    return {**weakest, "markets": results, "score": None if None in scores else min(scores)}
