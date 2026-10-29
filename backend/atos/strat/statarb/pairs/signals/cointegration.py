"""Beta estimation for cointegrated pairs (pure, deterministic)."""

from __future__ import annotations


def estimate_beta(p1: list[float], p2: list[float], mode: str = "fixed") -> float:
    """Hedge ratio beta for spread = P1 - beta*P2.

    - "fixed": beta = 1.0 (equal-weight spread, P0 default)
    - "ols":   least-squares slope of P1 on P2 (rolling, no look-ahead)
    """
    if mode != "ols":
        return 1.0
    if len(p1) != len(p2) or len(p1) < 2:
        return 1.0
    mx = sum(p2) / len(p2)
    my = sum(p1) / len(p1)
    num = sum((x - mx) * (y - my) for x, y in zip(p2, p1, strict=True))
    den = sum((x - mx) ** 2 for x in p2)
    if den == 0.0:
        return 1.0
    return num / den
