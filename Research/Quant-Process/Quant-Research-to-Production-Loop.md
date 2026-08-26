---
title: Quant Research to Production Loop
purpose: Define the closed loop from research hypothesis through promotion to production strategy module and back.
category: Research
tags:
  - research
  - production
  - loop
  - protocol
  - quant
aliases:
  - Quant Research to Production Loop
  - Quant-Research-to-Production-Loop
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Quant Research to Production Loop

## Purpose

Define the closed-loop lifecycle that takes a research hypothesis through confirmation, promotion, production module hosting, and post-production review — then feeds results back into research.

## Summary

ATOS is a platform, not a bot ([[ADR-001-Platform-Not-Bot]]). The research-to-production loop is how an idea becomes a hosted strategy module with documented, tested, risk-bounded packaging.

### The loop

```
1. Hypothesis ([[Hypothesis-First-Research]])
   ↓
2. Exploration ([[Evidence-Boundary]] — explore phase)
   ↓
3. Confirmation (sealed OOS, [[Evidence-Boundary]], [[Walk-Forward-and-OOS]])
   ↓
4. Promotion decision ([[Playbook-Promote-Idea-To-Strategy-Module]])
   ↓
5. Module packaging (strategy package with hypothesis_id, tests, docs, config)
   ↓
6. Backtest / Replay validation ([[Engine-Research-Replay-Backtest]])
   ↓
7. Paper / demo period ([[Playbook-Promote-Idea-To-Strategy-Module]] gate 9)
   ↓
8. Live enablement (deterministic kernel, risk limits enforced — [[ATOS-System-Kernel]])
   ↓
9. Post-trade review + journal ([[AI-as-Quant-Research-Assistant]])
   ↓
10. Performance analytics ([[Expectancy-Sharpe-and-Metrics]]) → feeds back to 1
```

### Loop invariants

- **Every stage is documented** — no undocumented promotion, no unpromoted live module.
- **Every artifact carries hypothesis_id** ([[Glossary-Hypothesis-ID]]) — research claims stay traceable to live/backtest performance.
- **AI assists, never decides authority** ([[ADR-002-AI-Is-Not-The-Trader]]).
- **Determinism is preserved** — live module runs in the deterministic kernel only ([[ADR-003-Deterministic-Trading-Engine]]).
- **Kill is a first-class outcome** — a hypothesis may be killed at any stage; kill criteria are pre-declared ([[Regime-and-Nonstationarity]]).

## References

- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Hypothesis-First-Research]]
- [[Evidence-Boundary]]
- [[ADR-001-Platform-Not-Bot]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[ADR-003-Deterministic-Trading-Engine]]

## Related Notes

- [[Hypothesis-First-Research]]
- [[Evidence-Boundary]]
- [[Walk-Forward-and-OOS]]
- [[Cost-Aware-Evaluation]]
- [[Overfitting-and-Multiple-Testing]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Playbook-Quant-Daily-Research]]
- [[AI-as-Quant-Research-Assistant]]
- [[Expectancy-Sharpe-and-Metrics]]

## Implementation Notes

- This loop is the operational backbone for the roadmap ([[ADR-004-Strategy-Family-Priority]]).
- Research tooling, kernel, and analytics must all read/write the same hypothesis_id stream.

## Future Improvements

- Automated loop-status tracker (hypothesis → promoted → live → killed).
- Paper-trading gate duration policy.

## Examples

**Live edge to research:** StatArb pairs module underperforms after regime change → post-trade review notes it → new hypothesis note drafted → confirmation run scheduled.

## AI Summary

Research-to-production is a closed, documented, hypothesis-id-traceable loop: hypothesis → explore → confirm → promote → package → validate → paper → live → review → analytics → back to research.

## Open Questions

- Whether promotion creates a versioned strategy manifest consumed by the kernel (pending module architecture research).