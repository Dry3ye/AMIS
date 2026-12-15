# Changelog

## OpenRouter drafting fix

- Request one concise proposal with a separate reasoning budget so reasoning
  models leave room for the JSON answer; retain free-only routing.
- Show drafting progress, failures and empty results beside the draft button.
- Explain output truncation and timeouts without exposing provider payloads.

## OpenRouter provider update

- Add free-only OpenRouter Pine proposals, explicit cloud consent, recorded
  model routing and actionable quota/authentication errors.
- Restrict routes to `openrouter/free` and `:free` models with zero-price provider
  limits; no automatic paid fallback. See Documentation/OpenRouter.md.

## 1.0.0 — 2026-12-15

Pine Strategy Research adds source-level strategy experiments and a complete
local research workflow over the original Pine Lab.

- Exact Pine edits from local Ollama or consented OpenAI, hypotheses, diffs,
  manual-source preview and deterministic entry-filter alternatives.
- Protected execution/sizing dependencies; explicit unsupported-feature errors.
- Recoverable background studies with chronological train/validation/final
  isolation, final-window reservations, walk-forward selection, sensitivity and
  higher-cost tests.
- Chart CSV import, date bounds, dataset contract settings, quantity steps,
  selected additional indicators and validated lower-timeframe execution paths.
- Equity/drawdown and candle-fill charts, trial comparisons, ledgers and saved
  TradingView closed-trade CSV differences.
- Self-contained experiment bundles and deterministic replay CLI.
- Forward-only paper sessions supplied by completed-bar CSV/API feeds.
- Database migration 011 and retained classic Pine Lab compatibility.

Scope: bounded Pine v6 subset, research and paper only. TradingView compilation,
full fill parity, live-provider connectivity and profitability are not certified.
AI editing requires a configured model; built-in experiments require none.
