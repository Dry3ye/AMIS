---
title: Engine Research — Risk
purpose: Deep research synthesis for the ATOS deterministic risk engine: admission gate, limit types, reason codes, and parity.
category: Research
tags:
  - research
  - engine
  - risk
  - determinism
aliases:
  - Engine-Research-Risk
  - Risk Engine Research
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Engine Research — Risk

## Purpose

Preserve citable, linked research guiding the implementation of the ATOS **risk engine** — the deterministic gate between strategy Intent and execution planning.

## Summary

The risk engine is a pure, deterministic admission function on the money path:

```
(domain_state, intent, limits, config) → Admit | Reject(reason_code)
```

It is **inside** the deterministic core ([[ATOS-System-Kernel]]), shared identically by Live, Backtest, and Replay ([[Runtime-Contexts]]). It must never call an LLM or read a wall clock ([[ADR-003-Deterministic-Trading-Engine]], [[ADR-002-AI-Is-Not-The-Trader]]).

## Research Findings

### 1. Institutional risk layers

Institutional practice separates risk into three layers, each with different authority:

| Layer | Example checks | ATOS analogue |
| --- | --- | --- |
| **Instrument / pre-trade limits** | Max position per symbol, max leverage, trading hours, allowed-instruments list | Risk engine admission on Intent |
| **Portfolio / aggregate limits** | Max gross/net exposure, max daily loss, max drawdown, correlation concentration | Risk engine aggregate state checks |
| **Post-trade / monitoring** | Breach detection, margin adequacy, kill-switch | Risk engine + external monitoring hooks |

ATOS v1 should implement pre-trade and aggregate checks deterministically; post-trade monitoring is a follow-on concern.

### 2. Determinism requirements

- Risk decisions must be **pure functions** of (state, intent, limits, config).
- Rejections must carry **stable reason codes** (e.g., `risk.leverage_max_exceeded.v1`) — see [[Glossary-Deterministic-Trading]].
- Limits live in **versioned, human-readable config** (P0: YAML/JSON), not hidden in code.
- Same config + state → same admit/reject across all runtimes ([[Runtime-Contexts]]).

### 3. Sizing policy as risk input

Sizing is not a strategy concern alone. The Intent carries a *sizing policy* (e.g., `risk_1pct`, `vol_target_20`); the risk engine validates and enforces it against portfolio limits. See [[Glossary-Intent]] and [[Position-Sizing-and-Expectancy]].

### 4. Reason codes and audit

Every admit/reject event must be persisted to the audit trail with:

- event id / hypothesis_id / intent id
- rule id and reason code
- state snapshot reference
- configuration version

This powers explainability, journaling, and post-trade review ([[AI-as-Quant-Research-Assistant]]).

## Design Guidance

- Implement risk rules as a **registry of pure rule functions** keyed by stable rule ID.
- Rules compose: instrument rules → portfolio rules → final admit/reject.
- Provide a **dry-run** mode for research (evaluate intents without executing).
- Ship with a default conservative limits config; never ship with "unlimited" defaults.

## References

- [[ATOS-Constitution]] §TRADING ENGINE, §PROJECT PHILOSOPHY
- [[ADR-003-Deterministic-Trading-Engine]]
- [[ADR-002-AI-Is-Not-The-Trader]]
- [[Core-Step-Pipeline]]
- [[Glossary-Deterministic-Trading]]

## Related Notes

- [[Engine-Research-Index]]
- [[Engine-Research-Execution]]
- [[Engine-Research-Replay-Backtest]]
- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Position-Sizing-and-Expectancy]]
- [[Glossary-Intent]]
- [[Glossary-Deterministic-Trading]]

## Implementation Notes

- No risk code until Requirements + module documentation meet constitution standards.
- Prefer a `RiskEngine` interface: `admit(state, intent, limits) -> RiskDecision`.
- Keep risk rules in the same single-writer processing loop as the pipeline.

## Future Improvements

- ADR for risk limit schema and rule registry.
- Research note on drawdown-based kill-switches.
- Post-trade breach monitoring design.

## Examples

**Compliant decision:** `Reject(code=risk.leverage_max_exceeded.v1, rule=leverage_max, hit=85.0/limit=50.0)`

**Non-compliant:** LLM asked to "check if we should trade this" before a live order.

## AI Summary

Risk engine = deterministic admission gate (pure function of state/intent/limits/config) with stable reason codes, versioned config, audit events, and live/backtest/replay parity.

## Open Questions

- Default limit set for v1 (account leverage, per-symbol caps, daily loss) — to be defined in Risk Requirements.