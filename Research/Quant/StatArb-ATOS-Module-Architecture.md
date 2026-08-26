---
title: StatArb ATOS Module Architecture
purpose: Define the architecture of the P0 Statistical Arbitrage pairs strategy module within the ATOS kernel.
category: Research
tags:
  - strategy
  - statistical-arbitrage
  - architecture
  - module
aliases:
  - StatArb Module Architecture
  - StatArb-ATOS-Module-Architecture
created: 2026-08-05
updated: 2026-08-05
status: active
---

# StatArb ATOS Module Architecture

## Purpose

Define how the P0 Statistical Arbitrage pairs strategy (`strat.statarb.pairs`) is structured as a replaceable module inside the ATOS deterministic kernel ([[ATOS-System-Kernel]]).

## Summary

The Stat Arb module is a **guest** of the platform ([[ADR-001-Platform-Not-Bot]]) — it emits Intents into the [[Core-Step-Pipeline]] and is governed by the same deterministic constraints as every strategy module ([[ADR-003-Deterministic-Trading-Engine]]).

### Module responsibilities

Within the kernel hot path, the module is **pure and deterministic**:

```
(state, market_event, config) → list[Intent]
```

It does **not** touch adapters, risk, or execution — those are platform services ([[Engine-Research-Risk]], [[Engine-Research-Execution]]).

### Packaging

```
strat/statarb/pairs/
├── manifest.yaml          # module identity, version, hypothesis_id(s)
├── signals/
│   ├── cointegration.py   # screening helpers (ADF, Johansen, β estimation)
│   ├── spread.py          # spread construction & z-score
│   └── entry_exit.py      # threshold rules (deterministic)
├── config/
│   └── pairs_default.yaml # universe, thresholds, half-life window, kill rules
├── tests/
│   ├── test_spread.py
│   ├── test_entry_exit.py
│   └── test_golden_pipeline.py
├── docs/
│   └── module.md          # constitution-standard module documentation
└── __init__.py
```

### Interfaces (hexagonal)

| Interface | Input | Output |
| --- | --- | --- |
| `StatArbModule.evaluate` | (state, market_event, config) | `list[Intent]` |
| Intent fields | side, size_policy, stop/target refs, hypothesis_id, rationale | — |

### Determinism constraints

- No wall clock, no LLM, no unordered iteration affecting decisions ([[Glossary-Deterministic-Trading]]).
- β, z-score, half-life computed from event history only — no look-ahead.
- Kill rules (spread explosion, regime exit) are deterministic config, pre-declared ([[Regime-and-Nonstationarity]]).

### Promotion path

Per [[Playbook-Promote-Idea-To-Strategy-Module]]: the module only reaches the kernel after hypothesis confirmation ([[Evidence-Boundary]], [[Walk-Forward-and-OOS]]), cost-aware validation ([[Cost-Aware-Evaluation]]), module documentation, and tests.

## References

- [[ADR-004-Strategy-Family-Priority]]
- [[Strategy-Family-Statistical-Arb]]
- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Glossary-Intent]]

## Related Notes

- [[Strategy-Family-Statistical-Arb]]
- [[Priority-Strategy-Families]]
- [[Knowledge-MOC-Strategy-Families]]
- [[Quant-Research-to-Production-Loop]]
- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[ATOS-System-Kernel]]
- [[Core-Step-Pipeline]]
- [[Engine-Research-Risk]]
- [[Engine-Research-Execution]]

## Implementation Notes

- No implementation until module documentation + requirements meet constitution standards.
- Design the module manifest format to be reusable by P1–P3 families.

## Future Improvements

- Baskets/factor-model Stat Arb modules reusing the same interfaces.
- Capacity analysis and universe expansion ADR.

## Examples

**Compliant flow:** StatArbModule.evaluate emits Intent(side=sell_leg_buy_leg, size_policy=vol_target, hypothesis_id=hyp.statarb.xau_xag.v1) → risk gate → execution plan → adapters.

**Non-compliant:** Module calls MT5 directly or asks AI for entry timing.

## AI Summary

`strat.statarb.pairs` = replaceable deterministic module emitting Intents into the core pipeline; pure, config-driven, kill-rule-aware; platform-not-bot by construction.

## Open Questions

- Module manifest schema versioning (pending module architecture research).