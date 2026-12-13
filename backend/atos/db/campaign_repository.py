"""Persistence for campaigns, background jobs, trials and download state.

Follows the ADR-007 conventions already in ``spec_repository``: a repository
owns its SQL, connections come from ``connection.managed_connection``, and
JSON columns are serialised with ``sort_keys=True`` so a hash of the row is
stable.

The one non-obvious rule: **a job's status transition is guarded in SQL**.
``claim()`` only succeeds from ``queued`` and ``finish()`` only from
``running``, so two workers racing the same job cannot both think they own it,
and a cancelled job cannot be flipped to ``completed`` by a late writer.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atos.db.connection import managed_connection
from atos.errors import NotFoundError, ValidationError

JOB_STATUSES = (
    "queued",
    "running",
    "completed",
    "failed",
    "cancelled",
    "budget_exhausted",
)
TERMINAL_STATUSES = ("completed", "failed", "cancelled", "budget_exhausted")


@dataclass(frozen=True)
class Campaign:
    """A named research effort bound to one pre-registered hypothesis."""

    campaign_id: str
    name: str
    hypothesis_id: str
    phase: str
    status: str
    max_trials: int
    max_wall_seconds: float
    max_bars: int
    parent_campaign_id: str | None
    parent_run_id: str | None
    config: dict[str, Any]
    created_at: str
    closed_at: str | None

    @property
    def is_open(self) -> bool:
        return self.status == "open"

    def to_dict(self) -> dict[str, Any]:
        return {
            "campaign_id": self.campaign_id,
            "name": self.name,
            "hypothesis_id": self.hypothesis_id,
            "phase": self.phase,
            "status": self.status,
            "budget": {
                "max_trials": self.max_trials,
                "max_wall_seconds": self.max_wall_seconds,
                "max_bars": self.max_bars,
            },
            "parent_campaign_id": self.parent_campaign_id,
            "parent_run_id": self.parent_run_id,
            "config": self.config,
            "created_at": self.created_at,
            "closed_at": self.closed_at,
        }


@dataclass(frozen=True)
class Job:
    """One unit of background work inside a campaign."""

    job_id: str
    campaign_id: str
    job_type: str
    status: str
    inputs_hash: str
    inputs: dict[str, Any]
    progress: float
    processed: int
    total: int
    trials_used: int
    cancel_requested: bool
    checkpoint: dict[str, Any] | None
    result: dict[str, Any] | None
    error: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    def to_dict(self, *, include_result: bool = True) -> dict[str, Any]:
        payload = {
            "job_id": self.job_id,
            "campaign_id": self.campaign_id,
            "job_type": self.job_type,
            "status": self.status,
            "inputs_hash": self.inputs_hash,
            "inputs": self.inputs,
            "progress": round(self.progress, 6),
            "processed": self.processed,
            "total": self.total,
            "trials_used": self.trials_used,
            "cancel_requested": self.cancel_requested,
            "checkpoint": self.checkpoint,
            "error": self.error,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }
        if include_result:
            payload["result"] = self.result
        return payload


class CampaignRepository:
    """Create/close campaigns and exercise their budget."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def create(
        self,
        *,
        campaign_id: str,
        name: str,
        hypothesis_id: str,
        phase: str = "explore",
        max_trials: int = 200,
        max_wall_seconds: float = 3600.0,
        max_bars: int = 500_000,
        parent_campaign_id: str | None = None,
        parent_run_id: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> Campaign:
        if phase not in ("explore", "confirm"):
            raise ValidationError("campaign phase must be 'explore' or 'confirm'")
        if max_trials < 1 or max_wall_seconds <= 0 or max_bars < 1:
            raise ValidationError("campaign budgets must be positive")
        if not campaign_id.strip() or not name.strip():
            raise ValidationError("campaign id and name are required")
        created = datetime.now(UTC).isoformat()
        with managed_connection(self.db_path) as conn:
            if parent_campaign_id is not None:
                parent = conn.execute(
                    "SELECT campaign_id FROM research_campaigns WHERE campaign_id = ?",
                    (parent_campaign_id,),
                ).fetchone()
                if parent is None:
                    raise NotFoundError(f"parent campaign not found: {parent_campaign_id}")
            try:
                conn.execute(
                    "INSERT INTO research_campaigns (campaign_id, name, hypothesis_id, "
                    "phase, status, max_trials, max_wall_seconds, max_bars, "
                    "parent_campaign_id, parent_run_id, config, created_at) "
                    "VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?)",
                    (
                        campaign_id,
                        name,
                        hypothesis_id,
                        phase,
                        max_trials,
                        max_wall_seconds,
                        max_bars,
                        parent_campaign_id,
                        parent_run_id,
                        json.dumps(config or {}, sort_keys=True),
                        created,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValidationError(f"campaign '{campaign_id}' already exists") from exc
        return self.get(campaign_id)

    def get(self, campaign_id: str) -> Campaign:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            row = conn.execute(
                "SELECT * FROM research_campaigns WHERE campaign_id = ?", (campaign_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError(f"campaign not found: {campaign_id}")
        return _campaign(row)

    def list_all(self, *, status: str | None = None) -> list[Campaign]:
        sql = "SELECT * FROM research_campaigns"
        params: tuple[Any, ...] = ()
        if status is not None:
            sql += " WHERE status = ?"
            params = (status,)
        sql += " ORDER BY created_at DESC, campaign_id DESC"
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_campaign(row) for row in rows]

    def close(self, campaign_id: str) -> Campaign:
        with managed_connection(self.db_path) as conn:
            cursor = conn.execute(
                "UPDATE research_campaigns SET status = 'closed', closed_at = ? "
                "WHERE campaign_id = ? AND status = 'open'",
                (datetime.now(UTC).isoformat(), campaign_id),
            )
            if cursor.rowcount == 0:
                row = conn.execute(
                    "SELECT status FROM research_campaigns WHERE campaign_id = ?",
                    (campaign_id,),
                ).fetchone()
                if row is None:
                    raise NotFoundError(f"campaign not found: {campaign_id}")
                raise ValidationError(f"campaign '{campaign_id}' is already {row[0]}")
        return self.get(campaign_id)

    def trials_used(self, campaign_id: str) -> int:
        with managed_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(trials_used), 0) FROM research_jobs WHERE campaign_id = ?",
                (campaign_id,),
            ).fetchone()
        return int(row[0])

    def remaining_trials(self, campaign_id: str) -> int:
        campaign = self.get(campaign_id)
        return campaign.max_trials - self.trials_used(campaign_id)

    def history(self, campaign_id: str) -> list[dict[str, Any]]:
        """Every trial in the campaign, across all its jobs.

        This is the view ADR-005 §4 requires promotion review to use: the full
        trial history, in order, with the discarded count visible.
        """
        self.get(campaign_id)
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            rows = conn.execute(
                "SELECT * FROM research_trials WHERE campaign_id = ? ORDER BY trial_index",
                (campaign_id,),
            ).fetchall()
        return [
            {
                "trial_index": row["trial_index"],
                "job_id": row["job_id"],
                "parameters": json.loads(row["parameters"]),
                "score": row["score"],
                "metric": row["metric"],
                "trades": row["trades"],
                "discarded": row["discarded"],
                "note": row["note"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]


class JobRepository:
    """Queue, claim, checkpoint, cancel and finish background jobs."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def enqueue(
        self,
        *,
        job_id: str,
        campaign_id: str,
        job_type: str,
        inputs: dict[str, Any],
        total: int = 0,
    ) -> Job:
        if total < 0:
            raise ValidationError("job total cannot be negative")
        created = datetime.now(UTC).isoformat()
        payload = json.dumps(inputs, sort_keys=True)
        digest = _hash(payload)
        with managed_connection(self.db_path) as conn:
            exists = conn.execute(
                "SELECT campaign_id, status FROM research_campaigns WHERE campaign_id = ?",
                (campaign_id,),
            ).fetchone()
            if exists is None:
                raise NotFoundError(f"campaign not found: {campaign_id}")
            if exists[1] != "open":
                raise ValidationError(f"campaign '{campaign_id}' is {exists[1]}")
            try:
                conn.execute(
                    "INSERT INTO research_jobs (job_id, campaign_id, job_type, status, "
                    "inputs_hash, inputs, total, created_at) "
                    "VALUES (?, ?, ?, 'queued', ?, ?, ?, ?)",
                    (job_id, campaign_id, job_type, digest, payload, total, created),
                )
            except sqlite3.IntegrityError as exc:
                raise ValidationError(f"job '{job_id}' already exists") from exc
        return self.get(job_id)

    def get(self, job_id: str) -> Job:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            row = conn.execute("SELECT * FROM research_jobs WHERE job_id = ?", (job_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"job not found: {job_id}")
        return _job(row)

    def list_all(self, *, campaign_id: str | None = None, status: str | None = None) -> list[Job]:
        sql = "SELECT * FROM research_jobs"
        clauses: list[str] = []
        params: list[Any] = []
        if campaign_id is not None:
            clauses.append("campaign_id = ?")
            params.append(campaign_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, job_id DESC"
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [_job(row) for row in rows]

    def claim(self, job_id: str) -> Job:
        """Move ``queued`` -> ``running``. Fails if another worker got there first."""
        with managed_connection(self.db_path) as conn:
            cursor = conn.execute(
                "UPDATE research_jobs SET status = 'running', started_at = ? "
                "WHERE job_id = ? AND status = 'queued'",
                (datetime.now(UTC).isoformat(), job_id),
            )
            if cursor.rowcount == 0:
                row = conn.execute(
                    "SELECT status FROM research_jobs WHERE job_id = ?", (job_id,)
                ).fetchone()
                if row is None:
                    raise NotFoundError(f"job not found: {job_id}")
                raise ValidationError(f"job '{job_id}' is already {row[0]}")
            # The claim and seal commit together. A failed validation rolls back both.
            campaign = conn.execute(
                "SELECT c.hypothesis_id, j.inputs, j.job_type FROM research_jobs j "
                "JOIN research_campaigns c USING(campaign_id) "
                "WHERE j.job_id=? AND c.phase='confirm'",
                (job_id,),
            ).fetchone()
            if campaign:
                hypothesis, raw, kind = campaign
                if kind == "optimise":
                    raise ValidationError("optimisation cannot consume a confirmation window")
                inputs = json.loads(raw)
                spec = conn.execute(
                    "SELECT spec FROM dataset_specs WHERE dataset_id=?", (inputs.get("dataset_id"),)
                ).fetchone()
                if not spec or not (revision := json.loads(spec[0]).get("source_checksum")):
                    raise ValidationError("confirmation requires an imported dataset_id")
                try:
                    start, end = (datetime.fromisoformat(inputs[k]) for k in ("start", "end"))
                    if start.utcoffset() is None or end.utcoffset() is None or start >= end:
                        raise ValueError
                except (ValueError, KeyError, TypeError) as exc:
                    raise ValidationError("confirmation requires aware start and end") from exc
                family = hypothesis.split("-v")[0]
                lo, hi = (t.astimezone(UTC).isoformat() for t in (start, end))
                if conn.execute(
                    "SELECT 1 FROM research_seals WHERE family=? AND revision=? "
                    "AND start_at < ? AND end_at > ?",
                    (family, revision, hi, lo),
                ).fetchone():
                    raise ValidationError("confirmation window already consumed")
                conn.execute(
                    "INSERT INTO research_seals(family,revision,start_at,end_at,job_id) "
                    "VALUES (?,?,?,?,?)",
                    (family, revision, lo, hi, job_id),
                )
        return self.get(job_id)

    def request_cancel(self, job_id: str) -> Job:
        """Set the cooperative cancel flag. Never touches a finished job."""
        with managed_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT status FROM research_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError(f"job not found: {job_id}")
            if row[0] in ("completed", "failed", "cancelled", "budget_exhausted"):
                raise ValidationError(f"job '{job_id}' is already {row[0]}")
            conn.execute(
                "UPDATE research_jobs SET cancel_requested = 1 WHERE job_id = ?", (job_id,)
            )
        return self.get(job_id)

    def cancel_wanted(self, job_id: str) -> bool:
        with managed_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT cancel_requested FROM research_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError(f"job not found: {job_id}")
        return bool(row[0])

    def progress(
        self,
        job_id: str,
        *,
        processed: int,
        total: int | None = None,
        checkpoint: dict[str, Any] | None = None,
    ) -> Job:
        """Record progress and an optional checkpoint, in one statement."""
        parts = ["processed = ?"]
        params: list[Any] = [processed]
        if total is not None:
            parts.append("total = ?")
            params.append(total)
        if checkpoint is not None:
            parts.append("checkpoint = ?")
            params.append(json.dumps(checkpoint, sort_keys=True))
        # Progress is computed in SQL so it can never disagree with processed.
        parts.append("progress = CASE WHEN total > 0 THEN CAST(? AS REAL) / total ELSE 0 END")
        params.append(processed)
        params.append(job_id)
        with managed_connection(self.db_path) as conn:
            conn.execute(
                f"UPDATE research_jobs SET {', '.join(parts)} WHERE job_id = ?",  # noqa: S608
                tuple(params),
            )
        return self.get(job_id)

    def finish(
        self,
        job_id: str,
        *,
        status: str,
        result: dict[str, Any] | None = None,
        error: str | None = None,
        trials_used: int | None = None,
    ) -> Job:
        if status not in TERMINAL_STATUSES:
            raise ValidationError(f"'{status}' is not a terminal job status")
        assignments = ["status = ?", "finished_at = ?"]
        params: list[Any] = [status, datetime.now(UTC).isoformat()]
        if result is not None:
            assignments.append("result = ?")
            params.append(json.dumps(result, sort_keys=True))
        if error is not None:
            assignments.append("error = ?")
            params.append(error)
        if trials_used is not None:
            assignments.append("trials_used = ?")
            params.append(trials_used)
        if status == "completed":
            assignments.append("progress = 1.0")
        params.append(job_id)
        with managed_connection(self.db_path) as conn:
            cursor = conn.execute(
                f"UPDATE research_jobs SET {', '.join(assignments)} "  # noqa: S608
                "WHERE job_id = ? AND status = 'running'",
                tuple(params),
            )
            if cursor.rowcount == 0:
                row = conn.execute(
                    "SELECT status FROM research_jobs WHERE job_id = ?", (job_id,)
                ).fetchone()
                if row is None:
                    raise NotFoundError(f"job not found: {job_id}")
                raise ValidationError(
                    f"job '{job_id}' cannot finish from status '{row[0]}'; claim it first"
                )
        return self.get(job_id)

    def add_trial(
        self,
        *,
        campaign_id: str,
        job_id: str,
        trial_index: int,
        parameters: dict[str, float],
        score: float | None,
        metric: str,
        trades: int = 0,
        discarded: int = 0,
        note: str = "",
    ) -> None:
        with managed_connection(self.db_path) as conn:
            try:
                conn.execute(
                    "INSERT INTO research_trials (campaign_id, job_id, trial_index, "
                    "parameters, score, metric, trades, discarded, note, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        campaign_id,
                        job_id,
                        trial_index,
                        json.dumps(parameters, sort_keys=True),
                        score,
                        metric,
                        trades,
                        discarded,
                        note,
                        datetime.now(UTC).isoformat(),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValidationError(
                    f"trial {trial_index} already recorded for campaign '{campaign_id}'"
                ) from exc

    def resumable(self) -> list[Job]:
        """Jobs that were running when the process stopped.

        ADR-007 is local-first: a crash is a normal event, not an exception. The
        checkpoint is what makes resumption from "the last completed unit"
        possible rather than starting the whole job over.
        """
        return self.list_all(status="running")


class DownloadRepository:
    """Resumable provider downloads and their immutable revisions."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def start(
        self,
        *,
        download_id: str,
        provider_name: str,
        instrument_id: str,
        timeframe: str,
        requested_start: datetime,
        requested_end: datetime,
        cursor: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        with managed_connection(self.db_path) as conn:
            conn.execute(
                "INSERT INTO data_downloads (download_id, provider_name, instrument_id, "
                "timeframe, status, cursor, revision, requested_start, requested_end, "
                "created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'running', ?, 1, ?, ?, ?, ?)",
                (
                    download_id,
                    provider_name,
                    instrument_id,
                    timeframe,
                    json.dumps(cursor or {}, sort_keys=True),
                    requested_start.isoformat(),
                    requested_end.isoformat(),
                    now,
                    now,
                ),
            )
        return self.get(download_id)

    def get(self, download_id: str) -> dict[str, Any]:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            row = conn.execute(
                "SELECT * FROM data_downloads WHERE download_id = ?", (download_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError(f"download not found: {download_id}")
        return _download(row)

    def list(self, *, instrument_id: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM data_downloads"
        params: tuple[Any, ...] = ()
        if instrument_id is not None:
            sql += " WHERE instrument_id = ?"
            params = (instrument_id,)
        sql += " ORDER BY created_at DESC"
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_download(row) for row in rows]

    def update(
        self,
        download_id: str,
        *,
        status: str | None = None,
        cursor: dict[str, Any] | None = None,
        bars: int | None = None,
        dataset_id: str | None = None,
        content_hash: str | None = None,
        error: str | None = None,
        bump_revision: bool = False,
    ) -> dict[str, Any]:
        assignments = ["updated_at = ?"]
        params: list[Any] = [datetime.now(UTC).isoformat()]
        for column, value in (
            ("status", status),
            ("bars", bars),
            ("dataset_id", dataset_id),
            ("content_hash", content_hash),
            ("error", error),
        ):
            if value is not None:
                assignments.append(f"{column} = ?")
                params.append(value)
        if cursor is not None:
            assignments.append("cursor = ?")
            params.append(json.dumps(cursor, sort_keys=True))
        if bump_revision:
            # A re-download that disagrees creates a NEW row rather than editing
            # the old one, so this only ever increments for a fresh attempt.
            assignments.append("revision = revision + 1")
        params.append(download_id)
        with managed_connection(self.db_path) as conn:
            cursor_obj = conn.execute(
                f"UPDATE data_downloads SET {', '.join(assignments)} "  # noqa: S608
                "WHERE download_id = ?",
                tuple(params),
            )
            if cursor_obj.rowcount == 0:
                raise NotFoundError(f"download not found: {download_id}")
        return self.get(download_id)

    def latest_for(
        self, provider_name: str, instrument_id: str, timeframe: str
    ) -> dict[str, Any] | None:
        with managed_connection(self.db_path, row_factory=sqlite3.Row) as conn:
            row = conn.execute(
                "SELECT * FROM data_downloads WHERE provider_name = ? AND instrument_id = ? "
                "AND timeframe = ? ORDER BY revision DESC, created_at DESC LIMIT 1",
                (provider_name, instrument_id, timeframe),
            ).fetchone()
        return None if row is None else _download(row)


def _campaign(row: sqlite3.Row) -> Campaign:
    return Campaign(
        campaign_id=row["campaign_id"],
        name=row["name"],
        hypothesis_id=row["hypothesis_id"],
        phase=row["phase"],
        status=row["status"],
        max_trials=row["max_trials"],
        max_wall_seconds=row["max_wall_seconds"],
        max_bars=row["max_bars"],
        parent_campaign_id=row["parent_campaign_id"],
        parent_run_id=row["parent_run_id"],
        config=json.loads(row["config"]),
        created_at=row["created_at"],
        closed_at=row["closed_at"],
    )


def _job(row: sqlite3.Row) -> Job:
    return Job(
        job_id=row["job_id"],
        campaign_id=row["campaign_id"],
        job_type=row["job_type"],
        status=row["status"],
        inputs_hash=row["inputs_hash"],
        inputs=json.loads(row["inputs"]),
        progress=row["progress"],
        processed=row["processed"],
        total=row["total"],
        trials_used=row["trials_used"],
        cancel_requested=bool(row["cancel_requested"]),
        checkpoint=None if row["checkpoint"] is None else json.loads(row["checkpoint"]),
        result=None if row["result"] is None else json.loads(row["result"]),
        error=row["error"],
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


def _download(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "download_id": row["download_id"],
        "provider_name": row["provider_name"],
        "instrument_id": row["instrument_id"],
        "timeframe": row["timeframe"],
        "status": row["status"],
        "cursor": json.loads(row["cursor"]),
        "revision": row["revision"],
        "dataset_id": row["dataset_id"],
        "content_hash": row["content_hash"],
        "requested_start": row["requested_start"],
        "requested_end": row["requested_end"],
        "bars": row["bars"],
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _hash(payload: str) -> str:
    import hashlib

    return hashlib.sha256(payload.encode()).hexdigest()[:16]
