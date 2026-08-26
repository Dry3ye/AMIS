---
title: Overfitting and Multiple Testing
purpose: Define the overfitting and multiple-testing hazards for ATOS research and the defenses against them.
category: Research
tags:
  - research
  - overfitting
  - multiple-testing
  - protocol
  - quant
aliases:
  - Overfitting and Multiple Testing
  - Overfitting-and-Multiple-Testing
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Overfitting and Multiple Testing

## Purpose

Define the two most common research failures — overfitting and multiple testing — and the mandatory defenses ATOS applies so confirmed edges are not statistical mirages.

## Summary

Per [[Think-Like-A-Quant]] principle #4: overfitting is the default failure mode. Every hypothesis test exists in a context of many untested and tested variants, and that context changes how much the result is worth.

### The hazards

| Hazard | Description | Typical manifestation |
| --- | --- | --- |
| **Overfitting** | Model fits noise in the training sample, not a real edge | Great IS, collapsed OOS |
| **Multiple testing** | Testing many variants / parameters inflates the chance that *some* variant looks good by chance | "Best of 50" reported as if it were one test |
| **Selection bias** | Choosing the result after seeing the outcomes | Reporting only the winning symbol/timeframe |

### Defenses

1. **Pre-register the protocol** — hypothesis note with exact signal, metric, costs, kill criteria ([[Hypothesis-First-Research]], [[Evidence-Boundary]]).
2. **Sealed OOS** — one confirmation run on untouched data ([[Walk-Forward-and-OOS]]).
3. **Report all trials** — log every variant tested (scoreboard discipline), not just the best ([[Playbook-Quant-Daily-Research]]).
4. **Expectancy with uncertainty** — few trades mean wide confidence intervals; do not promote on n=20 miracles ([[Expectancy-Sharpe-and-Metrics]]).
5. **Parameter parsimony** — prefer simple hypotheses; more free parameters need proportionally more evidence.
6. **Walk-forward efficiency (WFE) screen** — low WFE flags fragility ([[Walk-Forward-and-OOS]]).

### Multiple-testing adjustment (future)

- As trial counts grow, apply formal adjustments (e.g., deflated Sharpe, Bonferroni-style gates) before promotion. Research note deferral.

## References

- [[Think-Like-A-Quant]]
- [[Evidence-Boundary]]
- [[Walk-Forward-and-OOS]]
- [[Hypothesis-First-Research]]
- [[Expectancy-Sharpe-and-Metrics]]

## Related Notes

- [[Evidence-Boundary]]
- [[Walk-Forward-and-OOS]]
- [[Cost-Aware-Evaluation]]
- [[Quant-Research-to-Production-Loop]]
- [[Playbook-Quant-Daily-Research]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]

## Implementation Notes

- The backtest harness should track a trial count per hypothesis (`explore` runs are logged).
- Promotion review must see the full trial history, not just the best run.

## Future Improvements

- Deflated Sharpe research note and implementation.
- Bootstrap confidence intervals for expectancy.

## Examples

**Compliant:** 50 explores logged, 1 sealed confirmation, OOS survives costs, WFE ≥ 0.5, n = 140 trades.

**Non-compliant:** 1,000 parameter combinations searched, best one reported as "Sharpe 2.8" with no trial history.

## AI Summary

Overfitting and multiple testing are the default research failure modes; defenses are pre-registration, sealed OOS, full trial disclosure, parsimony, and uncertainty-aware metrics.

## Open Questions

- When to require formal multiple-testing adjustments (proposed: when total trials per hypothesis > 100).