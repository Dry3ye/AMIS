---
title: Think Like A Quant
purpose: Define the institutional quant mindset principles that govern ATOS research, hypothesis formation, and evaluation.
category: Architecture
tags:
  - quant
  - mindset
  - research
  - methodology
aliases:
  - Think Like A Quant
  - Quant Mindset
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Think Like A Quant

## Purpose

Define the institutional quant mindset that governs all ATOS research, hypothesis formation, and evaluation — so that AI assistants and human operators approach problems with rigor, not pattern-matching.

## Summary

Thinking like a quant at ATOS means internalizing these principles:

### 1. Hypothesis before data dredging

Never ask "find me a profitable strategy." Ask "what falsifiable edge do I believe exists, and how do I measure it?" See [[Hypothesis-First-Research]] and [[Glossary-Hypothesis-ID]].

### 2. Edge is an economic statement, not a chart pattern

Every hypothesis must state *why* the edge exists (market structure, behavioral bias, liquidity provision, risk premium) — not merely *that* a pattern historically repeated.

### 3. Costs and capacity bound everything

A strategy that is profitable gross but unprofitable net of spread, commission, and slippage has no edge. See [[Cost-Aware-Evaluation]] and [[Expectancy-Sharpe-and-Metrics]].

### 4. Overfitting is the default failure mode

Multiple testing, parameter mining, and in-sample tuning produce mirages. See [[Overfitting-and-Multiple-Testing]] and [[Playbook-Quant-Daily-Research]].

### 5. Evidence has phases and boundaries

Exploration evidence is weaker than confirmation evidence. Never let exploration masquerade as confirmation. See [[Evidence-Boundary]] and [[Walk-Forward-and-OOS]].

### 6. Regimes exist; stationarity is an assumption, not a fact

The market is non-stationary. A hypothesis must state its regime assumptions and its kill criteria. See [[Regime-and-Nonstationarity]].

### 7. The machine is deterministic; the human and AI are the research loop

The kernel makes reproducible decisions ([[ADR-003-Deterministic-Trading-Engine]]). Humans and AI improve the hypothesis pipeline — they do not improvise live trades ([[ADR-002-AI-Is-Not-The-Trader]]).

## References

- [[Primary-Objective-ATOS-Constitution]]
- [[ATOS-Constitution]] §PROJECT PHILOSOPHY
- [[Playbook-Quant-Daily-Research]]
- [[AI-as-Quant-Research-Assistant]]

## Related Notes

- [[Knowledge-MOC-Quant-Mindset]]
- [[Hypothesis-First-Research]]
- [[Evidence-Boundary]]
- [[Overfitting-and-Multiple-Testing]]
- [[Cost-Aware-Evaluation]]
- [[Expectancy-Sharpe-and-Metrics]]
- [[ATOS-System-Kernel]]

## Implementation Notes

- This note is the canonical "quant mindset" reference for AI prompts and RAG routing.
- Link new quant research notes back here so the mindset is consistently applied.

## Future Improvements

- Add worked examples of hypothesis write-ups (good vs bad).
- Add a "red-team your backtest" checklist.

## Examples

**Quant thinking:** "I believe XAUUSD M15 reacts to fair value gaps in ranging regimes with a mean-reversion tendency within 5 bars; I will test this with a defined metric, cost model, and kill criteria."

**Non-quant thinking:** "This indicator looks good on the chart. Let's trade it."

## AI Summary

Think Like A Quant = hypothesis-first, edge-as-economic-statement, cost-aware, overfitting-aware, phase-disciplined, regime-aware, deterministic-machine mindset for all ATOS research.

## Open Questions

- None.