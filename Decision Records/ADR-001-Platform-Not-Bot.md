---
title: ADR-001 — Platform Not Bot
purpose: Establish the platform as the product, hosting an autonomous bot only as a governed subsystem.
category: Decision Records
tags:
  - adr
  - primary-objective
  - platform-vs-bot
  - invariant
aliases:
  - ADR-001
  - Platform Not Bot
created: 2026-08-05
updated: 2026-08-05
status: accepted
adr_number: 1
---

# ADR-001 — Platform Not Bot

## Purpose

Architecturally freeze the platform as the product while allowing strategy automation only inside AMIS's governed subsystem boundaries.

## Status

**Amended** — 2026-11-06 by [[ADR-008-Autonomous-Bot-Decision-Rights]]. The platform remains the product; an AMIS-managed autonomous bot is now an in-scope hosted subsystem, not a standalone bot that bypasses platform controls.

## Context

[[ATOS-Constitution]] §PRIMARY OBJECTIVE defines AMIS as a broker-independent trading platform that hosts an AMIS-managed autonomous bot. The boundary remains important: a standalone script that bypasses AMIS risk, execution, audit, or operator controls is not the product and cannot count as a release.

Industry practice distinguishes institutional trading **infrastructure** (OMS/EMS/PMS, risk, audit, analytics) from single-purpose strategy automation.

## Decision

1. ATOS product identity is a [[Glossary-Trading-Operating-System|Trading Operating System]] / engineering platform.
2. Strategy logic may exist only as **replaceable modules** hosted by the platform, never as the product itself.
3. A deliverable that is only “signal → order” without documented risk, execution, journal, and audit surfaces is **out of scope** and must be rejected in review.
4. Documentation, architecture, and knowledge-graph updates are first-class deliverables equal to code.
5. Tech stack constraints in [[Requirements-System-Boundary]] serve the platform; they do not authorize bot-shaped shortcuts.

## Consequences

### Positive

- Aligns all work with [[Primary-Objective-ATOS-Constitution]]
- Prevents standalone EA/bot shipping from counting as milestone completion; autonomous capability remains gated by the platform release criteria
- Forces modular boundaries suitable for long-term commercial maintenance

### Negative / costs

- Longer time-to-first-live-trade
- Higher documentation and architecture overhead before automation

### Compliance checks (review gate)

- Does this change strengthen the platform chassis, or only one strategy?
- Are risk, execution, and knowledge updates included or explicitly deferred with a tracked requirement?

## References

- [[ATOS-Constitution]] §PRIMARY OBJECTIVE, §END GOAL, §PROJECT PHILOSOPHY
- [[Primary-Objective-ATOS-Constitution]]
- [[Requirements-System-Boundary]]
- [MRKT — Institutional Trading Platforms](https://ai.mrktedge.ai/what-is-institutional-trading-platform)
- [Nurp — Institutional Quant Trading Platforms Guide](https://nurp.com/wisdom/the-ultimate-guide-to-understanding-institutional-trading-platforms/)

## Related Notes

- [[ADR-002-AI-Is-Not-The-Trader]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Constitution-Knowledge-Hub]]
- [[Architecture-ATOS-Overview]]
- [[Glossary-Trading-Operating-System]]

## Implementation Notes

- PR/review checklist must include ADR-001 compliance.
- Implementation prompts and reviews must reference this ADR and ADR-008; autonomous decisions are allowed only through AMIS-managed interfaces and controls.

## Future Improvements

- Add acceptance rubric scoring platform completeness vs strategy completeness.

## Examples

**Allowed:** Hexagonal port for broker execution + MT5 adapter behind it, with module docs.

**Forbidden as a “done” milestone:** Standalone script that opens MT5 trades from a single indicator with no platform services.

## AI Summary

AMIS is the product platform; an autonomous bot is a hosted subsystem, while standalone bots that bypass platform controls remain out of scope.

## Open Questions

None — decision accepted.
