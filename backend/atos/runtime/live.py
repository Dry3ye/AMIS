"""Live runtime: WallClock + MT5 adapter (demo/live account).

Wired but not exerciseable without a running MT5 terminal + credentials
(manual beta acceptance step).
"""

from __future__ import annotations

from atos.execution.mt5 import Mt5Adapter
from atos.kernel.risk import RiskGate
from atos.kernel.time import WallClock
from atos.runtime.base import Runtime, StrategyHook


class LiveRuntime(Runtime):
    """Production runtime context."""

    def __init__(
        self,
        strategy: StrategyHook,
        risk: RiskGate | None = None,
        adapter: Mt5Adapter | None = None,
        mt5_path: str | None = None,
    ) -> None:
        super().__init__(
            clock=WallClock(),
            adapter=adapter or Mt5Adapter(path=mt5_path),
            strategy=strategy,
            risk=risk,
        )
