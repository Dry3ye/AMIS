---
title: Edge Taxonomy
purpose: Classify sources of trading edge so ATOS research can label why a strategy might persist.
category: Research
tags:
  - edge
  - quant
  - taxonomy
aliases:
  - Sources of Edge
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Edge Taxonomy

## Purpose

Give researchers a shared vocabulary for *why* returns might exist—before building detectors for order blocks or models.

## Summary

Common edge families (ML4T / quant practice):

| Source | Idea | Persistence pressure |
| --- | --- | --- |
| Risk compensation | Earn return for bearing risk others avoid | Often durable but not “alpha” |
| Liquidity provision | Get paid to provide immediacy | Capacity & adverse selection sensitive |
| Flow predictability | Anticipate mechanical flows | Crowding / decay |
| Informational advantage | Faster/better processed info | Expensive; often retail-infeasible |
| Behavioral / structural inefficiency | Habitual stops, gaps, session patterns | May decay when popularized |
| Market mechanics | Index rebalance, options pinning, rollovers | Calendar-specific |

### ATOS labeling rule

Every [[Hypothesis-First-Research|hypothesis]] must declare **primary edge source**. SMC narratives usually claim **flow/liquidity + structural inefficiency**. That claim must still be tested under [[Cost-Aware-Evaluation]] and [[Walk-Forward-and-OOS]].

### Strategy families (constraints differ)

- Price-based / technical
- Microstructure
- Fundamental / macro
- Market mechanics

ATOS v1 skews price-structure + session mechanics on FX/metals via MT5—still requires edge labels.

## References

- [ML4T — Strategy Research Framework](https://www.ml4trading.io/third-edition/chapters/06_strategy_definition/)
- [[Think-Like-A-Quant]]

## Related Notes

- [[Hypothesis-First-Research]]
- [[Regime-and-Nonstationarity]]
- [[Overfitting-and-Multiple-Testing]]

## Implementation Notes

Put `edge_source:` in hypothesis frontmatter.

## Future Improvements

- Capacity estimates per edge family

## Examples

Liquidity sweep fade → likely “behavioral liquidity / stop clusters” + microstructure.

## AI Summary

Label edge source explicitly; different sources imply different decay, capacity, and test designs.

## Open Questions

- Preferred edge families for ATOS v1 product focus
