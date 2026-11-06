"""Backtest runtime: VirtualClock + historical bars + SimulatedExchange."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, cast

from atos.db.event_store import EventStore
from atos.db.repository import RunRepository
from atos.events.base import DomainEvent
from atos.execution.sim import SimulatedExchange
from atos.kernel.risk import RiskGate
from atos.kernel.time import VirtualClock
from atos.runtime.base import Runtime, StrategyHook


class BacktestRuntime(Runtime):
    """Deterministic backtest over a bar stream."""

    def __init__(
        self,
        bars: Sequence[DomainEvent],
        strategy: StrategyHook,
        risk: RiskGate | None = None,
        exchange: SimulatedExchange | None = None,
        start: datetime | None = None,
        persistence: EventStore | None = None,
        runs: RunRepository | None = None,
        run_id: str | None = None,
        dataset_id: str | None = None,
        dataset_ids: list[str] | None = None,
        strategy_name: str | None = None,
    ) -> None:
        self.bars = list(bars)
        self.runs = runs
        self.dataset_id = dataset_id
        self.dataset_ids = list(dataset_ids or ([dataset_id] if dataset_id else []))
        self.strategy_name = strategy_name or strategy.__name__
        self.completed_run: dict[str, Any] | None = None
        super().__init__(
            clock=VirtualClock(start or datetime(2020, 1, 1, tzinfo=UTC)),
            adapter=exchange or SimulatedExchange(),
            strategy=strategy,
            risk=risk,
            persistence=persistence,
            run_id=run_id,
        )

    @property
    def fills(self) -> list[tuple[str, str, str, float, float]]:
        return cast(list[tuple[str, str, str, float, float]], self.adapter.fills)  # type: ignore[attr-defined]

    def run(self) -> None:
        """Step every bar through the pipeline; track run lifecycle."""
        if self.runs is not None:
            row = self.runs.start(
                "backtest",
                self.strategy_name,
                dataset_id=self.dataset_id,
                run_id=self.run_id,
                metadata={"dataset_ids": self.dataset_ids} if self.dataset_ids else None,
            )
            self.run_id = row["run_id"]
        try:
            for bar in self.bars:
                self.step(bar)
        except Exception as exc:
            if self.runs is not None and self.run_id:
                self.runs.fail(self.run_id, str(exc))
            raise
        if self.runs is not None and self.run_id:
            self.completed_run = self.runs.finish(self.run_id, metadata={"fills": len(self.fills)})
