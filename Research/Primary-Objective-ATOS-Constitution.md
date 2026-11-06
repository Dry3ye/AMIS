---
title: Primary Objective Research — ATOS Constitution
purpose: Deep research synthesis of ATOS Primary Objective; defines success criteria, non-goals, and industry mapping for all subsequent work.
category: Research
tags:
  - research
  - primary-objective
  - constitution
  - platform-vs-bot
  - determinism
aliases:
  - ATOS Primary Objective
  - Primary Objective Research
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Primary Objective Research — ATOS Constitution

## Purpose

Preserve a citable, linked research record of what ATOS’s Primary Objective means, what it forbids, and how industry practice validates the constitution’s framing—so every later requirement, ADR, and module can be checked against a single interpretation.

## Summary

AMIS’s Primary Objective is to **design, document, architect, implement, and maintain a complete AI-powered trading operating system**—a broker-independent platform that includes an AMIS-managed autonomous bot as a governed subsystem.

Precise formulation:

> Build and continuously maintain AMIS as a **documentation-governed, modular, broker-independent trading platform** with an autonomous bot that makes bounded trading decisions when armed. AMIS retains validation, hard-risk, execution, reconciliation, audit, and operator authority; recorded decisions preserve deterministic replay.

## Stated Objective (Source of Truth)

From [[ATOS-Constitution]] §PRIMARY OBJECTIVE:

1. Design, document, architect, implement and maintain a complete AI-powered trading operating system.
2. AMIS includes an AMIS-managed autonomous bot, not a standalone script that bypasses platform controls.
3. The platform provides broker-independent research, risk, execution, audit, replay, and operator controls for professional trading operations.
4. The bot may make autonomous decisions when armed; AMIS owns validation, hard risk, order execution, and reconciliation under [[ADR-008-Autonomous-Bot-Decision-Rights]].

§END GOAL expands “complete” into: documentation, architecture, source, tests, prompts, Obsidian knowledge base, database schema, APIs, frontend, backend, AI subsystem, trading/risk/execution/analytics/journal/replay/backtesting engines, plus DevOps, security, user, and developer documentation—with documentation as the single source of truth, and an autonomous bot implemented incrementally without architectural drift.

## Platform vs Bot (Core Negation)

| Trading bot | ATOS engineering platform |
| --- | --- |
| Encodes one (or few) strategies | Hosts many strategies as replaceable modules |
| Script → signal → order | Research → risk → execution → journal → analytics → replay |
| Often opaque / hard to audit | AMIS-owned state, typed decisions, deterministic risk/execution, and audit trails |
| AI directly controls broker | Bot decides; AMIS validates, sizes, executes, and reconciles |

**Research conclusion:** Build the platform chassis and the autonomous bot as a governed subsystem. The bot never bypasses AMIS risk, execution, and operator controls.

Industry framing: institutional platforms are infrastructure (OMS/EMS/PMS, pre-trade risk, connectivity, audit, TCA) that can host autonomous strategies behind controlled interfaces.

## “Operating System” Is Literal

ATOS abstracts broker/market plumbing and provides stable services for:

- Domain trading concepts as entities (ID, state, lifecycle, confidence, events, relationships, history, audit)—not chart drawings
- Deterministic decision/execution paths
- Knowledge retrieval (RAG over Obsidian, code, journals, backtests)
- Human + AI engineering workflows under documentation-first governance

Comparable open designs emphasize **shared deterministic core** + **swappable runtimes/adapters** (NautilusTrader, TradingChassis).

## Autonomous Bot and Deterministic Execution

The bot is a stochastic decision subsystem outside the deterministic kernel. It may make entry/hold/exit decisions when the operator arms it. AMIS validates the decision, enforces hard controls, and owns order state. Replay uses recorded decisions rather than fresh inference. See [[ADR-008-Autonomous-Bot-Decision-Rights]] and [[ADR-003-Deterministic-Trading-Engine]].

## Process Is Part of the Product

Methodology order (Research → Requirements → Architecture → Design → Documentation → Interfaces → Data Models → Algorithms → Pseudo Code → Tests → Implementation → …) keeps the phased implementation reviewable. The accepted ADRs and docs remain the source of truth across model and provider changes.

## Five Non-Negotiable Implications

1. **Completeness over cleverness** — production-grade modules with full documentation standards; no demos or placeholders.
2. **Deterministic controls in money path** — the bot may decide; AMIS risk/execution semantics remain testable, versioned, and replayable from recorded decisions.
3. **Knowledge continuity** — every research, trade, and feature updates the Obsidian graph; RAG cites sources; no orphan notes.
4. **Replaceability** — typed hexagonal boundaries keep data providers, brokers, UIs, APIs, and model providers swappable.
5. **Local/privacy-first commercial product** — long-lived institutional software, not a chat experiment.

## Industry Mapping to ATOS Engines

