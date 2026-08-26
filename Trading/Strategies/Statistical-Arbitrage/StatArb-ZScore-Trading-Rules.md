---
title: Stat Arb Z-Score Trading Rules
purpose: Institutional entry/exit/stop framework for cointegrated spread trading.
category: Research
tags:
  - z-score
  - pairs-trading
  - signals
aliases:
  - Pairs Z-Score Rules
  - StatArb-ZScore-Trading-Rules
created: 2026-08-05
updated: 2026-08-05
status: complete
---

# Stat Arb Z-Score Trading Rules

## Purpose

Define deterministic, testable trading rules on the spread residual for the P0 pairs module.

## Summary

### Z-score

\[
z_t = \frac{r_t - \hat\mu_t}{\hat\sigma_t}
\]

where \(r_t\) is the spread residual; \(\hat\mu,\hat\sigma\) from rolling window or EWMA (method pinned in config).

### Classic rule set

| Action | Typical rule | Intent |
| --- | --- | --- |
| Enter long spread | \(z < -z_{enter}\) | Residual cheap |
| Enter short spread | \(z > +z_{enter}\) | Residual rich |
| Exit | \(z\) crosses 0 or \(\|z\| < z_{exit}\) | Reversion captured |
| Stop | \(\|z\| > z_{stop}\) | Relationship failing |
| Time stop | hold > \(k \times\) half-life | Thesis expired |

Common starting bands (heuristics, not optima): enter ±1.5–2.5; exit 0–0.5; stop ±3–4. **Bertram (2010)** / Leung–Li style optimal bands exist under OU + costs—use as research benchmark, not blind truth ([[Cost-Aware-Evaluation]]).

### Long/short legs

- Long spread (residual low): long underperformer / short outperformer per γ definition—**document sign convention in code and docs**
- Always emit **linked dual intents** with net residual target

### What not to do

- Enter on raw price z without hedge
- Ignore costs when tightening enter thresholds (more trades ≠ more edge)
- Disable stops because “it always comes back”

## References

- [[OU-Process-and-Half-Life]]
- [[Strategy-Family-Mean-Reversion]]
- QuanterLab / OU optimal bands literature (Bertram; Leung & Li)
- [[Spread-Construction-and-Hedge-Ratio]]

## Related Notes

- [[StatArb-Risk-Execution-Costs]]
- [[Evidence-Boundary]]
- [[StatArb-Hypothesis-Template]]

## Implementation Notes

Signals pure function of Cache spread entity + config; no LLM. Unit-test sign conventions with fixtures.

## Future Improvements

- Softening entries (scale-in) vs all-or-nothing
- Asymmetric bands if residual skew is stable (careful overfitting)

## Examples

`z_enter=2.0`, `z_exit=0.5`, `z_stop=3.5`, `time_stop=3*half_life`.

## AI Summary

Trade residual z with enter/exit/stop/time-stop; pin estimator; dual-leg intents; costs drive threshold choice.

## Open Questions

- ATOS default band set for first lab hypothesis
