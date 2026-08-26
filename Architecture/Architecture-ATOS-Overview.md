---
title: Architecture — ATOS Overview
purpose: High-level architecture overview aligned to Primary Objective and frozen ADRs; no implementation yet.
category: Architecture
tags:
  - architecture
  - overview
  - platform
aliases:
  - ATOS Architecture Overview
created: 2026-08-05
updated: 2026-08-05
status: draft
---

# Architecture — ATOS Overview

## Purpose

Sketch the logical architecture implied by [[Primary-Objective-ATOS-Constitution]] and the invariant ADRs, before detailed design.

## Summary

ATOS is a modular engineering platform. Money-path engines (trading domain, risk, execution) are deterministic and AI-free. AI and RAG sit in the knowledge/engineering plane. Broker I/O is behind adapters (MT5 first). Backtest and replay share the same core semantics as live.

```mermaid
flowchart LR
  subgraph knowledge [Knowledge and Engineering Plane]
    Obsidian[Obsidian KG]
    RAG[RAG]
    LLM[Local LLM]
    Docs[Docs SSOT]
  end

  subgraph core [Deterministic Core]
    Domain[Trading Domain Entities]
    Risk[Risk Engine]
    ExecCtrl[Execution Control]
  end

  subgraph runtime [Runtimes]
    Live[Live Runtime]
    Backtest[Backtest Runtime]
    Replay[Replay Runtime]
  end

  subgraph adapters [Adapters]
    MT5[MT5 Adapter]
    Sim[Simulated Exchange]
  end

  LLM --> Docs
  RAG --> Obsidian
  Docs --> Domain
  Domain --> Risk
  Risk --> ExecCtrl
  Live --> ExecCtrl
  Backtest --> ExecCtrl
  Replay --> ExecCtrl
  ExecCtrl --> MT5
  ExecCtrl --> Sim
```

## References

- [[Primary-Objective-ATOS-Constitution]]
- [[ADR-001-Platform-Not-Bot]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Requirements-System-Boundary]]

## Related Notes

- [[ATOS-Constitution]]
- [[Constitution-Knowledge-Hub]]
- [[Knowledge-MOC-Home]]
- [[Knowledge-MOC-System-Kernel]]
- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Runtime-Contexts]]
- [[Think-Like-A-Quant]]
- [[Knowledge-MOC-Quant-Mindset]]
- [[Engine-Research-Risk]]
- [[Engine-Research-Execution]]
- [[Engine-Research-Replay-Backtest]]
- [[Engine-Research-Index]]
- [[Glossary-Trading-Operating-System]]
- [[Glossary-Deterministic-Trading]]
- [[Requirements-System-Boundary]]

## Implementation Notes

Do not implement modules until Requirements and per-engine research docs meet constitution documentation standards.

## Future Improvements

- Hexagonal port/adapter inventory
- Event schema ADR
- Database schema research note

## Examples

N/A at charter stage.

## AI Summary

Logical split: knowledge/AI plane vs deterministic money-path core vs runtimes vs broker/sim adapters.

## Open Questions

- Message bus technology for local-first deployment
- Persistence technology for event log / audit trail