| Institutional concern | Typical system | ATOS analogue |
| --- | --- | --- |
| Order lifecycle / policy | OMS | Trading engine + domain entities + state machines |
| Venue connectivity / algos | EMS | [[Engine-Research-Execution]] + broker adapters (MT5) |
| Positions / P&L | PMS | Analytics + journal |
| Pre-trade limits | Risk engine | [[Engine-Research-Risk]] |
| Research vs live parity | Shared kernel / replay | [[Engine-Research-Replay-Backtest]] |
| Post-trade improvement | TCA / journals | Journal + analytics + knowledge notes |
| Governance / audit | Compliance archives | Audit trails, Decision Records, explainable decisions |

ATOS targets **local-first / prop-desk scale**, but the *objective category* is institutional platform engineering.

## Philosophical Constraints

From [[ATOS-Constitution]] §PROJECT PHILOSOPHY:

- Documentation / Architecture / Knowledge / Engineering **before** Automation
- Deterministic Trading, Explainable Decisions, Modular Design
- Local First, Privacy First
- No undocumented code; no feature before documentation; one responsibility per module; testable algorithms; replaceable components

**Research conclusion:** Speed-to-live-trade is intentionally subordinated. Shipping a working signal bot early would *fail* the primary objective even if it made money.

## Failure Modes Against the Objective

- Implementing strategy scripts before architecture/docs
- Letting an LLM place orders directly or bypass AMIS's deterministic engine and risk gate
- Orphan knowledge / undocumented modules
- Incomplete vertical slices that skip risk, journal, replay, or tests
- Cloud-dependent designs that violate Local/Privacy First without an explicit ADR

## Workspace Context (as of research date)

AMIS at charter stage: constitution + Obsidian config. Correct next phase per methodology: research and requirements (this note, ADRs, engine research)—not implementation of strategies.

## References

### Primary (internal)

- [[ATOS-Constitution]] — §PRIMARY OBJECTIVE, §PROJECT PHILOSOPHY, §AI SYSTEM, §TRADING ENGINE, §RAG, §END GOAL

### Industry — institutional platforms

- [MRKT: Institutional Trading Platforms — Architecture & TCO](https://ai.mrktedge.ai/what-is-institutional-trading-platform)
- [Nurp: Institutional Quant Trading Platforms Guide](https://nurp.com/wisdom/the-ultimate-guide-to-understanding-institutional-trading-platforms/)
- [XBTFX: What Is an Institutional Trading Platform?](https://xbtfx.com/blog/what-is-an-institutional-trading-platform/)

### Industry — deterministic engines & parity

- [NautilusTrader — Why It Exists](https://nautilustrader.io/blog/why-nautilustrader-exists/)
- [TradingChassis Core](https://github.com/TradingChassis/core)
- [HFT Book — Low-Latency Stack](https://hftradingbook.com/systems/low-latency-stack)
- [Engineering an Institutional HFT System](https://rueishi.dev/posts/engineering-an-institutional-hft-system/)

### Industry — local knowledge / RAG

- [engraph — Local knowledge graph for Obsidian](https://github.com/devwhodevs/engraph)
- [KnowledgeForge](https://github.com/invidtiv/knowledgeforge)
- [OpenAlice — Local trading workspace for agents](https://github.com/traderalice/openalice)

## Related Notes

- [[ATOS-Constitution]]
- [[Constitution-Knowledge-Hub]]
- [[Knowledge-MOC-Home]]
- [[Knowledge-MOC-System-Kernel]]
- [[Knowledge-MOC-Quant-Mindset]]
- [[ATOS-System-Kernel]]
- [[Think-Like-A-Quant]]
- [[ADR-001-Platform-Not-Bot]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Engine-Research-Risk]]
- [[Engine-Research-Execution]]
- [[Engine-Research-Replay-Backtest]]
- [[Engine-Research-Index]]
- [[Glossary-Trading-Operating-System]]
- [[Glossary-Deterministic-Trading]]
- [[Requirements-System-Boundary]]
- [[Architecture-ATOS-Overview]]

## Implementation Notes

- Treat this note as the interpretive SSOT for “Primary Objective” when drafting requirements and ADRs.
- Any feature proposal must answer: “How does this contribute to the engineering platform (not a bot)?”
- Link new research notes back here when they refine objective scope.

## Future Improvements

- Add requirements traceability matrix (objective → ADRs → engines → modules).
- Produce Obsidian MOC (Map of Content) for ATOS charter phase.
- Expand glossary as domain entities are formalized.

## Examples

**Contributes to objective:** Documented risk-gate interface with reject reason codes, unit tests, and Obsidian module doc before code.

**Violates objective:** “Quick MT5 Expert Advisor that buys when RSI < 30” with no risk engine, no docs, LLM deciding live size.

## AI Summary

AMIS Primary Objective = a broker-independent **trading OS with an AMIS-managed autonomous bot**. The bot makes bounded research and entry/exit decisions when armed; AMIS retains order, risk, execution, reconciliation, and operator authority. The kernel is deterministic when fed recorded decisions; live release remains gated.

## Open Questions

- Exact prop-desk vs multi-venue DMA scope for v1 (assumed local-first single-broker MT5 initially—confirm in requirements).
- Which local RAG stack (custom vs engraph-like) becomes the ATOS knowledge index—deferred to AI subsystem research.
- Formal acceptance criteria metrics for “complete” per engine—to be set in Requirements after engine research.
