---
title: Playbook — Promote Idea to Strategy Module
purpose: Gatekeeping playbook from research hypothesis to a loadable ATOS strategy module.
category: Playbooks
tags:
  - playbook
  - promotion
  - strategy-module
aliases:
  - Strategy Promotion
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Playbook — Promote Idea to Strategy Module

## Purpose

Ensure only quant-grade ideas become kernel strategy modules—aligning with platform-not-bot and determinism ADRs.

## Summary

### Promotion gates (all must pass)

1. Hypothesis note complete + edge labeled
2. Confirmation phase evidence recorded ([[Evidence-Boundary]], [[Walk-Forward-and-OOS]])
3. Net-positive (or strategically justified) after costs
4. Failure modes + kill criteria written
5. Module documentation per constitution standards
6. Unit tests for detectors/signals + golden core-step fixtures
7. Risk limits proposed and encoded
8. ADR-001/002/003 compliance review
9. Paper/demo period plan before meaningful capital

### Outputs

- Strategy package with `hypothesis_id`
- Obsidian module doc + links
- Config for risk + costs
- Status: `promoted` on hypothesis note

## References

- [[ADR-001-Platform-Not-Bot]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[ADR-003-Deterministic-Trading-Engine]]
- [[Core-Step-Pipeline]]

## Related Notes

- [[Playbook-Quant-Daily-Research]]
- [[ATOS-System-Kernel]]
- [[Think-Like-A-Quant]]

## Implementation Notes

No direct MT5 EA promotion path. Module must run under Backtest and Live runtimes.

## Future Improvements

- Automated CI checklist

## Examples

Reject: “EA exported from chart template.” Accept: package with tests, docs, WF report, risk YAML.

## AI Summary

Promotion is a multi-gate process from confirmed hypothesis to documented, tested, risk-bounded strategy module on the kernel.

## Open Questions

- Minimum paper-trading duration before live
