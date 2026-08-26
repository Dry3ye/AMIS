---
title: ADR-005 — Hypothesis-First Research Protocol
purpose: Freeze the hypothesis-first research protocol: falsifiable hypotheses before data work, explore/confirm evidence phases, and pre-registered promotion gates.
category: Decision Records
tags:
  - adr
  - research
  - hypothesis
  - protocol
  - evidence
aliases:
  - ADR-005
created: 2026-08-05
updated: 2026-08-05
status: accepted
adr_number: 5
---

# ADR-005 — Hypothesis-First Research Protocol

## Purpose

Freeze the institutionally rigorous research protocol so local LLMs and engineers produce testable, falsifiable research — never pattern-matching or data-dredged "strategies."

## Status

**Accepted** — 2026-08-05.

## Context

[[ADR-004-Strategy-Family-Priority]] selects Stat Arb as P0. Stat Arb's value depends entirely on research integrity: cointegration relationships, spreads, hedge ratios, and cost-aware edges are only credible if derived under a hypothesis-first protocol.

Without a frozen protocol, common failure modes appear: data mining first and retrofitting a hypothesis; unmeasurable claims; no kill criteria; exploration masquerading as confirmation.

## Decision

1. **Hypothesis before data work** — every research effort starts with a hypothesis note per [[Hypothesis-First-Research]]: claim + mechanism, scope, exact signal, metric, cost model, kill criteria, versioned (`v1` → `v2`, [[Glossary-Hypothesis-ID]]).
2. **Evidence phases are mandatory** — every hypothesis declares `explore` or `confirm` ([[Evidence-Boundary]]). Exploration is flexible in-sample discovery; confirmation is a sealed, pre-registered, one-shot out-of-sample test ([[Walk-Forward-and-OOS]]).
3. **Cost awareness is non-negotiable** — every backtest records a versioned cost model ([[Cost-Aware-Evaluation]]); gross metrics are research artifacts, not promotion inputs.
4. **Anti-overfitting discipline** — all trials are logged; promotion review sees full trial history, not the best run ([[Overfitting-and-Multiple-Testing]]).
5. **Regime clause required** — every hypothesis states its regime assumptions and regime kill criteria ([[Regime-and-Nonstationarity]]).
6. **Promotion only via the playbook** — a hypothesis reaches a live/backtest-enabled module only through [[Playbook-Promote-Idea-To-Strategy-Module]] and the [[Quant-Research-to-Production-Loop]]; AI assists research, never decides authority ([[ADR-002-AI-Is-Not-The-Trader]]).

## Consequences

### Positive

- Falsifiable, testable research output; credible Stat Arb P0 module path
- RAG and AI assistants can be safely pointed at a rigorous research protocol
- Clear gates for promotion and kill decisions

### Negative / costs

- Slower than exploratory "find something profitable" sessions
- More upfront writing discipline for every idea

### Compliance

- A "strategy" produced without a hypothesis note fails review
- A "confirmation" without a sealed OOS protocol fails review

## References

- [[ADR-004-Strategy-Family-Priority]]
- [[Hypothesis-First-Research]]
- [[Evidence-Boundary]]
- [[Walk-Forward-and-OOS]]
- [[Cost-Aware-Evaluation]]
- [[Overfitting-and-Multiple-Testing]]
- [[Regime-and-Nonstationarity]]
- [[Quant-Research-to-Production-Loop]]

## Related Notes

- [[Think-Like-A-Quant]]
- [[Glossary-Hypothesis-ID]]
- [[AI-as-Quant-Research-Assistant]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Knowledge-MOC-Quant-Mindset]]
- [[Knowledge-MOC-Strategy-Families]]

## Implementation Notes

- Research tooling (backtest harness, scoreboard) must record phase tags, trial counts, and cost model versions ([[Engine-Research-Replay-Backtest]]).

## Future Improvements

- Formal multiple-testing adjustments (deflated Sharpe) once trial volumes justify it.

## Examples

Sprint 1 Stat Arb: hypothesis note for pair-spread reversion (explore) → sealed 2025 OOS confirmation (confirm) → promotion gate.

## AI Summary

Accepted: hypothesis-first protocol with mandatory hypothesis notes, explore/confirm phases, sealed OOS, cost-aware evaluation, trial disclosure, regime clauses, and playbook-only promotion.

## Open Questions

None — decision accepted.