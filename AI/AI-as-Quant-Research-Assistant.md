---
title: AI as Quant Research Assistant
purpose: Define how local LLMs help ATOS think like a quant without becoming the trader.
category: AI
tags:
  - ai
  - quant
  - rag
  - deepseek
aliases:
  - AI Quant Assistant
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# AI as Quant Research Assistant

## Purpose

Operationalize [[ADR-002-AI-Is-Not-The-Trader]] for quant workflows: DeepSeek/LM Studio (+ RAG over Obsidian) as researcher, critic, and documenter.

## Summary

### Allowed AI jobs

| Role | Examples |
| --- | --- |
| Researcher | Summarize papers; draft hypotheses; find related notes |
| Critic | Attack overfitting; demand cost assumptions; spot look-ahead |
| Teacher | Explain metrics, regimes, entity definitions |
| Writer | Module docs, ADRs, journal narratives **after** facts exist |
| Reviewer | PR review against constitution + ADRs |
| Trade reviewer | Post-trade explanation from event log + journal |

### Forbidden

- Live order authority
- Skipping risk
- Inventing architecture without citations ([[ATOS-Constitution]] §RAG)
- Quietly moving evidence boundary

### Prompt discipline

Always state phase: `explore` vs `confirm` ([[Evidence-Boundary]]). Always retrieve: kernel notes, ADRs, hypothesis note, cost model.

### Making the *system* more quant

AI improves **knowledge density and review quality**; the [[ATOS-System-Kernel]] + research protocols make the *machine* quant. Do not confuse fluent chat with edge.

## References

- [[ADR-002-AI-Is-Not-The-Trader]]
- [[Think-Like-A-Quant]]
- [[Primary-Objective-ATOS-Constitution]]

## Related Notes

- [[Hypothesis-First-Research]]
- [[Overfitting-and-Multiple-Testing]]
- [[Playbook-Quant-Daily-Research]]
- [[Quant-Research-to-Production-Loop]]

## Implementation Notes

Prompt library entries should link here. RAG sources: Research/, Architecture/Kernel/, Decision Records/, Trading/.

## Future Improvements

- Dedicated critic prompt: “Red team this backtest claim”

## Examples

AI drafts three falsifiable FVG hypotheses from [[Fair-Value-Gap-Domain-Entity]]; human picks one; backtest harness confirms/falsifies.

## AI Summary

Local LLM is quant staff (research/critique/docs), never trader; RAG + phase tags keep it honest; kernel stays deterministic.

## Open Questions

- Default critic checklist prompt ID in Prompt Library
