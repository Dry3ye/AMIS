---
title: Stat Arb Hypothesis Template
purpose: Standard hypothesis note template for ATOS pairs/stat-arb research.
category: Research
tags:
  - hypothesis
  - template
  - statistical-arbitrage
aliases:
  - StatArb Hypothesis
  - StatArb-Hypothesis-Template
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Stat Arb Hypothesis Template

## Purpose

Specialize [[Hypothesis-First-Research]] for P0 pairs modules so every experiment is comparable.

## Summary

Copy into a new note `hyp.statarb.<name>.vN`:

```yaml
hypothesis_id: hyp.statarb.example.v1
family: statistical_arbitrage
edge_source: relative_value_cointegration
universe: <ref>
preselection: <ssd|corr|sector|...>
coint_method: engle_granger|johansen|both
hedge_ratio: ols_static|rolling|kalman
spread: log|raw
z_enter: 
z_exit: 
z_stop: 
half_life_min_days: 
half_life_max_days: 
formation_days: 
trading_days: 
cost_model_id: 
sizing: residual_vol_target
failure_modes:
  - cointegration_break
  - cost_gt_edge
  - regime_volatility_spike
invalidation:
  - rolling_adf_fail
  - net_expectancy_oos_le_0
status: draft|testing|falsified|promoted|retired
```

### Narrative sections required

Why economically related; why residual should revert; when it breaks; cost assumptions; WF protocol.

## References

- [[Hypothesis-First-Research]]
- [[Strategy-Family-Statistical-Arbitrage]]
- [[Evidence-Boundary]]

## Related Notes

- [[Playbook-Promote-Idea-To-Strategy-Module]]
- [[StatArb-ZScore-Trading-Rules]]
- [[Glossary-Hypothesis-ID]]

## Implementation Notes

Promoted hypotheses must match module config hash.

## Future Improvements

- Obsidian template file in Templates/

## Examples

`hyp.statarb.etf_twins_ssd_eg.v1` — twin ETF CFDs, SSD preselect, EG, z±2, exit 0.5.

## AI Summary

Stat Arb hypotheses use a fixed schema covering universe, coint, hedge, z-rules, costs, and invalidation.

## Open Questions

None.
