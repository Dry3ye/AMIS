"""Session-research API: datasets, runs and exports.

Loopback-only by deployment (``make dev-api`` binds 127.0.0.1); there is no
authentication layer because there is no remote surface. Every write path goes
through the same services the CLI uses, so an HTTP run and a CLI run are the same
object with the same deterministic ``run_id``.

Route map
---------
``POST /research/datasets``            import a CSV as a dataset (validate first)
``POST /research/datasets/preview``    validate without writing anything
``GET  /research/datasets``            list imported datasets with their specs
``GET  /research/datasets/{id}``       one dataset spec + validation summary
``DELETE /research/datasets/{id}``     remove a dataset and its bars
``POST /research/runs``                run the session experiment, persist it
``GET  /research/runs``                list runs
``GET  /research/runs/{id}``           manifest + report + ledgers
``GET  /research/runs/{id}/trades``    trade ledger (JSON or CSV)
``GET  /research/runs/{id}/report``    report only
``GET  /research/runs/{id}/manifest``  provenance only
``GET  /research/runs/{id}/export``    zip of trades.csv + report.json + manifest.json
"""

from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from atos.api.deps import DbPathDep
from atos.db.connection import managed_connection
from atos.db.migrate import migrate
from atos.db.spec_repository import ResearchRunRepository
from atos.domain.sessions import display_timezone
from atos.errors import NotFoundError, ValidationError
from atos.research.execution_costs import ResearchCosts
from atos.research.export import export_run
from atos.research.session_sim import ExecutionPolicy, SizingPolicy
from atos.services.imports import ImportService
from atos.services.session_backtest import SessionRunRequest, SessionRunService
from atos.strat.session import SessionConfig

router = APIRouter(prefix="/api/v1/research", tags=["research"])

CSV_MEDIA_TYPE = "text/csv"
ZIP_MEDIA_TYPE = "application/zip"
MODELS = ("opening_break", "trend_pullback", "sweep_reclaim")


# --------------------------------------------------------------------------- #
# Request/response models
# --------------------------------------------------------------------------- #


