---
title: Structure Break Events — BOS and CHoCH
purpose: Define Break of Structure and Change of Character as canonical events for trend state machines.
category: Trading
tags:
  - bos
  - choch
  - market-structure
aliases:
  - BOS
  - CHoCH
  - Structure Break
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Structure Break Events — BOS and CHoCH

## Purpose

Provide a deterministic market-structure state machine inputs: BOS (continuation) and CHoCH (potential reversal), as events—not chart labels.

## Summary

### Working definitions (to lock with fixtures)

- Track swing highs/lows on a timeframe
- **BOS**: break in the direction of the prevailing structure (e.g. higher high in uptrend)
- **CHoCH / MSS**: break against prevailing structure suggesting character change

Exact candle-close vs wick-break rules are config + tests.

### State machine sketch

`bearish_structure` --CHoCH--> `transition` --BOS--> `bullish_structure`

Strategies may require CHoCH then wait for continuation BOS + FVG ([[Fair-Value-Gap-Domain-Entity]]).

### Events

`StructureSwingConfirmed`, `BreakOfStructure`, `ChangeOfCharacter`, `StructureBiasUpdated`

## References

- [[Market-Structure-as-Domain-Entities]]
- ICT/SMC public structure vocabulary

## Related Notes

- [[Liquidity-Domain-Entity]]
- [[Order-Block-Domain-Entity]]
- [[Core-Step-Pipeline]]
- [[Think-Like-A-Quant]]

## Implementation Notes

Bias in Cache: `structure_bias: long|short|neutral` updated only via events.

## Future Improvements

- Multi-timeframe bias stack entity

## Examples

H1 CHoCH bullish + M15 BOS + open bullish FVG → candidate intent under hypothesis `hyp.structure.cont.v1`.

## AI Summary

BOS/CHoCH are events driving a structure bias state machine; precise break rules must be fixture-tested.

## Open Questions

- Close-only breaks vs wick breaks for ATOS default
