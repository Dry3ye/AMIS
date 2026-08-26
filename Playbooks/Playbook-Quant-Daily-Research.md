---
title: Playbook — Quant Daily Research
purpose: Repeatable daily playbook for quant research work inside ATOS knowledge + future harness.
category: Playbooks
tags:
  - playbook
  - quant
  - daily
aliases:
  - Daily Quant Research
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Playbook — Quant Daily Research

## Purpose

Give operators and AI a daily loop that compounds knowledge without violating protocols.

## Summary

### Checklist

1. Review open hypotheses (status board)
2. Pick **one** task: new hypothesis / explore trial / confirm run / post-mortem
3. Declare phase: explore or confirm ([[Evidence-Boundary]])
4. If new idea → write [[Hypothesis-First-Research]] note first
5. Run backtest only with versioned cost model ([[Cost-Aware-Evaluation]])
6. Log trial count and results in Obsidian
7. Update related entity notes if detectors learned something
8. If live/paper trades yesterday → journal + optional AI trade review ([[AI-as-Quant-Research-Assistant]])
9. End with: kill, keep exploring, or schedule confirmation

### Anti-patterns

- Tweaking after OOS peek
- Multiple unlogged ideas in one session
- Skipping cost model
- Asking AI to “find a profitable strategy” without hypothesis

## References

- [[Think-Like-A-Quant]]
- [[Quant-Research-to-Production-Loop]]

## Related Notes

- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Walk-Forward-and-OOS]]
- [[Regime-and-Nonstationarity]]

## Implementation Notes

Use Daily Notes folder once enabled; link to hypothesis IDs.

## Future Improvements

- Cron-friendly checklist for local agents

## Examples

Monday: draft OB+FVG hypothesis. Tuesday–Wednesday: explore on DEV. Thursday: sealed OOS. Friday: decide promote/kill.

## AI Summary

Daily quant playbook: one focus, phase-tagged, hypothesis-first, costed tests, knowledge updated, no OOS cheating.

## Open Questions

None.
