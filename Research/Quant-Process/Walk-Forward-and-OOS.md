---
title: Walk Forward and OOS
purpose: Define walk-forward analysis and out-of-sample discipline for ATOS hypothesis confirmation.
category: Research
tags:
  - research
  - walk-forward
  - oos
  - protocol
  - quant
aliases:
  - Walk-Forward and OOS
  - Walk-Forward-and-OOS
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Walk Forward and OOS

## Purpose

Define how ATOS validates hypotheses with walk-forward analysis and strict out-of-sample (OOS) discipline, so confirmed edges are not in-sample artifacts.

## Summary

In-sample (IS) performance is evidence of *curve fitting*, not edge. Walk-forward and OOS testing are the discipline that separates a real edge from a mirage ([[Overfitting-and-Multiple-Testing]]).

### Core concepts

| Concept | Definition |
| --- | --- |
| **In-sample (IS)** | Data used to develop and tune the hypothesis. Flexibly explored ([[Evidence-Boundary]]). |
| **Out-of-sample (OOS)** | Data never used (not even peeked at) during development. Sealed before the confirmation run. |
| **Walk-forward** | Roll the IS/OOS split forward sequentially over time: train window → test window → roll → repeat. |
| **Walk-forward efficiency (WFE)** | OOS performance ÷ IS performance. Low WFE ⇒ fragile, overfit strategy. |

### OOS discipline rules

1. **Seal the split before testing** — declare the OOS window, dataset version, and config hash before any confirmation run ([[Evidence-Boundary]]).
2. **Never touch OOS during exploration** — exploration uses only the IS window.
3. **Run confirmation once** — any protocol change after sealing = new protocol, new OOS (with the change logged).
4. **Report IS and OOS together** — never present OOS figures without the IS counterpart.
5. **Use WFE as a screen** — demand a minimum WFE (e.g., ≥ 0.5 for v1) before promotion.

### Walk-forward procedure (P0)

1. Split history into sequential windows (e.g., train 3y / test 1y / roll 1y).
2. Optimize on train window only (within IS discipline).
3. Evaluate fixed parameters on the next test window (never re-optimize on test).
4. Roll forward and repeat.
5. Aggregate test-window results as the OOS performance estimate.
6. Compare against kill criteria and the cost model ([[Cost-Aware-Evaluation]]).

## References

- [[Evidence-Boundary]]
- [[Hypothesis-First-Research]]
- [[Overfitting-and-Multiple-Testing]]
- [[Think-Like-A-Quant]]
- [[Expectancy-Sharpe-and-Metrics]]

## Related Notes

- [[Evidence-Boundary]]
- [[Overfitting-and-Multiple-Testing]]
- [[Cost-Aware-Evaluation]]
- [[Quant-Research-to-Production-Loop]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Playbook-Quant-Daily-Research]]

## Implementation Notes

- The backtest harness must record IS/OOS split metadata and config hash per run.
- Walk-forward is a research tool; live operation uses the fixed confirmed parameters (with re-confirmation cadence).

## Future Improvements

- Add WFE threshold guidance per strategy family (stat arb vs momentum differ).
- Add regime-aware walk-forward windows ([[Regime-and-Nonstationarity]]).

## Examples

**Compliant:** Explore on 2019–2022 → seal config → test on 2023 → roll → 2024 → 2025 → report IS + OOS + WFE together.

**Non-compliant:** "I optimized on 2019–2024 and it works great" (no OOS separation).

## AI Summary

Walk-forward + sealed OOS discipline separates real edges from in-sample mirages; WFE screens fragility; IS and OOS always reported together.

## Open Questions

- Minimum WFE threshold for promotion (proposed ≥ 0.5, to be confirmed in requirements).