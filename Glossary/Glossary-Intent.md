---
title: Glossary — Intent
purpose: Define strategy Intent as distinct from venue Order in ATOS.
category: Glossary
tags:
  - glossary
  - intent
  - kernel
aliases:
  - Intent
  - Order Intent
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Glossary — Intent

## Purpose

Clarify language used in [[Core-Step-Pipeline]].

## Summary

An **Intent** is a strategy module’s desired trade action (direction, size policy, stops/targets, hypothesis_id, rationale) **before** risk admission and execution planning. An **Order** is a venue-facing artifact after risk and execution control.

## References

- [[Core-Step-Pipeline]]
- [[ATOS-System-Kernel]]

## Related Notes

- [[Engine-Research-Risk]]
- [[Engine-Research-Execution]]
- [[Think-Like-A-Quant]]

## Implementation Notes

Intents carry explainability metadata for journals and AI trade review.

## Future Improvements

- Intent schema ADR

## Examples

`Intent(side=buy, qty_rule=risk_1pct, stop=ob_low, hypothesis_id=hyp.fvg.v2)`

## AI Summary

Intent = strategy desire with metadata; Order = post-risk venue command.

## Open Questions

None.
