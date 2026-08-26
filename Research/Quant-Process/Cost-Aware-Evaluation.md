---
title: Cost-Aware Evaluation
purpose: Define the mandatory cost model discipline for all ATOS backtests and hypothesis evaluation.
category: Research
tags:
  - research
  - costs
  - evaluation
  - protocol
  - quant
aliases:
  - Cost Aware Evaluation
  - Cost-Aware-Evaluation
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Cost-Aware Evaluation

## Purpose

Mandate that every ATOS backtest and hypothesis evaluation accounts for explicit transaction costs — a strategy that is not net-positive after costs has no edge.

## Summary

Per [[Think-Like-A-Quant]] principle #3: costs and capacity bound everything. Gross PnL is a research artifact; net PnL is the only decision input. This note defines the cost model discipline.

### Required cost components

| Cost | Default model (P0) | Notes |
| --- | --- | --- |
| **Spread** | Fixed per-symbol spread (config) | Or from recorded data if available |
| **Commission** | Fixed per-lot / per-order (config) | MT5 broker-specific |
| **Slippage** | Fixed basis points per fill (config) | Conservative default |
| **Swap / financing** | Overnight rate per symbol (config) | For positions held overnight |
| **Slippage on OOS** | Same model, do not relax | Never use optimistic costs for OOS |

### Evaluation rules

1. **Always evaluate net of costs** — any metric reported without a cost model is flagged as `gross` and not promotion-eligible.
2. **Version the cost model** — cost model changes are versioned like config; every run records `cost_model_version`.
3. **Conservative by default** — when unsure, overestimate costs. A strategy that survives conservative costs is more credible.
4. **Attach to every run** — `run_id` links to config hash + cost model version ([[Engine-Research-Replay-Backtest]]).

### Turnover sensitivity

- High-turnover strategies are cost-sensitive. Report turnover alongside net expectancy ([[Expectancy-Sharpe-and-Metrics]]).
- If net edge disappears above realistic costs, the hypothesis is not viable at that turnover.

## References

- [[Think-Like-A-Quant]]
- [[Expectancy-Sharpe-and-Metrics]]
- [[Evidence-Boundary]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]

## Related Notes

- [[Hypothesis-First-Research]]
- [[Walk-Forward-and-OOS]]
- [[Overfitting-and-Multiple-Testing]]
- [[Quant-Research-to-Production-Loop]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Engine-Research-Replay-Backtest]]

## Implementation Notes

- The backtest harness must require a cost model config; no run without it.
- Cost model defaults live in versioned config, never inline in backtest code.

## Future Improvements

- Per-asset cost curves (cost vs size) for capacity analysis.
- Broker-specific cost adapters (MT5 first).

## Examples

**Compliant:** StatArb pairs strategy reports net expectancy +0.12R after 0.05% round-trip costs, turnover 2.1, and survives at 0.10% costs (sensitivity test).

**Non-compliant:** "Sharpe 3.0!" — reported gross, no cost model attached.

## AI Summary

Cost-aware evaluation is mandatory: spread + commission + slippage + swap, versioned, conservative, attached to every run; gross metrics are research artifacts only.

## Open Questions

- Default slippage basis points per symbol class (to be set in cost config).