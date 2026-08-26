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

ATOS’s Primary Objective is to **design, document, architect, implement, and maintain a complete AI-powered trading operating system**—an **engineering platform** for professional trading operations—**not** a trading bot.

Precise formulation:

> Build and continuously maintain ATOS as a **documentation-governed, modular, local-first engineering platform** that enables professional trading operations through **deterministic, auditable engines**, while using **AI and RAG only as engineering and knowledge multipliers**—never as the trading decision authority—and delivering a **complete commercial product surface** (not a strategy bot).

## Stated Objective (Source of Truth)

From [[ATOS-Constitution]] §PRIMARY OBJECTIVE:

1. Design, document, architect, implement and maintain a complete AI-powered trading operating system.
2. The objective is **NOT** to create a trading bot.
3. The objective **IS** to create an engineering platform capable of supporting professional trading operations.
4. Everything produced must contribute toward this objective.

§END GOAL expands “complete” into: documentation, architecture, source, tests, prompts, Obsidian knowledge base, database schema, APIs, frontend, backend, AI subsystem, trading/risk/execution/analytics/journal/replay/backtesting engines, plus DevOps, security, user, and developer documentation—with documentation as the single source of truth, designed so a local LLM (e.g. DeepSeek via LM Studio) can implement incrementally without architectural drift.

## Platform vs Bot (Core Negation)

| Trading bot | ATOS engineering platform |
| --- | --- |
| Encodes one (or few) strategies | Hosts many strategies as replaceable modules |
| Script → signal → order | Research → risk → execution → journal → analytics → replay |
| Often opaque / hard to audit | Explainable, testable, evented domain entities with audit trails |
| AI often *is* the trader | AI is architect/engineer/reviewer; trading engine stays deterministic |

**Research conclusion:** Build the *chassis* that professional operations run on, not the discretionary or ML agent that “trades for you.”

Industry framing: institutional platforms are infrastructure (OMS/EMS/PMS, pre-trade risk, connectivity, audit, TCA)—not a single autonomous strategy loop.

## “Operating System” Is Literal

ATOS abstracts broker/market plumbing and provides stable services for:

- Domain trading concepts as entities (ID, state, lifecycle, confidence, events, relationships, history, audit)—not chart drawings
- Deterministic decision/execution paths
- Knowledge retrieval (RAG over Obsidian, code, journals, backtests)
- Human + AI engineering workflows under documentation-first governance

Comparable open designs emphasize **shared deterministic core** + **swappable runtimes/adapters** (NautilusTrader, TradingChassis).

## AI-Powered ≠ AI-Traded

From [[ATOS-Constitution]] §AI SYSTEM:

- AI roles: Architect, Engineer, Researcher, Reviewer, Teacher, Statistician, Doc Writer, Prompt Engineer, Knowledge Curator, Trade Reviewer
- Explicit: “The AI is NOT the trader.”
- Explicit: “The trading engine must remain deterministic.”

LLM nondeterminism belongs in research, documentation, and review—not in the live order hot path. See [[ADR-001-Platform-Not-Bot]], [[ADR-002-AI-Is-Not-The-Trader]], [[ADR-003-Deterministic-Trading-Engine]].

## Process Is Part of the Product

Methodology order (Research → Requirements → Architecture → Design → Documentation → Interfaces → Data Models → Algorithms → Pseudo Code → Tests → Implementation → …) is how the primary objective stays achievable when a local LLM implements incrementally. Without docs-as-SSOT and Obsidian-as-knowledge-graph, architectural consistency collapses.

## Five Non-Negotiable Implications

1. **Completeness over cleverness** — production-grade modules with full documentation standards; no demos or placeholders.
2. **Determinism in money path** — strategy/risk/execution semantics must be testable and replayable; AI stays off that path.
3. **Knowledge continuity** — every research, trade, and feature updates the Obsidian graph; RAG cites sources; no orphan notes.
4. **Replaceability** — hexagonal/clean/DDD-style boundaries so brokers (MT5), UIs (React), APIs (FastAPI), and LLMs (DeepSeek) are swappable.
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
- Letting an LLM place or decide live orders without a deterministic engine + risk gate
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

ATOS Primary Objective = complete AI-assisted **trading OS / engineering platform** for professional ops; explicitly **not** a trading bot; AI assists engineering and knowledge, never owns deterministic money-path decisions; success = full product surface with docs as SSOT and local-LLM-safe incremental implementation.

## Open Questions

- Exact prop-desk vs multi-venue DMA scope for v1 (assumed local-first single-broker MT5 initially—confirm in requirements).
- Which local RAG stack (custom vs engraph-like) becomes the ATOS knowledge index—deferred to AI subsystem research.
- Formal acceptance criteria metrics for “complete” per engine—to be set in Requirements after engine research.
