"""Five-minute session strategy family (Milestone 3).

The strategy is split into pure pieces so each is independently testable:

- ``indicators``: ATR(14), EMA20/50, efficiency ratio, range and extremes.
- ``config``: typed, validated configuration with a manifest.
- ``rules``: the three baseline models plus the fixed-priority Auto combination.
- ``strategy``: a pure ``Signal`` producer that never touches execution.
"""

from atos.strat.session.config import SessionConfig, default_config
from atos.strat.session.rules import SESSION_MODELS
from atos.strat.session.strategy import SessionStrategy

STRATEGY_ID = "strat.session.m5"

__all__ = ["SESSION_MODELS", "STRATEGY_ID", "SessionConfig", "SessionStrategy", "default_config"]
