---
title: Think Like a Quant
purpose: Master note on how ATOS and its operators should reason like quantitative traders—process, falsifiability, and platform leverage—not chart storytelling.
category: Trading
tags:
  - quant
  - mindset
  - research
  - moc
aliases:
  - Quant Mindset
  - Thinking Like a Quant
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Think Like a Quant

## Purpose

Encode what “think like a quant” means inside ATOS: a **scientific, process-driven, cost-aware, regime-aware** way of turning market ideas into testable modules on the [[ATOS-System-Kernel]]—never vibe-based automation.

## Summary

A quant does not “feel” entries. A quant:

1. States a **falsifiable hypothesis** with economic/microstructure *why* ([[Hypothesis-First-Research]])
2. Separates **exploration** from **confirmation** ([[Evidence-Boundary]])
3. Measures edge after **costs** ([[Cost-Aware-Evaluation]])
4. Respects **non-stationarity** and regimes ([[Regime-and-Nonstationarity]])
5. Sizes and kills based on **risk math** ([[Position-Sizing-and-Expectancy]], [[Engine-Research-Risk]])
6. Promotes only through the **platform pipeline** ([[Playbook-Promote-Idea-To-Strategy-Module]], [[Runtime-Contexts]])
7. Uses AI as researcher/reviewer—not as trader ([[AI-as-Quant-Research-Assistant]], [[ADR-002-AI-Is-Not-The-Trader]])

> Durable performance depends more on a disciplined adaptive workflow than on model sophistication. The process is the edge.

### Quant vs discretionary vs bot-script

| Mode | Decision basis | ATOS fit |
| --- | --- | --- |
| Discretionary | Human judgment live | Journal + assist; not kernel money path |
| Bot-script | Hardcoded signal → order | Forbidden as product ([[ADR-001-Platform-Not-Bot]]) |
| Quant / systematic | Hypothesis → tested rules → deterministic module | Target mode |

### How the system “thinks” like a quant

The kernel does not have opinions. It **enforces quant discipline**:

- Events and entities instead of drawings ([[Canonical-Event-Model]], [[Market-Structure-as-Domain-Entities]])
- Intents with hypothesis IDs ([[Core-Step-Pipeline]])
- Mandatory risk ([[Engine-Research-Risk]])
- Honest sim/replay ([[Engine-Research-Replay-Backtest]])
- Knowledge capture in Obsidian after every research cycle

SMC/ICT vocabulary (order blocks, FVG, liquidity) is allowed **only** as formal domain entities with detection rules and tests—not as untestable mythology.

## References

- [ML4T — The Process Is Your Edge](https://www.ml4trading.io/third-edition/chapters/01_process_is_edge/)
- [HFT Book — Research-to-production pipeline](https://hftradingbook.com/business/research-to-production)
- [Harvey & van Hemert — Backtesting Protocol](https://people.duke.edu/~charvey/Research/Published_Papers/P138_A_backtesting_protocol.pdf)
- [[Primary-Objective-ATOS-Constitution]]

## Related Notes

- [[Knowledge-MOC-Quant-Mindset]]
- [[Hypothesis-First-Research]]
- [[Edge-Taxonomy]]
- [[Evidence-Boundary]]
- [[Walk-Forward-and-OOS]]
- [[Overfitting-and-Multiple-Testing]]
- [[Quant-Research-to-Production-Loop]]
- [[ATOS-System-Kernel]]
- [[Playbook-Quant-Daily-Research]]

## Implementation Notes

Every strategy module README must answer: hypothesis, failure mode, costs, OOS protocol, kill criteria.

## Future Improvements

- Quant interview checklist for new strategy PRs
- Link journal templates to hypothesis IDs automatically

## Examples

**Quant:** “Bullish FVG fill in discount after H1 BOS continuation has positive expectancy after 0.8× ATR costs on XAUUSD M15, 2019–2024, WFE ≥ 0.5.”

**Not quant:** “Order blocks work; buy the zone.”

## AI Summary

Thinking like a quant = hypothesis, evidence boundary, costs, regimes, risk math, platform promotion; ATOS kernel enforces this; AI assists research only.

## Open Questions

- Default OOS protocol parameters for ATOS v1 research standard
