"""Pydantic schemas for the ATOS API.

Request models bound every input that drives CPU or storage work; unknown
fields are rejected so a typo in a config key returns 422 instead of 500.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_BACKTEST_BARS = 50_000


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


class PairsConfigInput(BaseModel):
    """Validated subset of ``PairsConfig`` accepted over HTTP."""

    model_config = ConfigDict(extra="forbid")

    pairs: list[tuple[str, str]] | None = None
    beta_mode: Literal["fixed", "ols"] | None = None
    lookback: int | None = Field(None, ge=2, le=10_000)
    z_entry: float | None = Field(None, gt=0, le=10)
    z_exit: float | None = Field(None, ge=0, le=10)
    z_kill: float | None = Field(None, gt=0, le=50)
    qty_rule: Literal["fixed_100", "risk_1pct"] | None = None
    notional_usd: float | None = Field(None, gt=0, le=10_000_000)
    hypothesis_id: str | None = Field(None, min_length=1, max_length=128)


class BacktestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: Literal["strat.statarb.pairs"] = "strat.statarb.pairs"
    seed: int = Field(42, ge=0, le=2**31 - 1)
    n_flat: int = Field(
        180,
        ge=10,
        le=MAX_BACKTEST_BARS,
        description="Number of flat (pre-signal) bars in the synthetic series.",
    )
    config: PairsConfigInput | None = None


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
    finished_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RunDetail(RunListItem):
    dataset_id: str | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)


class DatasetRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: str = Field(..., min_length=1, max_length=128)
    symbol: str = Field(..., min_length=1, max_length=32)
    timeframe: str = Field(..., min_length=1, max_length=16)
    source: str = Field(..., min_length=1, max_length=64)
    rows: int = Field(0, ge=0)
    start: datetime | None = None
    end: datetime | None = None
    checksum: str | None = None


class DatasetResponse(BaseModel):
    dataset_id: str
    symbol: str
    timeframe: str
    source: str
    rows: int
    first_ts: str | None = None
    last_ts: str | None = None
    checksum: str | None = None
    registered_at: datetime


class DatabaseHealthResponse(BaseModel):
    status: Literal["ready", "unavailable"]


class MigrationHealthResponse(BaseModel):
    status: Literal["ready", "pending", "incompatible", "incomplete", "unavailable"]
    expected: list[int] = Field(default_factory=list)
    applied: list[int] = Field(default_factory=list)
    pending: list[int] = Field(default_factory=list)
    unexpected: list[int] = Field(default_factory=list)
    missing_tables: list[str] = Field(default_factory=list)


class LMStudioHealthResponse(BaseModel):
    status: Literal["ready", "unavailable", "no_models", "model_not_loaded", "invalid_response"]
    model: str
    required: bool = False


class HealthChecks(BaseModel):
    database: DatabaseHealthResponse
    migrations: MigrationHealthResponse
    lm_studio: LMStudioHealthResponse


class HealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    service: str
    version: str
    database: str
    checks: HealthChecks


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
    tags: list[str] = Field(default_factory=list)
    created_at: str


class JournalSearchRequest(BaseModel):
    q: str = Field(..., min_length=1)
    limit: int = Field(20, ge=1, le=100)


class JournalSearchResponse(BaseModel):
    results: list[JournalEntryResponse]
    total: int
