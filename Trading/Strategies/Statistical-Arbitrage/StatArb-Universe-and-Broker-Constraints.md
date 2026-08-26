---
title: Stat Arb Universe and Broker Constraints
purpose: Capture universe design and MT5/broker constraints for ATOS pairs trading.
category: Research
tags:
  - universe
  - mt5
  - broker
  - statistical-arbitrage
aliases:
  - StatArb Universe
  - StatArb-Universe-and-Broker-Constraints
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Stat Arb Universe and Broker Constraints

## Purpose

Ground Stat Arb in **tradable reality**. Institutional papers often assume stocks/ETFs with short locate; ATOS local-first MT5 path may differ.

## Summary

### Candidate universe classes (decide in requirements)

| Class | Pros | Cons |
| --- | --- | --- |
| Equity/ETF CFDs | Closer to classic literature | Shorts, dividends, gaps, CFD synthetic pricing |
| FX symbol pairs-of-pairs | Always long/short-able via crosses | Cointegration economically subtler; triangulation |
| Metals / energy CFDs | Liquid | Fewer natural pairs |
| Same-underlying duplicates | Strong cointegration (e.g. twin ETFs) | Tiny residual; costs may exceed edge |

### Hard filters

- Min liquidity / max spread
- Trading hours overlap for both legs
- Margin requirements for dual legs
- Symbol naming canonicalization in adapters
- Corporate actions / contract rolls

### Institutional vs retail gap

Institutions: hard-to-borrow lists, locate, exchange fees, maker-taker, co-lo. Retail MT5: model **what you can actually execute**; do not backtest NYSE locates you do not have.

## References

- [[Requirements-System-Boundary]]
- [[Engine-Research-Execution]]
- [[StatArb-Risk-Execution-Costs]]

## Related Notes

- [[Pairs-Selection-and-Preselection]]
- [[Strategy-Family-Statistical-Arbitrage]]
- [[ADR-004-Strategy-Family-Priority]]

## Implementation Notes

Universe config is versioned; backtests must fail if symbol not in catalog.

## Future Improvements

- Multi-broker universe unification

## Examples

Lab v1 proposal: liquid FX + gold/silver CFD relative-value experiments **or** twin-index CFD pairs—if broker offers both legs with acceptable spread.

## AI Summary

Universe must be broker-true; MT5 constraints change which pairs are viable; never import academic universes blindly.

## Open Questions

- Operator choice: first lab universe class (block promotion until chosen)
