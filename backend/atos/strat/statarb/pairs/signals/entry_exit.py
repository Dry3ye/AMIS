"""Deterministic entry/exit/kill decision rules."""

from __future__ import annotations

from atos.strat.statarb.pairs.config import PairsConfig


def decision(z: float, config: PairsConfig) -> str:
    """Flat-state decision: 'entry' when |z| >= z_entry, else 'wait'."""
    return "entry" if abs(z) >= config.z_entry else "wait"


def in_position_action(z: float, config: PairsConfig) -> str:
    """Positioned-state action: 'exit' on reversion or kill, else 'hold'."""
    if abs(z) <= config.z_exit or abs(z) >= config.z_kill:
        return "exit"
    return "hold"
