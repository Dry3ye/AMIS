# M9 · Strategy blocks and managed exits

## First comparison

1. In **Strategy Studio**, load **Sweep → gap → retest**. Choose your imported five-minute data and check costs. Set a 2R target and run **Test my rule**. Keep the run ID.
2. Click **M15 body** or drag it onto **Active rule**. Change the strategy name and test again. Compare trade counts, session coverage and net R with the original run.
3. Keep the entry settings and choose **Half + break-even**. Run once more. Open the trade ledger and expand **50/50 average** to see the first fill time and both exit prices.

These are research examples. A filter can remove most sessions. Compare London and New York separately and keep fresh history for confirmation. One signal per session is a maximum.

## Strategy blocks

Select one choice per group. The four context filters must all pass at the setup candle. They do not run again while a confirmation is pending. The board has a fixed execution order. Click controls also work from a keyboard. Immediate signals and [ordered sequences](M8-Sequences.md) support the same blocks.

| Block | Rule used by the simulator |
|---|---|
| M15 or H1 body | At the M5 setup open, use the previous complete UTC quarter-hour or hour. Require all 3 or 12 M5 bars. A rising body allows longs, a falling body allows shorts. Missing data and dojis block both. |
| BOS | Each close above the preceding five highs or below the preceding five lows counts as a break. The last two breaks must agree with the proposed side. |
| CHoCH | The last break must agree with the proposed side and reverse the preceding break. |
| Demand or supply retest | Find the latest matching break. Use the full range of the most recent opposing candle among its five prior candles. Require the setup to touch that range. Invalidate demand on a close below its low and supply on a close above its high. Repeat touches are allowed. |
| Buy discount · sell premium | Require a long setup to close below the midpoint of the prior 48 M5 highs and lows, or a short setup above it. The inverse option reverses these conditions. An exact midpoint fails either filter. |

Structure and zone calculations use up to 48 consecutive M5 bars before the setup and reset across gaps. The premium/discount filter uses the existing rolling 48 observed bars. These are specific definitions. Compare them with any video before accepting an AI draft.

## Exits and accounting

The ATR stop uses the selected distance from the signal close. The wick stop uses the signal candle low for longs or high for shorts with a 0.15 ATR buffer. The simulator enforces a 0.70 ATR floor and skips distances above 2.51 ATR. With a sequence, the signal candle is the confirmation candle.

The initial filled entry and rounded stop determine 1R. A fixed exit keeps the original stop and selected target. Managed exits require a final target greater than 1R. The rounded 1R level must lie strictly between entry and final target.

- **Break-even** moves the stop to the tick-rounded entry starting on the following bar. Costs and gaps can produce losses.
- **Take half** exits 50% at the 1R reference. The remainder retains its original stop.
- **Half + break-even** combines both actions. If either half violates minimum quantity or step, the simulator rejects the entry.
- If the same candle reaches both the active stop and 1R, the stop wins. An opening gap through the stop uses the worse open. A favorable gap through a milestone credits the first half at 1R. The final target retains the existing simulator gap rules.

The trade ledger retains one row per position with the initial stop, original size and blended exit. A partial followed by final closure incurs three fill fees including entry. Each leg pays spread and slippage under the selected price basis. Closed equity recognizes the combined result on final closure. Intrabar drawdown remains an OHLC estimate. The flags store the partial time, both fill prices and whether break-even armed. An armed stop does not imply a profitable exit.

## Discovery and AI

In **Discovery Lab**, choose **Generate from scratch** and enable **Explore context filters, confirmations and managed exits**. Fresh proposals sample one bias, structure or zone condition plus exit and optional confirmation settings. Mutations inherit context and management. With a starting rule, the campaign keeps its bias, structure, zone, confirmation, stop mode and management. Range location, trigger parameters, ATR distance for ATR stops and target can vary. The original unseeded search remains the default.

For a [reviewed AI draft](M7-Discovery.md), try this description.

> On M5 in London and New York, follow a close beyond the preceding 12-bar range with no extra threshold. Trade both directions, aligned with the last fully closed UTC 15-minute candle. No other filters or confirmations. Enter next open, stop 1.5 ATR from signal close, take half at 1R, move the remaining stop to entry from the next candle and exit the rest at 2R.

Review the generated rule before testing. Arbitrary strategy code, editable node graphs, custom timeframe intervals, trailing stops and arbitrary scale-out percentages remain outside this release. No broker orders are sent.
