"""ATOS core API routes."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from atos import __version__
from atos.api.deps import (
    DbPathDep,
    SettingsDep,
    get_backtest_service,
    get_dataset_repository,
    get_run_repository,
)
from atos.api.schemas import (
    BacktestRequest,
    BacktestResponse,
    DatasetRegisterRequest,
    DatasetResponse,
    HealthChecks,
    HealthResponse,
    RunDetail,
    RunListItem,
    RunType,
    StrategyInfo,
)
from atos.db.event_store import EventStore
from atos.db.migrate import migrate
from atos.db.repository import DatasetRepository, RunRepository
from atos.services.backtest import BacktestService
from atos.services.health import check_health
from atos.strat.statarb.pairs import PairsConfig

router = APIRouter(prefix="/api/v1", tags=["atos"])

BacktestServiceDep = Annotated[BacktestService, Depends(get_backtest_service)]
DatasetRepoDep = Annotated[DatasetRepository, Depends(get_dataset_repository)]
RunRepoDep = Annotated[RunRepository, Depends(get_run_repository)]


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["system"],
    responses={503: {"model": HealthResponse, "description": "Core database is not ready"}},
)
def health(response: Response, settings: SettingsDep) -> HealthResponse:
    """Report core database and migration readiness without mutating the database."""
    report = check_health(settings)
    response.headers["Cache-Control"] = "no-store"
    if not report.core_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if report.core_ready else "unavailable",
        service="atos",
        version=__version__,
        database=str(settings.db_path),
        checks=HealthChecks.model_validate(asdict(report)),
    )


@router.get("/strategies", response_model=list[StrategyInfo], tags=["strategies"])
def list_strategies() -> list[StrategyInfo]:
    defaults = PairsConfig()
    return [
        StrategyInfo(
            name="strat.statarb.pairs",
            description="Cointegration-based statistical arbitrage pairs trading",
            version="1.0.0",
            parameters={
                "pairs": defaults.pairs,
                "beta_mode": defaults.beta_mode,
                "lookback": defaults.lookback,
                "z_entry": defaults.z_entry,
                "z_exit": defaults.z_exit,
                "z_kill": defaults.z_kill,
                "qty_rule": defaults.qty_rule,
                "notional_usd": defaults.notional_usd,
                "hypothesis_id": defaults.hypothesis_id,
            },
        ),
        StrategyInfo(
            name="research.data_validation",
            description="Replay imported bars with no trading decisions or fills",
            version="1.0.0",
            parameters={"emits_orders": False, "requires_imported_dataset": True},
        ),
    ]


@router.post(
    "/backtest",
    response_model=BacktestResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["backtests"],
)
def run_backtest_endpoint(
    request: BacktestRequest,
    service: BacktestServiceDep,
) -> BacktestResponse:
    """Run a deterministic backtest and persist it as a first-class run.

    Declared ``def`` (not ``async def``) on purpose: the kernel is CPU-bound, so
    FastAPI must run it in the threadpool rather than blocking the event loop.
    """
    config = PairsConfig(**request.config.model_dump(exclude_none=True)) if request.config else None
    result = service.run(
        strategy=request.strategy,
        config=config,
        seed=request.seed,
        n_flat=request.n_flat,
        dataset_ids=request.dataset_ids,
    )
    return BacktestResponse(
        run_id=result.run_id,
        strategy=result.strategy,
        bars=result.bars,
        fills=result.fills,
        metrics=result.metrics,
    )


@router.get("/datasets", response_model=list[DatasetResponse], tags=["datasets"])
def list_datasets(db_path: DbPathDep, repo: DatasetRepoDep) -> list[DatasetResponse]:
    migrate(db_path)
    return [DatasetResponse(**row) for row in repo.list()]


@router.post(
    "/datasets",
    response_model=DatasetResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["datasets"],
)
def register_dataset(
    request: DatasetRegisterRequest,
    db_path: DbPathDep,
    repo: DatasetRepoDep,
) -> DatasetResponse:
    """Register a dataset. A duplicate id is a 409, not a 500."""
    migrate(db_path)
    row = repo.register(
        request.dataset_id,
        request.symbol,
        request.timeframe,
        request.source,
        rows=request.rows,
        checksum=request.checksum,
    )
    return DatasetResponse(**row)


@router.get("/runs", response_model=list[RunListItem], tags=["runs"])
def list_runs(
    db_path: DbPathDep,
    repo: RunRepoDep,
    run_type: RunType | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> list[RunListItem]:
    migrate(db_path)
    rows = repo.list(run_type=run_type.value if run_type else None)
    return [RunListItem(**row) for row in rows[:limit]]


@router.get("/runs/{run_id}", response_model=RunDetail, tags=["runs"])
def get_run(run_id: str, db_path: DbPathDep, repo: RunRepoDep) -> RunDetail:
    """Run detail including the recorded event stream for that run."""
    migrate(db_path)
    row = repo.get(run_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")

    with EventStore(db_path) as store:
        events = [event.model_dump(mode="json") for event in store.events_by_run(run_id)]

    return RunDetail(**row, events=events)
