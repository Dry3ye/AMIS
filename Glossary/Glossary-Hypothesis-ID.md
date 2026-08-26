---
title: Glossary — Hypothesis ID
purpose: Define hypothesis_id as the linkage between research notes and live/backtest intents.
category: Glossary
tags:
  - glossary
  - hypothesis
aliases:
  - hypothesis_id
created: 2026-08-05
updated: 2026-08-05
status: active
---

# Glossary — Hypothesis ID

## Purpose

Standardize identifiers that connect Obsidian research to kernel intents and analytics.

## Summary

A **hypothesis_id** is a stable string (e.g. `hyp.xau.fvg_discount.v1`) referencing a [[Hypothesis-First-Research]] note. Every intent and backtest run should carry it so expectancy and journals attribute performance correctly.

## References

- [[Hypothesis-First-Research]]
- [[Think-Like-A-Quant]]
- [[Expectancy-Sharpe-and-Metrics]]

## Related Notes

- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[Core-Step-Pipeline]]
- [[Glossary-Intent]]

## Implementation Notes

Changing logic meaningfully ⇒ new version suffix (`v2`), do not silently mutate `v1` meaning.

## Future Improvements

- Registry note listing all hypothesis IDs

## Examples

`hyp.structure.choch_fvg.xau.m15.v1`

## AI Summary

hypothesis_id links research claims to intents, runs, and metrics; version on material change.

## Open Questions

None.
