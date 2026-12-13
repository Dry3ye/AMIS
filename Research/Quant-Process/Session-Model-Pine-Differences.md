---
title: Session Models — Differences from the Pine Reference
purpose: Record exactly how the three session models are believed to differ from the original Pine implementations, and what cannot be settled without the source.
category: Research
tags:
  - pine
  - parity
  - session-research
  - opening-break
  - trend-pullback
  - sweep-reclaim
aliases:
  - pine-parity
created: 2026-12-13
updated: 2026-12-13
status: unverified
---

# Session Models — Differences from the Pine Reference

## Status: no parity claim

The brief says the companion package includes the original Pine code for exact
threshold reference. **No `.pine` file exists in this repository**, and the
model definitions survive only as the prose table in the brief. Signal-level
parity therefore cannot be established, and none is claimed anywhere in the
code, the reports or the handoff.

This note exists so that the gap is documented rather than latent. The harness
that will perform the comparison is `backend/atos/research/pine_parity.py`;
its tests use a synthetic reference so the machinery is proven even though the
real reference is missing.

## What was implemented, and from where

Every threshold in `backend/atos/strat/session/config.py` traces to the brief's
model table:

| Parameter | Value | Source |
|---|---:|---|
| warm-up | 60 bars | brief §3 "First reproduce the baseline" |
| ATR period / smoothing | 14 / Wilder | brief §3 |
| range lookback / midpoint | 48 | brief §3 |
| extreme lookback | 12 | brief §3 |
| efficiency lookback | 12 | brief §3 |
| opening-break window | bars 4–15 | brief model table |
| opening-break buffer | 0.05 ATR | brief model table |
| opening-break body | 0.65 ATR | brief model table |
| opening-break max span | 2.5 ATR | brief model table |
| trend efficiency min | 0.30 | brief model table |
| trend EMA separation | 0.25 ATR | brief model table |
| trend body | 0.25 ATR | brief model table |
| sweep efficiency max | 0.30 | brief model table |
| sweep pierce | > 0.05 ATR | brief model table |
| sweep max span | 2.5 ATR | brief model table |
| stop buffer / floor / cap | 0.15 / 0.7 / 2.5 ATR | brief §3 |
| reservation | 12 bars | brief §3 |

Where the table is silent — the exact EMA seed, the rounding order, the
zero-denominator rule — a choice was made and is listed below.

## Known or suspected differences

1. **EMA seeding.** Our `ema()` seeds with the simple mean of the first
   `period` values (the standard convention). Pine's `ta.ema` also seeds with
   an SMA, so these should agree, but the **first valid bar index** has not been
   checked. An off-by-one here shifts every EMA-based threshold by one bar.
2. **ATR `RMA` seeding.** Implemented as Wilder with an SMA seed, matching the
   usual `ta.rma` behaviour. Same caveat as EMA: unconfirmed.
3. **Efficiency ratio with zero movement.** Our implementation returns `None`
   (undefined) when the denominator is zero, and the rule treats `None` as "no
   signal". Pine may return `na` (which the comparison `<= 0.30` would treat as
   false) or `1.0`. On a perfectly flat 12-bar window the two would disagree.
4. **Session bar numbering.** We define bar 1 as the first bar whose **open** is
   inside the session. If Pine counts the first **close** inside the session,
   the opening-break window shifts by one bar, which changes which breakouts
   qualify.
5. **Tick rounding order.** We add the ATR buffer to the anchor and *then* round
   to an even tick. If Pine rounds the anchor first, the stop can differ by up
   to one tick — enough to change a marginal fill.
6. **Reservation origin.** We start the 12-bar reservation at the **signal**
   bar. Starting at the **fill** bar shifts it by one bar under `next_open`.
7. **Cost filter semantics.** Implemented as a gross-distance comparison and
   off by default. Whether Pine compares gross or net, and whether fees are
   included, is unknown.
8. **Overlap priority.** We order New York before London on a shared session day,
   per the brief's statement. A Pine implementation with the opposite order would
   fire a different model on the same bar.
9. **Warm-up scope.** Our 60-bar warm-up runs continuously across sessions
   rather than resetting at each session open. On a dataset with fewer than 60
   bars before a session this changes the first few valid bars.

## How to close this

1. Put the Pine source (or a CSV signal export from TradingView) in the
   repository under `Documentation/evidence/pine/`.
2. Run the harness:

   ```python
   from atos.research.pine_parity import run_parity
   report = run_parity(export_bytes, produce_ours=my_strategy_signals)
   print(report.to_dict())
   ```

3. Work through the mismatches by category. `missing_in_ours` and
   `extra_in_ours` indicate a rule difference; `level` indicates rounding or a
   buffer-order difference.
4. Update this note with the result **before** any report claims parity.

## Related notes

- [[Hypothesis-Session-Models-v1]]
- [[Evidence-Boundary]]
- [[Walk-Forward-and-OOS]]
