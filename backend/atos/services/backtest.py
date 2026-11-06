"""Backtest orchestration: run the kernel, persist the run, journal the outcome."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from atos.config import Settings
from atos.connectivity.models import MarketBar
from atos.connectivity.repository import MarketDataRepository
from atos.db.event_store import EventStore
from atos.db.migrate import migrate
from atos.db.repository import RunRepository
from atos.domain.intent import Intent
from atos.errors import ValidationError
from atos.events.base import DomainEvent
from atos.events.types import MarketBarEvent
from atos.journal.store import (
    JournalStore,
    build_run_entry_from_metrics,
    build_trade_entries_from_fills,
)
from atos.research.metrics import compute_metrics
from atos.research.synthetic import synthetic_bars
from atos.runtime.backtest import BacktestRuntime
from atos.strat.statarb.pairs import PairsConfig, StatArbPairs

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BacktestResult:
    """Outcome of one persisted backtest run."""

    run_id: str
    strategy: str
    bars: int
    fills: int
    metrics: dict[str, Any] = field(default_factory=dict)


class BacktestService:
    """Runs a strategy over a bar stream as a first-class, persisted run."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def run(
        self,
        *,
        strategy: str = "strat.statarb.pairs",
        config: PairsConfig | None = None,
        seed: int = 42,
        n_flat: int = 180,
        dataset_ids: list[str] | None = None,
    ) -> BacktestResult:
        """Execute the backtest, recording the run, its events and its journal."""
        cfg = config or PairsConfig()
        db_path = self.settings.db_path
        migrate(db_path)

        run_id = f"run.{uuid4().hex[:12]}"
        if dataset_ids is not None:
            imported = MarketDataRepository(db_path).load_bars(dataset_ids)
            if strategy == "research.data_validation":
                strategy_hook = _no_trade_strategy
            elif strategy == "strat.statarb.pairs":
                required = {symbol for pair in cfg.pairs for symbol in pair}
                available = {bar.instrument_id for bar in imported}
                missing = required - available
                if missing:
                    raise ValidationError(
                        "selected datasets do not include configured strategy instruments: "
                        + ", ".join(sorted(missing))
                    )
                strategy_hook = StatArbPairs(cfg)
            else:
                raise ValidationError(f"unsupported strategy '{strategy}'")
            bars = [_bar_event(bar) for bar in imported]
            dataset_id = dataset_ids[0]
        else:
            if strategy != "strat.statarb.pairs":
                raise ValidationError("data validation runs require imported dataset_ids")
            bars = synthetic_bars(seed=seed, n_flat=n_flat)
            dataset_id = None
            strategy_hook = StatArbPairs(cfg)

        with EventStore(db_path) as store:
            runtime = BacktestRuntime(
                bars=bars,
                strategy=strategy_hook,
                strategy_name=strategy,
                persistence=store,
                runs=RunRepository(db_path),
                run_id=run_id,
                dataset_id=dataset_id,
                dataset_ids=dataset_ids,
            )
            runtime.run()

        metrics = compute_metrics(runtime.fills)
        self._write_journal(run_id, strategy, cfg, runtime, metrics)

        return BacktestResult(
            run_id=run_id,
            strategy=strategy,
            bars=len(bars),
            fills=len(runtime.fills),
            metrics=metrics.as_dict(),
        )

    def _write_journal(
        self,
        run_id: str,
        strategy: str,
        config: PairsConfig,
        runtime: BacktestRuntime,
        metrics: Any,
    ) -> None:
        """Journaling is best-effort: a completed run must not fail because of it."""
        completed = runtime.completed_run or {}
        try:
            store = JournalStore(self.settings.db_path)
            trades = build_trade_entries_from_fills(
                run_id=run_id,
                hypothesis_id=config.hypothesis_id,
                strategy=strategy,
                fills=runtime.fills,
            )
            run_entry = build_run_entry_from_metrics(
                run_id=run_id,
                strategy=strategy,
                run_type="backtest",
                status=str(completed.get("status", "completed")),
                started_at=str(completed.get("started_at", "")),
                finished_at=str(completed.get("finished_at", "")),
                metrics=metrics,
            )
            store.replace_for_run(run_id, trades, run_entry)
        except Exception as exc:  # noqa: BLE001 - journal must never break a run
            logger.error(
                "journal.generation_failed",
                extra={"run_id": run_id, "error_type": type(exc).__name__},
            )


def _bar_event(bar: MarketBar) -> MarketBarEvent:
    """Convert imported completed bars into canonical runtime events."""
    return MarketBarEvent(
        occurred_at=bar.timestamp,
        aggregate_id=bar.instrument_id,
        payload={
            "open": bar.open,
            "high": bar.high,
            "low": bar.low,
            "close": bar.close,
            "volume": bar.volume,
            "provider_symbol": bar.provider_symbol,
            "provenance": bar.provenance,
        },
    )


def _no_trade_strategy(state: dict[str, Any], event: DomainEvent) -> list[Intent]:
    """Data-quality replay hook; deliberately observes bars and emits no orders."""
    return []
