"""Deterministic synthetic data for the P0 research harness.

Produces a cointegrated pair series (XAUUSD / XAGUSD) matching the phase-5
golden-pipeline shape (flat regime -> spike -> reversion) so an end-to-end
backtest reliably produces clean, profitable round trips.

The flat section uses *identical* legs (spread exactly 0), so the rolling
z-score stays at 0 and produces no spurious entries — only the deterministic
spike drives an entry, then the reversion drives the exit.
"""

from __future__ import annotations

from atos.events.types import MarketBarEvent


def cointegrated_pairs(
    n_flat: int = 180,
    joint: float = 181.0,
    spike: float = 4.0,
    seed: int = 42,
) -> list[tuple[float, float]]:
    """Deterministic close prices for a cointegrated pair.

    Returns ``[(leg_a, leg_b), ...]``: a flat period at joint, then a 4-sigma
    divergence on leg A that reverts. Deterministic by construction — `seed`
    is accepted for API compatibility but the series is stable.

    Shape mirrors the phase-5 golden pipeline:
      joint x n_flat
      (joint + spike, joint) x 3
      (joint + spike/2, joint) x 3
      (joint + spike/4, joint) x 4
      (joint, joint) x 5   -> reversion closes the position
    """
    # `seed` kept for signature stability; output is deterministic regardless
    _ = seed
    pairs: list[tuple[float, float]] = [(joint, joint)] * n_flat
    pairs.extend([(joint + spike, joint)] * 3)
    pairs.extend([(joint + spike / 2, joint)] * 3)
    pairs.extend([(joint + spike / 4, joint)] * 4)
    pairs.extend([(joint, joint)] * 5)
    return pairs


def bars_from_pairs(pairs: list[tuple[float, float]]) -> list[MarketBarEvent]:
    """Convert pair closes into interleaved market bars for both legs."""
    out: list[MarketBarEvent] = []
    for a, b in pairs:
        out.append(MarketBarEvent(aggregate_id="XAUUSD", payload={
            "open": a, "high": a, "low": a, "close": a, "volume": 1000.0,
        }))
        out.append(MarketBarEvent(aggregate_id="XAGUSD", payload={
            "open": b, "high": b, "low": b, "close": b, "volume": 1000.0,
        }))
    return out


def synthetic_bars(seed: int = 42, n_flat: int = 180) -> list[MarketBarEvent]:
    """One-line helper: deterministic bars for a cointegrated pair backtest."""
    return bars_from_pairs(cointegrated_pairs(seed=seed, n_flat=n_flat))