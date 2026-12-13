# Strategy Studio · M7 first release

Use Strategy Studio to define and test an independent M5 strategy. Existing Session Lab and Intelligence models remain benchmarks. The simulator, fill timing, dataset registration, ledgers and exports are shared. There is no order routing.

## Try one experiment

1. Stop both dev servers. Back up your SQLite database before upgrading. Migration 008 adds the studio_rules table at API startup. Run `make dev-api` and `make dev-web` in separate terminals.
2. Open **Strategy Studio** at `/studio`. Select the imported XAUUSD M5 dataset. Confirm the date range in Market Data first. The default history is the synthetic demo.
3. Name your idea. Paste [gold-rejection.json](gold-rejection.json) into **Import or copy rule JSON**, then click **Apply JSON**. Check the controls before testing. For example, this rule looks for a wick that penetrates a prior 12-bar extreme by more than 0.25 ATR and closes back inside the prior range. It only buys below the previous 48-bar midpoint and sells above it.
4. Check the spread in price units, slippage per fill in price units and USD fee per fill. The defaults are illustrative. Compare against benchmarks using the same history and costs.
5. Choose **Test my rule** or **Discover and compare**. Discovery saves the starting rule and four alternatives before it runs any of them. The browser submits one simulation at a time. Keep the page open. Stopping prevents further submissions after the current run. Completed ledgers survive a refresh. Repeating the same study reuses identical runs.
6. Select a run link to inspect trades, session coverage and download its full export. Use **Load** to edit a candidate. Saved definitions are immutable. Changing a parameter gives a new content ID. The name is a label and the first registration retains its label and origin.

## Rule conventions

Each decision uses a completed M5 bar. Prior statistics exclude that bar. The first eligible signal per selected session is passed to the simulator. The shared engine warms up for 60 bars and skips the first bar of a session. History spans sessions. A signal can expire or be rejected. Stops are measured from the signal close in ATR units and targets use the simulated fill. Gaps change actual stop distance.

| Trigger | Long | Short |
|---|---|---|
| Momentum | Close exceeds the close N bars ago by more than threshold × ATR | Opposite move |
| Reversion | Close sits below the prior N-close mean by more than threshold × ATR | Above mean |
| Breakout | Close exceeds prior N-bar high plus threshold × ATR | Below prior low minus threshold × ATR |
| Rejection | Low breaches prior N-bar low by more than threshold × ATR and closes inside | High breaches prior high and closes inside |

A simultaneous two-sided rejection is skipped. Value requires a discount for longs or premium for shorts relative to the prior 48-bar midpoint. Extension requires the opposite. Equality fails both filters. Volatility uses the shared ATR(14) implementation. Lookback is 3–48 bars, threshold 0–5 ATR, stop 0.7–2.5 ATR and target 0.5–5R. JSON accepts the documented fields only. It cannot run scripts.

## Discovery limits

Sixteen deterministic rounds explore four trigger families across 6, 12, 24 and 48 bars and thresholds of 0, 0.25, 0.5 and 1 ATR. If a candidate duplicates the starting rule its lookback changes. Repeated versions can recur across rounds. Direction, session, midpoint filter, stop and target stay fixed. These are constrained combinations, with no LLM requirement. The three original models remain available in Intelligence.

The screen flags incomplete runs, fixtures and samples under 30 trades. Nonpositive mean net R at 30 or more trades fails this exploratory screen. Positive results are candidates for future testing only. Coverage includes both sessions even for single-session rules. Use the session breakdown for your frequency objective. The one-unit USD result and mean net R measure different things.

All history selected here is exploratory. Do not select a reserved holdout. There is no automatic multiple-testing correction or independent confirmation in this screen. Do not pool overlapping trials. The 2025 Gold data has already informed strategy design. Audit gaps and costs and reserve fresh history before evaluating any chosen version.

## Local API

Send the X-AMIS-Research header with value 1 on each request. Keep the service on loopback. POST /api/v1/studio/rules accepts label, rule and optional generation (0–15). GET on that path returns the saved definitions. POST /api/v1/studio/trial accepts rule_id, dataset_id (null for fixture), spread_price, slippage_price and fee_per_fill_usd. Supported M5 imports are XAUUSD, US30 and US100 up to 100,000 bars. One trial runs at a time per API process.
