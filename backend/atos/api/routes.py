"""ATOS FastAPI routes (Phase 7)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from atos.api.schemas import (
    BacktestRequest,
    BacktestResponse,
    DatasetRegisterRequest,
    DatasetResponse,
    HealthResponse,
    RunDetail,
    RunListItem,
    RunStatus,
    RunType,
    StrategyInfo,
    WSMessage,
    WSMessageType,
)
from atos.cli import DEFAULT_SETTINGS, run_backtest, run_dataset_list, run_dataset_register, run_run_list, run_run_show
from atos.config import Settings
from atos.db.migrate import migrate
from atos.db.repository import DatasetRepository, RunRepository
from atos.research.metrics import compute_metrics
from atos.research.synthetic import synthetic_bars
from atos.runtime.backtest import BacktestRuntime
from atos.strat.statarb.pairs import PairsConfig, StatArbPairs

router = APIRouter(prefix="/api/v1", tags=["atos"])


# Dependency to get settings
def get_settings() -> Settings:
    return DEFAULT_SETTINGS


def get_db_path(settings: Settings = Depends(get_settings)) -> Path:
    return settings.db_path


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="atos", version="0.1.0")


@router.get("/strategies", response_model=list[StrategyInfo])
async def list_strategies() -> list[StrategyInfo]:
    return [
        StrategyInfo(
            name="strat.statarb.pairs",
            description="Cointegration-based statistical arbitrage pairs trading",
            version="1.0.0",
            parameters={
                "pairs": "list[tuple[str, str]]",
                "beta_mode": '"fixed" | "ols"',
                "lookback": "int",
                "z_entry": "float",
                "z_exit": "float",
                "z_kill": "float",
                "qty_rule": "str",
                "notional_usd": "float",
                "hypothesis_id": "str",
            },
        )
    ]


@router.post("/backtest", response_model=BacktestResponse)
async def run_backtest_endpoint(request: BacktestRequest) -> BacktestResponse:
    bars = synthetic_bars(seed=request.seed, n_flat=request.n_flat)
    config = PairsConfig(**(request.config or {}))
    rt = BacktestRuntime(
        bars=bars,
        strategy=StatArbPairs(config),
        strategy_name=request.strategy,
    )
    rt.run()
    metrics = compute_metrics(rt.fills)
    return BacktestResponse(
        run_id=rt.run_id or "ad-hoc",
        strategy=request.strategy,
        bars=len(bars),
        fills=len(rt.fills),
        metrics=metrics.as_dict(),
    )


@router.get("/datasets", response_model=list[DatasetResponse])
async def list_datasets(db_path: str = Depends(get_db_path)) -> list[DatasetResponse]:
    migrate(db_path)
    rows = DatasetRepository(db_path).list()
    return [DatasetResponse(**row) for row in rows]


@router.post("/datasets", response_model=DatasetResponse)
async def register_dataset(request: DatasetRegisterRequest, db_path: str = Depends(get_db_path)) -> DatasetResponse:
    migrate(db_path)
    repo = DatasetRepository(db_path)
    row = repo.register(
        request.dataset_id,
        request.symbol,
        request.timeframe,
        request.source,
        rows=request.rows,
    )
    return DatasetResponse(**row)


@router.get("/runs", response_model=list[RunListItem])
async def list_runs(
    run_type: Optional[RunType] = None,
    db_path: str = Depends(get_db_path),
) -> list[RunListItem]:
    migrate(db_path)
    rows = RunRepository(db_path).list(run_type=run_type.value if run_type else None)
    return [RunListItem(**row) for row in rows]


@router.get("/runs/{run_id}", response_model=RunDetail)
async def get_run(run_id: str, db_path: str = Depends(get_db_path)) -> RunDetail:
    migrate(db_path)
    row = RunRepository(db_path).get(run_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    return RunDetail(**row)


# WebSocket connection manager
class ConnectionManager:
    def __init__(self) -> None:
        self.active: dict[str, list[WebSocket]] = {}

    async def connect(self, run_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active.setdefault(run_id, []).append(websocket)

    def disconnect(self, run_id: str, websocket: WebSocket) -> None:
        if run_id in self.active:
            self.active[run_id].remove(websocket)
            if not self.active[run_id]:
                del self.active[run_id]

    async def broadcast(self, run_id: str, message: WSMessage) -> None:
        if run_id not in self.active:
            return
        dead: list[WebSocket] = []
        for ws in self.active[run_id]:
            try:
                await ws.send_json(message.model_dump(mode="json"))
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(run_id, ws)


manager = ConnectionManager()


@router.websocket("/ws/{run_id}")
async def websocket_endpoint(websocket: WebSocket, run_id: str) -> None:
    await manager.connect(run_id, websocket)
    try:
        while True:
            await websocket.receive_text()  # keep alive, ignore client messages
    except WebSocketDisconnect:
        manager.disconnect(run_id, websocket)