---
title: ADR-009 — Session Research Contracts
purpose: Freeze bar semantics, fill sequencing, sizing, cost units, conflict priority and reporting conventions for the five-minute single-instrument research workflow.
category: Decision Records
tags:
  - adr
  - session-research
  - execution
  - accounting
aliases:
  - ADR-009
created: 2026-12-13
updated: 2026-12-13
status: accepted
adr_number: 9
---

# ADR-009 — Session Research Contracts

## Status

Accepted — 2026-12-13. Implements Milestone 0/2 of the 13 December 2026
engineering handoff.

## Context

The kernel already backtests a pairs strategy over synthetic bars and can replay
imported CSV bars without trading. The handoff adds a **single-instrument
five-minute session experiment** for XAUUSD, US30 and US100. That requires
decisions the existing code leaves implicit: what a bar timestamp means, when a
signal may use it, how a fill price is chosen, how a quantity is sized and in
which currency, how costs are charged and how outcomes are reported.

Ambiguity here produces silently wrong P&L, so the contracts are frozen before
strategy code is written (Constitution §DEVELOPMENT METHODOLOGY:
Research → Requirements → … → Tests → Implementation).

## Decisions

### 1. Bar semantics

- Every stored bar timestamp is the **bar-open time in UTC**. The close time is
  derived as `open + timeframe`; it is never stored as the primary key.
- A bar is only usable for a decision **once it has closed**. A decision taken
  "at close *t*" has seen exactly the bars opening at or before *t* − interval.
- Half-open evaluation windows: `[start, end)`.

### 2. Signal and fill sequencing (execution policies)

| Policy | Meaning | Use |
| --- | --- | --- |
| `next_open` (default) | Signal evaluated on the close of bar *i*; the order fills at the **open of the next eligible bar** *j* > *i* in the same session, with adverse costs. | Research default. |
| `signal_close` | Signal evaluated and filled at the **close of bar *i***. Labelled as a comparison mode, never the default. | Legacy parity experiments only. |

- "Eligible" excludes bars outside the instrument's session window and bars
  that arrive after a gap large enough to expire the order (default: one bar
  interval beyond the trigger bar).
- A signal that cannot fill (session cutoff, gap, end of data) **expires** and
  is reported; it is never filled later.
- Pre-entry highs/lows may never be used to price a signal-close fill.

### 3. Positions, exits and conflict priority

- One position per instrument. No pyramiding, no averaging, no partial fills.
- Entry and protective stop/target are linked: when one exits, the other is
  cancelled (no orphan exits).
- Intra-bar processing order for a bar that contains the position:
  1. Opening gap through the stop → fill at the **worse of open and stop**, plus
     slippage.
  2. Otherwise, if the stop is touched → stop fills first.
  3. Otherwise, if the target is touched → target fills.
  4. If **both** a gap-through stop and the target appear possible, the stop wins
     and the bar is flagged `ambiguous_exit`.
- Time exits use the configured holding-bars limit measured in bars of the
  instrument; end-of-data forces a close at the last completed close and flags
  the trade `end_of_data`.

### 4. Sizing

- `fixed_units`: a declared comparison quantity (default 1 unit).
- `fixed_risk`: quantity = floor-to-step( risk_usd / (|entry − stop| × multiplier
  + per-unit round-trip cost) ).
- Planned risk is computed from the **planned entry price available at signal
  time**, never from a future open. A gap can therefore exceed planned risk; the
  realised risk is reported next to the planned one.
- Minimum quantity and exposure caps are re-validated at execution; a rejected
  entry is logged with a reason code and still allows protective exits.

### 5. Currency and cost units

- Account currency: **USD**. One cost model per run:
  - spread expressed in **quote-price units** (price basis) and applied
    adversely by side: buys at `ask = mid + spread/2`, sells at `bid`.
  - slippage in **price units per side** (research default) or basis points,
    applied adversely.
  - fees **per fill**, in USD.
- Gross P&L = (exit − entry) × direction × quantity × multiplier.
- Net P&L = gross − fees − spread cost − slippage cost. Each fill records its
  own costs; nothing is charged twice.
- Net R = net P&L / initial cash risk. Price-only R (risk excluding costs) is
  reported separately and labelled.

### 6. Reporting conventions

- Report **signals**, **actual entries**, **closed trades**, **rejects**,
  **timeouts**, **ambiguous bars**, gross/net P&L, profit factor, expectancy
  (USD and R), win rate, losing streak, chronological closed-equity drawdown
  and cost breakdown.
- Closed-equity drawdown is computed on closed trades only; intrabar drawdown
  is reported separately when a bar’s high/low is available and is always
  labelled.
- Zero denominators yield `undefined` (serialised as `null`), never `0`.
- Coverage = distinct session dates with ≥1 fill ÷ eligible session dates.
  Eligible/signalled/traded/skipped/invalid sessions are counted separately and
  both-session days are reported on their own.
- All timestamps in exports are ISO-8601 UTC; exports use stable ordering
  (trade index) and text fields are prefixed so spreadsheets cannot execute
  formulas.

### 7. Time zones and sessions

- Sessions are configured in exchange-local IANA zones: `Europe/London`
  08:00–16:30 and `America/New_York` 09:30–16:00, weekdays. DST transitions are
  resolved by the zone database (`zoneinfo`), not by fixed offsets.
- The UI may display `Africa/Johannesburg` for the operator; storage and
  comparisons remain UTC.

## Consequences

- Existing pairs/synthetic behaviour is untouched: those defaults stay
  `signal_close`-equivalent and opt-in policies are additive.
- A new fill model and position ledger are required; the legacy
  `SimulatedExchange` is kept for pairs and replay.
- Gap and ambiguity flags make the simulator’s limits explicit instead of
  pretending bar data can resolve intrabar ordering.
- Costs are expressed in price units; converting to USD always goes through the
  instrument multiplier, which is recorded per dataset.

## References

- [[ADR-003-Deterministic-Trading-Engine]]
- [[ADR-005-Hypothesis-First-Research-Protocol]]
- [[ADR-006-Canonical-Event-Schema]]
- [[ADR-007-SQLite-Persistence]]
- Architecture/Kernel/Core-Step-Pipeline.md, Clock-and-Time-Model.md
- `AMIS_Design_Brief.md` §0, §2, §4
