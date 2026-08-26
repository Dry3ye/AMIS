---
title: Evidence Boundary
purpose: Define the explore vs confirm evidence phases and the rules for crossing between them — protecting research integrity.
category: Research
tags:
  - research
  - evidence
  - protocol
  - quant
aliases:
  - Evidence Boundary
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Evidence Boundary

## Purpose

Define the two research phases — **explore** and **confirm** — and the boundary rules between them, so weak exploration evidence never masquerades as confirmation.

## Summary

Per [[Think-Like-A-Quant]] principle #5, evidence has phases and boundaries. A hypothesis moves through phases as its evidence strengthens. The boundary rules prevent "peeking" and false confidence.

### The two phases

| Phase | Purpose | Evidence strength | Allowed actions |
| --- | --- | --- | --- |
| **Explore** | Discover candidate edges | Weak (in-sample, flexible) | Structure search, multiple variants, diagnostics, intuition |
| **Confirm** | Pre-register and test the exact claim | Strong (pre-registered, out-of-sample) | Run the sealed protocol only; no peeking, no variant tweaking |

### Crossing the boundary (explore → confirm)

1. Write / finalize the hypothesis note ([[Hypothesis-First-Research]]) with exact signal, scope, metric, cost model, kill criteria.
2. **Seal** the protocol: record the exact config, dataset split, and metric before running.
3. Declare the sealed out-of-sample window ([[Walk-Forward-and-OOS]]).
4. Run **once**. Any protocol change after sealing = new protocol, new confirmation (with the change logged).
5. Record the result and decide: promote / keep exploring / kill.

### Anti-patterns

- Quietly moving the evidence boundary mid-test (e.g., "let me also try the other parameter set")
- Using exploration results as confirmation
- Peeking at the OOS window before sealing
- Multiple unlogged variants in one "confirmation"

## References

- [[Think-Like-A-Quant]]
- [[Hypothesis-First-Research]]
- [[Walk-Forward-and-OOS]]
- [[ATOS-Constitution]] §PROJECT PHILOSOPHY

## Related Notes

- [[Hypothesis-First-Research]]
- [[Walk-Forward-and-OOS]]
- [[Overfitting-and-Multiple-Testing]]
- [[Cost-Aware-Evaluation]]
- [[Quant-Research-to-Production-Loop]]
- [[Playbook-Quant-Daily-Research]]
- [[AI-as-Quant-Research-Assistant]]

## Implementation Notes

- AI assistant prompts must always state phase: `explore` vs `confirm`.
- The backtest harness should record the phase tag on every run (run metadata).

## Future Improvements

- Add a sealed-protocol checklist artifact (hypothesis note + config hash + dataset hash).
- Add verification that the OOS window was not touched during exploration.

## Examples

**Compliant:** Explore 20 FVG variants in-sample → write hypothesis note → seal config + 2025 OOS window → run once → record result.

**Non-compliant:** "Confirmed" a strategy by testing 50 variants and reporting the best one's OOS result.

## AI Summary

Explore = flexible in-sample discovery; Confirm = sealed, pre-registered, one-shot OOS test; never let exploration masquerade as confirmation.

## Open Questions

- Whether phase tags require a separate database field in run metadata (pending database research).