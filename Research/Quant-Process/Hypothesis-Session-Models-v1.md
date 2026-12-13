---
title: Hypothesis — Five-Minute Session Models v1
purpose: Pre-register the three session models with expected failure conditions before any history is evaluated.
category: Research
tags:
  - hypothesis
  - session-research
  - opening-break
  - trend-pullback
  - sweep-reclaim
aliases:
  - hyp.session.m5.v1
created: 2026-12-13
updated: 2026-12-13
status: registered
hypothesis_id: hyp.session.m5.v1
---

# Hypothesis — Five-Minute Session Models v1

Per [[ADR-005-Hypothesis-First-Research-Protocol]] these are **explore-phase**
hypotheses. They are registered before any historical evaluation. No claim of
profitability is made; a profitable result is never a software acceptance
criterion.

## Scope

- Instruments (separate research markets, never combined in one run): XAUUSD,
  US30, US100.
- Timeframe: M5 bars, UTC storage, session-local decisions.
- Sessions: London 08:00–16:30 Europe/London; New York 09:30–16:00
  America/New_York; weekdays.
- One qualifying opportunity per session per instrument is the coverage
  objective. Zero-trade sessions are a valid, reportable outcome.
- Costs always applied; next-open execution is the default.

## Shared context (60-bar warm-up)

- ATR(14) with Wilder smoothing computed from prior completed bars only.
- Prior 48-bar range (high/low) and midpoint.
- Prior 12-bar extremes (high/low).
- Efficiency ratio over the prior 12 bars: |close_t − close_{t−12}| ÷ Σ|Δclose|.
- Session openers: first three bars of the session, built independently.

## Model A — Opening break

Claim: when price clears the prior 48-bar range during the first part of a
session with a dominant body, continuation exceeds costs.

Baseline rule (symmetric for shorts): bars 4–15 of the session, close clears the
range boundary by ≥ 0.05 × prior ATR, the prior bar close is inside the
boundary, body ≥ 0.65 × ATR and bar span ≤ 2.5 × ATR.

Expected failure conditions (declared before testing):

1. Breakouts that immediately retest the range produce loss clusters; no retest
   confirmation exists in the baseline.
2. Range boundaries drawn across a session gap (weekend/holiday) are stale.
3. When ATR collapses, 0.05 × ATR is inside the spread and signals are noise.
4. Under `next_open`, breakout bars that open beyond the range convert the
   signal into a chase entry and lose the edge to costs.

## Model B — Trend pullback

Claim: in a strongly trending session, a pullback to EMA20 that resumes with a
direction-aligned break of the prior bar extreme continues.

Baseline rule: prior efficiency ≥ 0.30, EMA20/EMA50 separation ≥ 0.25 × ATR,
aligned trend and positive/negative EMA20 slope, bar touches EMA20, breaks the
prior 12-bar high (longs) or low (shorts), aligned body ≥ 0.25 × ATR.

Expected failure conditions:

1. Efficiency ≥ 0.30 with a wide EMA separation late in a session marks
   exhaustion, not continuation.
2. Touch definition (wick vs close) changes trade counts materially.
3. Choppy bars that graze EMA20 satisfy the touch test without any pullback.
4. Overlap sessions (NY open inside London) produce double-counted trend
   evidence.

## Model C — Sweep reclaim

Claim: a liquidity sweep beyond the prior 12-bar extreme followed by a
directional reclaim close in discount (longs) or premium (shorts) reverts toward
the range midpoint.

Baseline rule: efficiency < 0.30, price pierces the prior extreme by > 0.05 ×
ATR, the bar closes back on the directional side of the extreme, close is in
the discount half of the 48-bar range for longs (premium half for shorts),
span ≤ 2.5 × ATR.

Expected failure conditions:

1. Real sweeps reverse faster than a single M5 bar can express; the reclaim bar
   is already the move.
2. The discount/premium filter removes most valid shorts in a rising range.
3. Stop anchored at the sweep wick produces > 2.5 × ATR risk exactly in the
   situations where the sweep is most violent, so those trades are rejected.
4. `next_open` entries after a reclaim gap past the reclaim level destroy the
   edge.

## Priority (Auto model)

Baseline Auto evaluates opening break → trend pullback → sweep reclaim, with
New York evaluated before London on overlap days. This is a **fixed, declared
priority**, not a score. Suppressed qualifying alternatives are logged for
audit even when no entry is taken.

## Cost filter and reservation

The original Pine reference includes a cost filter and a 12-bar reservation
window. Both are preserved in `signal_close` comparison mode only; `next_open`
mode measures costs explicitly per fill instead.

## Target / reward study

Targets 1R, 1.5R, 2R and 2.5R are compared on a **common observation window**.
Selection uses completed training trades only, discards samples that cross the
training boundary, and is frozen before the holdout window is evaluated. Sample
size is displayed; below 30 training examples the 1.5R fallback is used and the
estimate is flagged weak.

## Kill criteria

- Fewer than 30 training examples per instrument/model: keep the 1.5R fallback,
  flag weak, do not promote.
- Any model whose net expectancy is negative after costs in both training and
  holdout keeps status `explore` and is not promoted.
- Parity with Pine is never claimed without documenting price and indicator
  differences.

## Data note

No free intraday feed is reachable in this environment. The workflow ships with
documented synthetic fixtures (explicitly marked `fixture`) and a converter
contract for a verified broker export. Fixture results establish software
behaviour only.

## References

- [[ADR-005-Hypothesis-First-Research-Protocol]]
- [[ADR-009-Session-Research-Contracts]]
- `AMIS_Design_Brief.md` §3
