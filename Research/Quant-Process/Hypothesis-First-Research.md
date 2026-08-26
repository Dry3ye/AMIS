---
title: Hypothesis-First Research
purpose: Define the hypothesis-first research protocol: falsifiable, testable, edge-stated, versioned hypotheses before any data work.
category: Research
tags:
  - research
  - hypothesis
  - protocol
  - quant
aliases:
  - Hypothesis First Research
  - Hypothesis-First-Research
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Hypothesis-First Research

## Purpose

Define the mandatory protocol for starting any ATOS quant research: a falsifiable, testable, edge-stated hypothesis note **before** any data exploration or backtest.

## Summary

Per [[Think-Like-A-Quant]], the first question is never "is this profitable?" but "what falsifiable edge do I believe exists, and how do I measure it?" This note is the protocol for turning that belief into a [[Glossary-Hypothesis-ID|hypothesis note]].

### Required components of a hypothesis note

1. **Claim** — a precise, falsifiable statement of the expected edge and the market mechanism behind it (why it exists: structure, bias, liquidity, risk premium).
2. **Scope** — symbols, timeframe(s), regime conditions, data window.
3. **Signal definition** — exact, reproducible rules for entry/exit (no discretionary "fits").
4. **Metric** — one (or few) evaluation metric(s) from [[Expectancy-Sharpe-and-Metrics]] net of costs.
5. **Cost model** — explicit costs (spread, commission, slippage) via [[Cost-Aware-Evaluation]].
6. **Kill criteria** — pre-declared conditions that falsify the hypothesis.
7. **Version discipline** — material change to logic/scope ⇒ new version (`v1` → `v2`), never silent mutation ([[Glossary-Hypothesis-ID]]).

### Phase tagging

Every hypothesis note must declare its evidence phase ([[Evidence-Boundary]]):

- `explore` — weak evidence, structured exploration allowed
- `confirm` — pre-registered protocol, sealed out-of-sample ([[Walk-Forward-and-OOS]])

### Anti-patterns

- Data mining first, hypothesis retrofitted after
- Unmeasurable claims ("it just feels right")
- No kill criteria
- Multiple hypotheses tested in one unlogged session ([[Playbook-Quant-Daily-Research]])

## References

- [[Think-Like-A-Quant]]
- [[Glossary-Hypothesis-ID]]
- [[Evidence-Boundary]]
- [[Playbook-Quant-Daily-Research]]
- [[ATOS-Constitution]] §PROJECT PHILOSOPHY

## Related Notes

- [[Evidence-Boundary]]
- [[Walk-Forward-and-OOS]]
- [[Overfitting-and-Multiple-Testing]]
- [[Cost-Aware-Evaluation]]
- [[Quant-Research-to-Production-Loop]]
- [[Glossary-Hypothesis-ID]]
- [[AI-as-Quant-Research-Assistant]]

## Implementation Notes

- Use this protocol in AI prompts: never let the AI propose a "strategy" without a hypothesis note.
- RAG should retrieve this note whenever a research request begins.

## Future Improvements

- Add a hypothesis note template with the required components.
- Add a hypothesis status board (draft → explore → confirm → promoted/killed).

## Examples

**Good hypothesis:** "In ranging XAUUSD regimes (ADX < 20 on M15), price tends to fill fair value gaps within 5 bars; I will test mean-reversion entry at FVG midpoint with 1R target, 3R stop, costs at 0.05% round-trip, kill if win-rate < 40% over 100 OOS signals."

**Bad hypothesis:** "FVG+OB combos are profitable." (no scope, no metric, no mechanism, no kill criteria)

## AI Summary

Mandatory protocol: hypothesis note with claim, scope, signal, metric, costs, kill criteria, version discipline, and phase tag — written before any data work.

## Open Questions

- Whether hypothesis notes become a database entity in the knowledge store (pending database research).