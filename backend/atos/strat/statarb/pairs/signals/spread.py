"""Spread construction and z-score (pure, deterministic)."""

from __future__ import annotations

from statistics import mean, pstdev


def rolling_spread(p1: list[float], p2: list[float], beta: float) -> list[float]:
    """spread_t = P1_t - beta*P2_t for the aligned trailing window."""
    return [a - beta * b for a, b in zip(p1, p2, strict=True)]


def z_score(spread: list[float]) -> float:
    """Standardized last value: (last - mean) / stdev over the window."""
    if len(spread) < 2:
        return 0.0
    sd = pstdev(spread)
    if sd == 0.0:
        return 0.0
    return (spread[-1] - mean(spread)) / sd