class ImportRequest(BaseModel):
    """A CSV body plus the metadata needed to make it a trusted dataset."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str = Field(..., min_length=1, max_length=128)
    filename: str = Field(..., min_length=1, max_length=255)
    instrument_id: str = Field("XAUUSD", pattern="^(XAUUSD|US30|US100|GBPUSD|EURUSD)$")
    timeframe: str = Field("5m", min_length=1, max_length=16)
    acknowledge_naive_utc: bool = Field(
        False,
        description="Set true to accept timestamps without an offset, read as UTC",
    )
    content: str = Field(..., description="Raw CSV text (timestamp,open,high,low,close)")


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(..., min_length=1, max_length=255)
    instrument_id: str = Field("XAUUSD", pattern="^(XAUUSD|US30|US100|GBPUSD|EURUSD)$")
    timeframe: str = Field("5m", min_length=1, max_length=16)
    acknowledge_naive_utc: bool = False
    content: str


class CostInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spread_price: float = Field(0.0, ge=0.0)
    slippage_price: float = Field(0.0, ge=0.0)
    fee_per_fill_usd: float = Field(0.0, ge=0.0)


class SizingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str = Field("fixed_units", pattern="^(fixed_units|fixed_risk)$")
    units: float = Field(1.0, gt=0.0)
    risk_usd: float = Field(100.0, gt=0.0)


class ExecutionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str = Field("next_open", pattern="^(next_open|signal_close)$")
    target_anchor: str = Field("entry", pattern="^(entry|signal_close)$")


class SessionRunInput(BaseModel):
    """Everything that defines a run. Defaults match the CLI so a run is comparable."""

    model_config = ConfigDict(extra="forbid")

    instrument_id: str = Field("XAUUSD", pattern="^(XAUUSD|US30|US100|GBPUSD|EURUSD)$")
    dataset_id: str | None = None
    use_fixture: bool = False
    model: str = Field("auto")
    models: list[str] = Field(default_factory=lambda: list(MODELS))
    auto: bool = True
    target_r: float = Field(1.5, gt=0.0, le=10.0)
    costs: CostInput = Field(default_factory=CostInput)
    sizing: SizingInput = Field(default_factory=SizingInput)
    execution: ExecutionInput = Field(default_factory=ExecutionInput)
    start: datetime | None = None
    end: datetime | None = None


class ReportBody(BaseModel):
    model_config = ConfigDict(extra="allow")
    run_id: str
    model: str
    is_fixture: bool
    trade_count: int
    max_closed_drawdown: float | None
    max_intrabar_drawdown: float | None
    profit_factor: float | None
    expectancy_r: float | None
    expectancy_usd: float | None
    coverage: float | None
    gross_pnl: float
    net_pnl: float
    win_rate: float | None


class DatasetIdentity(BaseModel):
    model_config = ConfigDict(extra="allow")
    is_fixture: bool
    source: str
    source_checksum: str


class ManifestBody(BaseModel):
    model_config = ConfigDict(extra="allow")
    strategy: str
    strategy_version: str
    dataset: DatasetIdentity
    instrument_id: str
    model: str


class SessionRunResponse(BaseModel):
    run_id: str
    status: str
    bars: int
    trades: int
    report: ReportBody
    manifest: ManifestBody


class RunSummary(BaseModel):
    run_id: str
    run_type: str | None = None
    strategy: str | None = None
    status: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class DatasetSummary(BaseModel):
    """Mirrors ``ImportService.datasets()``, which reads the legacy datasets table."""

    dataset_id: str
    symbol: str
    timeframe: str
    source: str
    rows: int
    first_ts: str | None = None
    last_ts: str | None = None
    checksum: str | None = None


class TradeRow(BaseModel):
    """One closed trade as stored, with every cost component separate.

    Typed on purpose: the UI reads these names, and the generated frontend
    contract (scripts/gen_api_contracts.py) can only pin what OpenAPI declares.
    An untyped dict here silently removed the whole ledger from the contract.
    """

    trade_index: int
    instrument_id: str
    model: str
    side: str
    session_name: str
    session_date: str
    signal_time: str
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    stop_price: float
    target_price: float | None = None
    quantity: float
    multiplier: float
    gross_pnl: float
    spread_cost: float
    slippage_cost: float
    fees: float
    net_pnl: float
    planned_risk: float
    realised_risk: float
    net_r: float | None = None
    exit_reason: str
    flags: list[str] = Field(default_factory=list)
    holding_bars: int


class SessionRow(BaseModel):
    """One session-day outcome in the ledger."""

    session_name: str
    session_date: str
    status: str
    reason: str | None = None
    trade_index: int | None = None


class RunManifest(BaseModel):
    """Stable manifest fields with forward-compatible extensions."""

    run_id: str
    config_hash: str | None = None
    manifest: ManifestBody | None = None
    created_at: str | None = None


class RunReport(BaseModel):
    """The persisted report wrapper. ``report`` is a versioned document."""

    run_id: str
    status: str | None = None
    report: ReportBody
    created_at: str | None = None


class RunDetail(BaseModel):
    """Everything one run produced, in the order the UI renders it."""

    run_id: str
    manifest: RunManifest | None = None
    report: RunReport | None = None
    trades: list[TradeRow] = Field(default_factory=list)
    sessions: list[SessionRow] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Datasets
# --------------------------------------------------------------------------- #


@router.post("/datasets/preview", tags=["research"], status_code=status.HTTP_200_OK)
def preview_dataset(request: PreviewRequest, db_path: DbPathDep) -> dict[str, Any]:
    """Validate a CSV without writing. Returns the spec and the validation report."""
    migrate(db_path)
    preview = ImportService(db_path).preview(
        request.content.encode(),
        filename=request.filename,
        instrument_id=request.instrument_id,
        timeframe=request.timeframe,
        acknowledge_naive_utc=request.acknowledge_naive_utc,
    )
    return preview.to_dict()


@router.post(
    "/datasets",
    tags=["research"],
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Dataset id already exists"}},
)
def import_dataset(request: ImportRequest, db_path: DbPathDep) -> dict[str, Any]:
    """Import and validate a CSV. Nothing is written unless validation passes."""
    migrate(db_path)
    result = ImportService(db_path).import_csv(
        request.content.encode(),
        dataset_id=request.dataset_id,
        filename=request.filename,
        instrument_id=request.instrument_id,
        timeframe=request.timeframe,
        acknowledge_naive_utc=request.acknowledge_naive_utc,
    )
    return result.to_dict()


@router.get("/datasets", response_model=list[DatasetSummary], tags=["research"])
def list_datasets(db_path: DbPathDep) -> list[DatasetSummary]:
    migrate(db_path)
    rows = ImportService(db_path).datasets()
    return [DatasetSummary(**row) for row in rows]


@router.get("/datasets/{dataset_id}", tags=["research"])
def get_dataset(dataset_id: str, db_path: DbPathDep) -> dict[str, Any]:
    migrate(db_path)
    try:
        spec = ImportService(db_path).get_spec(dataset_id)
    except NotFoundError as exc:  # pragma: no cover - repository contract
        raise HTTPException(status_code=404, detail=exc.message) from exc
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Dataset not found: {dataset_id}")
    return {"dataset_id": dataset_id, **spec}


@router.delete("/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["research"])
def delete_dataset(dataset_id: str, db_path: DbPathDep) -> Response:
    """Remove a dataset and its bars. Persisted runs keep their own manifest."""
    migrate(db_path)
    ImportService(db_path).delete_dataset(dataset_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #


@router.post(
    "/runs",
    response_model=SessionRunResponse,
    tags=["research"],
    status_code=status.HTTP_201_CREATED,
)
def create_run(request: SessionRunInput, db_path: DbPathDep) -> SessionRunResponse:
    """Run the session experiment deterministically and persist every artefact."""
    migrate(db_path)
    if not request.use_fixture and not request.dataset_id:
        raise ValidationError("dataset_id is required unless use_fixture is true")
    if request.model != "auto" and request.model not in MODELS:
        raise ValidationError(f"model must be 'auto' or one of {MODELS}")
    unknown = [name for name in request.models if name not in MODELS]
    if unknown:
        raise ValidationError(f"unknown model(s): {unknown}")

    config = SessionConfig(
        instrument_id=request.instrument_id,
        models=tuple(request.models),
        auto=request.auto,
        target_r=request.target_r,
    )
    run_request = SessionRunRequest(
        instrument_id=request.instrument_id,
        dataset_id=None if request.use_fixture else request.dataset_id,
        config=config,
        costs=ResearchCosts(
            spread_price=request.costs.spread_price,
            slippage_price=request.costs.slippage_price,
            fee_per_fill_usd=request.costs.fee_per_fill_usd,
        ),
        sizing=SizingPolicy(
            mode=request.sizing.mode,
            units=request.sizing.units,
            risk_usd=request.sizing.risk_usd,
        ),
        execution=ExecutionPolicy(
            mode=request.execution.mode, target_anchor=request.execution.target_anchor
        ),
        model=request.model,
        start=request.start,
        end=request.end,
        use_fixture=request.use_fixture,
    )
    result = SessionRunService(db_path).run(run_request)
    return SessionRunResponse(
        run_id=result.run_id,
        status=result.status,
        bars=result.bars,
        trades=result.trades,
        report=ReportBody.model_validate(result.report),
        manifest=ManifestBody.model_validate(result.manifest),
    )


class SessionWindowInfo(BaseModel):
    """A trading session in exchange-local time and in the operator's display zone."""

    name: str
    timezone: str
    start_local: str
    end_local: str
    duration_minutes: int
    display_timezone: str
    display_example: str
    note: str


