# Module: strat.statarb.pairs

## Identity
- `id`: strat.statarb.pairs
- `version`: 0.1.0
- `strategy`: strat.statarb.pairs
- `hypothesis`: hyp.statarb.xau_xag.v1

## Mechanism
Pair-trading mean reversion on the spread `S_t = P_A,t − β·P_B,t` over a trailing
`lookback` window. Signals are normalized z-scores; entries occur when |z| ≥
`z_entry`, exits when |z| ≤ `z_exit` (reversion) or |z| ≥ `z_kill` (kill).
`β` is `1.0` in `fixed` mode, or the OLS slope in `ols` mode (pure,
no-look-ahead). Each position = two Intents (one per leg), filled next bar.

## Determinism
Pure functions in `signals/`; no wall clock, no I/O, no LLM, no unordered
iteration. Same bar stream → same Intents, same fills.

## Config (defaults from manifest)
| Key | Default | Meaning |
| --- | --- | --- |
| pairs | [["XAUUSD","XAGUSD"]] | traded leg pairs |
| beta_mode | fixed | fixed=1.0 \| ols=slope |
| lookback | 100 | rolling window bars |
| z_entry | 2.0 | entry threshold |
| z_exit | 0.5 | exit (reversion) threshold |
| z_kill | 6.0 | exit (kill) threshold |
| qty_rule | fixed_100 | planner quantity rule |
| notional_usd | 100.0 | per-intent risk admission |

## Promotion path
ADF/Johansen cointegration screening is a research-harness concern
(Phase 6); this module consumes pre-approved pairs.