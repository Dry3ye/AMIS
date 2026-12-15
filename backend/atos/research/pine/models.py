"""Versioned workbench requests; unknown fields and non-finite inputs fail closed."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    source: str = Field(min_length=10, max_length=60000)


class Proposal(Source):
    goal: str = Field("Improve robustness after costs while keeping risk fixed.", max_length=4000)
    provider: Literal["builtin", "ollama", "openai", "openrouter"] = "builtin"
    cloud_consent: bool = False


class Variant(Source):
    label: str = Field(min_length=1, max_length=100)
    hypothesis: str = Field(min_length=1, max_length=2000)


class Plan(Source):
    dataset_id: str = Field(min_length=1, max_length=128)
    start: str | None = None
    end: str | None = None
    lower_dataset_id: str | None = Field(None, max_length=128)
    tick_size: float | None = Field(None, gt=0, le=100000)
    point_value: float | None = Field(None, gt=0, le=1e9)
    quantity_step: float | None = Field(None, gt=0, le=1e9)
    minimum_quantity: float | None = Field(None, gt=0, le=1e9)
    account_currency: str = Field("USD", pattern=r"^[A-Z]{3}$")
    spread_price: float = Field(0, ge=0, le=100000)
    fee_per_fill: float = Field(0, ge=0, le=100000)
    max_quantity: float = Field(1e9, gt=0, le=1e12)
    search: dict[str, list[float | int]] = Field(default_factory=dict, max_length=8)
    candidates: int = Field(16, ge=1, le=128)
    minimum_trades: int = Field(30, ge=1, le=10000)
    validation_min_trades: int = Field(5, ge=1, le=10000)
    folds: int = Field(3, ge=0, le=5)
    minutes: int = Field(15, ge=1, le=720)
    runtime_seconds: int = Field(120, ge=1, le=1200)
    max_evaluations: int = Field(256, ge=8, le=2000)
    max_bars: int = Field(100000, ge=100, le=250000)
    seed: int = Field(1729, ge=0, le=2**31 - 1)
    cost_stress: float = Field(1.5, ge=1.1, le=5)
    builtin_rules: bool = True
    proposal_id: str | None = Field(None, max_length=100)
    proposal_candidates: list[str] = Field(default_factory=list, max_length=4)
    variants: list[Variant] = Field(default_factory=list, max_length=4)
    allow_reused_final: bool = False

    @field_validator("search")
    @classmethod
    def bound_search(cls, value: dict[str, list[float | int]]) -> dict[str, list[float | int]]:
        if any(not 1 <= len(v) <= 12 for v in value.values()):
            raise ValueError("Each search input needs 1–12 numeric values")
        return value


class ChartImport(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    csv: str = Field(min_length=10, max_length=50_000_000)
    instrument_id: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,60}$")
    timeframe: str = Field("5m", pattern=r"^[1-9][0-9]*(m|h)$")
    timezone: str = Field("UTC", max_length=80)
    tick_size: float = Field(gt=0, le=100000)
    point_value: float = Field(gt=0, le=1e9)
    quantity_step: float = Field(gt=0, le=1e9)
    minimum_quantity: float = Field(gt=0, le=1e9)
    quote_currency: str = Field("USD", pattern=r"^[A-Z]{3}$")
    account_currency: str = Field("USD", pattern=r"^[A-Z]{3}$")


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    job_id: str = Field(min_length=1, max_length=100)
    csv: str = Field(min_length=10, max_length=10_000_000)
    timezone: str = Field("UTC", max_length=80)
    price_tolerance: float = Field(0.00001, ge=0, le=10000)
    time_tolerance_seconds: int = Field(0, ge=0, le=86400)
    quantity_tolerance: float = Field(1e-8, ge=0, le=10000)
    pnl_tolerance: float = Field(0.01, ge=0, le=10000)