@router.get("/sessions", response_model=list[SessionWindowInfo], tags=["research"])
def list_sessions(
    reference: str | None = Query(None, description="UTC date, e.g. 2026-01-05"),
) -> list[SessionWindowInfo]:
    """Session windows for one reference day, in exchange-local and display time.

    The brief asks for 08:00–16:30 London and 09:30–16:00 New York weekdays with
    Africa/Johannesburg shown in the UI. Offsets move with DST, so the answer is
    computed for a specific date rather than hardcoded.
    """
    from datetime import date as date_type

    from atos.domain.sessions import DEFAULT_SESSIONS, display_timezone

    try:
        day = date_type.fromisoformat(reference) if reference else date_type(2026, 1, 5)
    except ValueError as exc:
        raise ValidationError(f"reference must be an ISO date, got '{reference}'") from exc
    if day.weekday() > 4:
        raise ValidationError("sessions run on weekdays; pick a Monday–Friday date")

    display = display_timezone()
    rows: list[SessionWindowInfo] = []
    for window in DEFAULT_SESSIONS:
        open_utc, close_utc = window.bounds(day)
        rows.append(
            SessionWindowInfo(
                name=window.name,
                timezone=window.timezone,
                start_local=window.start.strftime("%H:%M"),
                end_local=window.end.strftime("%H:%M"),
                duration_minutes=int((close_utc - open_utc).total_seconds() // 60),
                display_timezone=display,
                display_example=(
                    f"{open_utc.astimezone(_display_zone()).strftime('%H:%M')}–"
                    f"{close_utc.astimezone(_display_zone()).strftime('%H:%M')}"
                ),
                note="Exchange-local wall clock; UTC bounds follow DST.",
            )
        )
    return rows


def _display_zone() -> ZoneInfo:
    return ZoneInfo(display_timezone())


class TargetSelectionInput(BaseModel):
    """Everything needed to compare target multiples on a training window."""

    model_config = ConfigDict(extra="forbid")

    instrument_id: str = Field("XAUUSD", pattern="^(XAUUSD|US30|US100|GBPUSD|EURUSD)$")
    dataset_id: str | None = None
    use_fixture: bool = False
    model: str = "auto"
    costs: CostInput = Field(default_factory=CostInput)
    training_end: datetime | None = None


@router.post("/target-selection", tags=["research"])
def select_targets_endpoint(request: TargetSelectionInput, db_path: DbPathDep) -> dict[str, Any]:
    """Compare 1R/1.5R/2R/2.5R per model on training bars only.

    Re-simulates each candidate rather than re-pricing stored trades, because a
    wider target changes which exit happens. Nothing is persisted.
    """
    migrate(db_path)
    if not request.use_fixture and not request.dataset_id:
        raise ValidationError("dataset_id is required unless use_fixture is true")
    run_request = SessionRunRequest(
        instrument_id=request.instrument_id,
        dataset_id=None if request.use_fixture else request.dataset_id,
        config=SessionConfig(instrument_id=request.instrument_id),
        costs=ResearchCosts(
            spread_price=request.costs.spread_price,
            slippage_price=request.costs.slippage_price,
            fee_per_fill_usd=request.costs.fee_per_fill_usd,
        ),
        model=request.model,
        use_fixture=request.use_fixture,
        training_end=request.training_end,
    )
    rows = SessionRunService(db_path).select_targets(run_request)
    return {"training_end": request.training_end, "models": rows}


@router.get("/runs", response_model=list[RunSummary], tags=["research"])
def list_runs(
    db_path: DbPathDep,
    limit: int = Query(100, ge=1, le=500),
) -> list[RunSummary]:
    migrate(db_path)
    with managed_connection(db_path, row_factory=sqlite3.Row) as conn:
        rows = conn.execute(
            "SELECT run_id, run_type, strategy, status, started_at, finished_at "
            "FROM runs ORDER BY started_at DESC, run_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [RunSummary(**dict(row)) for row in rows]


@router.get("/runs/{run_id}", response_model=RunDetail, tags=["research"])
def get_run(run_id: str, db_path: DbPathDep) -> dict[str, Any]:
    """Manifest, report and both ledgers for one run."""
    migrate(db_path)
    repository = ResearchRunRepository(db_path)
    try:
        repository.require_run(run_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc
    return {
        "run_id": run_id,
        "manifest": repository.get_manifest(run_id),
        "report": repository.get_report(run_id),
        "trades": repository.list_trades(run_id),
        "sessions": repository.list_sessions(run_id),
    }


@router.get("/runs/{run_id}/report", response_model=RunReport, tags=["research"])
def get_report(run_id: str, db_path: DbPathDep) -> RunReport:
    migrate(db_path)
    return RunReport(**_require(repository(db_path), run_id, "report"))


@router.get("/runs/{run_id}/manifest", response_model=RunManifest, tags=["research"])
def get_manifest(run_id: str, db_path: DbPathDep) -> RunManifest:
    migrate(db_path)
    return RunManifest(**_require(repository(db_path), run_id, "manifest"))


@router.get(
    "/runs/{run_id}/trades",
    tags=["research"],
    responses={
        200: {"content": {CSV_MEDIA_TYPE: {}, "application/json": {}}},
        404: {"description": "Run not found"},
    },
)
def get_trades(
    run_id: str,
    db_path: DbPathDep,
    format: Annotated[str, Query(pattern="^(json|csv)$")] = "json",
) -> Response:
    """Trade ledger. ``format=csv`` streams the same bytes the CLI export writes."""
    migrate(db_path)
    repo = repository(db_path)
    _require(repo, run_id, "trades")
    trades = repo.list_trades(run_id)
    if format == "json":
        return Response(
            content=json.dumps(trades, indent=2, sort_keys=True),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{run_id}-trades.json"'},
        )
    with tempfile.TemporaryDirectory() as directory:
        summary = export_run(db_path, run_id, Path(directory))
        payload = Path(summary["trades_path"]).read_bytes()
    return Response(
        content=payload,
        media_type=CSV_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{run_id}-trades.csv"'},
    )


@router.get(
    "/runs/{run_id}/export",
    tags=["research"],
    responses={200: {"content": {ZIP_MEDIA_TYPE: {}}}},
)
def export_run_endpoint(run_id: str, db_path: DbPathDep) -> Response:
    """Zip of trades.csv, report.json and manifest.json for one run."""
    migrate(db_path)
    repository(db_path).require_run(run_id)
    with tempfile.TemporaryDirectory() as directory:
        summary = export_run(db_path, run_id, Path(directory))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for key, name in (
                ("trades_path", "trades.csv"),
                ("report_path", "report.json"),
                ("manifest_path", "manifest.json"),
            ):
                archive.write(summary[key], arcname=name)
        payload = buffer.getvalue()
    return Response(
        content=payload,
        media_type=ZIP_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{run_id}.zip"'},
    )


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def repository(db_path: Path) -> ResearchRunRepository:
    return ResearchRunRepository(db_path)


def _require(repo: ResearchRunRepository, run_id: str, what: str) -> Any:
    repo.require_run(run_id)
    payload = (
        repo.get_report(run_id)
        if what == "report"
        else repo.get_manifest(run_id)
        if what == "manifest"
        else repo.list_trades(run_id)
    )
    if payload is None:
        raise HTTPException(status_code=404, detail=f"run '{run_id}' has no {what}")
    return payload


__all__ = ["router"]
