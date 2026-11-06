---
title: ADR-002 — AI Is Not The Trader
purpose: Freeze the invariant that AI/LLM systems assist engineering and knowledge but never own live trading decisions.
category: Decision Records
tags:
  - adr
  - ai
  - invariant
  - risk
aliases:
  - ADR-002
  - AI Is Not The Trader
created: 2026-08-05
updated: 2026-08-05
status: superseded
adr_number: 2
---

# ADR-002 — AI Is Not The Trader

## Purpose

Freeze the constitution’s AI role boundary so no design places an LLM on the money path as decision authority.

## Status

**Superseded** — 2026-11-06 by [[ADR-008-Autonomous-Bot-Decision-Rights]]. This document records the historical research-assistant-only boundary; ADR-008 is authoritative for current decisions.

## Context

[[ATOS-Constitution]] §AI SYSTEM states: the AI is **not** the trader. Allowed roles include Architect, Engineer, Researcher, Reviewer, Teacher, Statistician, Documentation Writer, Prompt Engineer, Knowledge Curator, and Trade Reviewer. The trading engine must remain deterministic ([[ADR-003-Deterministic-Trading-Engine]]).

LLMs are stochastic; institutional money paths require reproducible, auditable, testable decisions. Mixing LLM sampling into order intent generation breaks replay, backtest parity, and explainability.

## Decision

1. AI/LLM components **may**: research, design, document, review, explain, curate knowledge, propose hypotheses, and post-trade review narratives.
2. AI/LLM components **must not**: emit authoritative live order intents, bypass risk gates, size positions for live execution, or act as the sole source of entry/exit truth.
3. Any AI suggestion that could affect trading must be converted into **deterministic, versioned rules or configurations** by a human (or explicit approved promotion workflow) before it can affect the money path.
4. RAG must cite sources; architecture answers must not be hallucinated ([[ATOS-Constitution]] §RAG).
5. Local-first AI (e.g. DeepSeek via LM Studio) is the default assist plane; swapping models must not change trading-engine semantics.

## Consequences

### Positive

- Preserves auditability and [[Glossary-Deterministic-Trading]]
- Keeps AI as force-multiplier for the engineering platform ([[ADR-001-Platform-Not-Bot]])
- Matches institutional separation of research tooling vs execution authority

### Negative / costs

- No “fully autonomous AI trader” product story
- Requires promotion workflow from research insight → coded/configured rule

### Compliance checks (review gate)

- Can this AI output directly submit or modify live orders? If yes → reject.
- Is there a deterministic artifact (code, config, policy) between AI and execution?

## References

- [[ATOS-Constitution]] §AI SYSTEM, §RAG, §PRIMARY OBJECTIVE
- [[Primary-Objective-ATOS-Constitution]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [NautilusTrader — Why It Exists](https://nautilustrader.io/blog/why-nautilustrader-exists/)

## Related Notes

- [[ADR-001-Platform-Not-Bot]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Engine-Research-Risk]]
- [[Requirements-System-Boundary]]
- [[Constitution-Knowledge-Hub]]

## Implementation Notes

- AI subsystem APIs must not expose `place_order` without an intermediate deterministic engine + risk gate.
- Trade Reviewer prompts operate on completed trades and journals only.

## Future Improvements

- Define formal “insight promotion” workflow (research note → ADR/config → tests → enablement).

## Examples

**Allowed:** LLM drafts a risk-limit policy doc; engineer encodes limits in versioned config; risk engine enforces.

**Forbidden:** Chat session calls broker `order_send` based on model completion.

## AI Summary

AI assists engineering and knowledge; never owns live trading authority; insights must become deterministic artifacts before affecting money path.

## Open Questions

None — decision accepted.
