---
title: Knowledge MOC — System Kernel
purpose: Map of Content for the deterministic ATOS system kernel, its pipeline, runtimes, and related research.
category: Architecture
tags:
  - moc
  - kernel
  - knowledge-graph
aliases:
  - System Kernel MOC
  - Knowledge-MOC-System-Kernel
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Knowledge MOC — System Kernel

## Purpose

Provide navigation for everything related to the ATOS deterministic system kernel: its architecture, pipeline, runtimes, and the engine research that governs its implementation.

## Summary

### Start here

| Goal | Open |
| --- | --- |
| Kernel architecture | [[ATOS-System-Kernel]] |
| Deterministic pipeline | [[Core-Step-Pipeline]] |
| Runtime modes | [[Runtime-Contexts]] |
| Quant mindset | [[Knowledge-MOC-Quant-Mindset]] |
| Engine research index | [[Engine-Research-Index]] |

### Kernel fundamentals

- [[ATOS-System-Kernel]] — the deterministic engine of engines
- [[Core-Step-Pipeline]] — data → domain → strategy → intent → risk → execution
- [[Runtime-Contexts]] — Live / Backtest / Replay parity
- [[Glossary-Deterministic-Trading]] — same inputs → same outputs
- [[Glossary-Intent]] — strategy desire vs venue order

### Engine research

- [[Engine-Research-Risk]] — risk admission and limits
- [[Engine-Research-Execution]] — order planning and adapter boundary
- [[Engine-Research-Replay-Backtest]] — parity and event storage

## References

- [[ATOS-System-Kernel]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Architecture-ATOS-Overview]]

## Related Notes

- [[Knowledge-MOC-Home]]
- [[Knowledge-MOC-Quant-Mindset]]
- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Runtime-Contexts]]
- [[Engine-Research-Index]]
- [[Think-Like-A-Quant]]

## Implementation Notes

- RAG systems should route kernel-related queries to this MOC.
- Link any new kernel or engine research notes here.

## Future Improvements

- Add diagrams of the kernel event flow.
- Add kernel implementation status tracker.

## Examples

New kernel session: open this MOC → Core-Step-Pipeline → Engine-Research-* as needed.

## AI Summary

System Kernel MOC routes to kernel architecture, pipeline, runtimes, determinism glossary, and engine research.

## Open Questions

- None.