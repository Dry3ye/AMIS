"""Pydantic schemas for ATOS API (Phase 7)."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


class RunType(str, Enum):
    BACKTEST = "backtest"
    REPLAY = "replay"
    LIVE = "live"


class RunStatus(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class StrategyInfo(BaseModel):
    name: str
    description: str
    version: str
    parameters: dict[str, Any]


class BacktestRequest(BaseModel):
    strategy: str = "strat.statarb.pairs"
    seed: int = 42
    n_flat: int = 180
    config: Optional[dict[str, Any]] = None


class BacktestResponse(BaseModel):
    run_id: str
    strategy: str
    bars: int
    fills: int
    metrics: dict[str, Any]


class RunListItem(BaseModel):
    run_id: str
    run_type: RunType
    strategy: str
    status: RunStatus
    started_at: datetime
    finished_at: Optional[datetime] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RunDetail(BaseModel):
    run_id: str
    run_type: RunType
    strategy: str
    status: RunStatus
    started_at: datetime
    finished_at: Optional[datetime] = None
    dataset_id: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    events: list[dict[str, Any]] = Field(default_factory=list)


class DatasetRegisterRequest(BaseModel):
    dataset_id: str
    symbol: str
    timeframe: str
    source: str
    rows: int = 0
    start: Optional[datetime] = None
    end: Optional[datetime] = None
    checksum: Optional[str] = None


class DatasetResponse(BaseModel):
    dataset_id: str
    symbol: str
    timeframe: str
    source: str
    rows: int
    start: Optional[datetime] = None
    end: Optional[datetime] = None
    checksum: Optional[str] = None
    registered_at: datetime


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class WSMessageType(str, Enum):
    RUN_STARTED = "run_started"
    RUN_PROGRESS = "run_progress"
    RUN_COMPLETED = "run_completed"
    RUN_FAILED = "run_failed"
    FILL = "fill"
    INTENT = "intent"
    METRICS_UPDATE = "metrics_update"


class WSMessage(BaseModel):
    type: WSMessageType
    run_id: str
    timestamp: datetime
    payload: dict[str, Any]


class JournalEntryType(str, Enum):
    TRADE_REVIEW = "trade_review"
    HYPOTHESIS_CRITIQUE = "hypothesis_critique"
    REGIME_ASSESSMENT = "regime_assessment"
    PARAMETER_SENSITIVITY = "parameter_sensitivity"
    RUN_SUMMARY = "run_summary"


class JournalEntryResponse(BaseModel):
    entry_id: str
    entry_type: JournalEntryType
    run_id: str
    hypothesis_id: str | None = None
    strategy: str | None = None
    symbol: str | None = None
    side: str | None = None
    entry_price: float | None = None
    exit_price: float | None = None
    quantity: float | None = None
    pnl: float | None = None
    entry_time: str | None = None
    exit_time: str | None = None
    rationale: str | None = None
    ai_review: dict[str, Any] | None = None
    total_trades: int | None = None
    total_pnl: float | None = None
    expectancy: float | None = None
    win_rate: float | None = None
    profit_factor: float | None = None
    sharpe: float | None = None
    max_drawdown: float | None = None
    turnover: float | None = None
    ai_summary: dict[str, Any] | None = None
    tags: list[str] = []
    created_at: str


class JournalSearchRequest(BaseModel):
    q: str
    limit: int = 20


class JournalSearchResponse(BaseModel):
    results: list[JournalEntryResponse]
    total: int