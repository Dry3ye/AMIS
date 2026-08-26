---
title: Glossary — Trading Operating System
purpose: Define Trading Operating System as used by ATOS Primary Objective.
category: Glossary
tags:
  - glossary
  - trading-os
  - platform
aliases:
  - Trading Operating System
  - Trading OS
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Glossary — Trading Operating System

## Purpose

Canonical definition of “Trading Operating System” for ATOS.

## Summary

A **Trading Operating System (Trading OS)** is an engineering platform that provides stable, modular services for professional trading operations—domain entities, risk, execution, analytics, journaling, replay, and backtesting—analogous to how a computer OS abstracts hardware. It is **not** a single trading strategy or bot.

## References

- [[Primary-Objective-ATOS-Constitution]]
- [[ATOS-Constitution]]

## Related Notes

- [[Glossary-Deterministic-Trading]]
- [[ADR-001-Platform-Not-Bot]]
- [[Architecture-ATOS-Overview]]

## Implementation Notes

Use this term in docs instead of “bot” or “EA” when referring to ATOS as a product.

## Future Improvements

- Cross-link OMS/EMS/PMS glossary entries when written.

## Examples

ATOS is a Trading OS. An MT5 Expert Advisor that only implements RSI crossover is a bot, not a Trading OS.

## AI Summary

Trading OS = platform/chassis for professional trading ops; not a strategy bot.

## Open Questions

None.
