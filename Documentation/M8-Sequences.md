# Studio v2 — ordered confirmations

## Try a sweep followed by a gap retest

Open Strategy Studio, choose **Load sweep → gap → retest example**, select imported five-minute history, check spread, slippage and fees, then choose **Test my rule**. This preset works offline. It replaces the current form and leaves the dataset and costs alone. Save any edits first.

To test the [AI builder](M7-Discovery.md), try this text.

> Use M5, London and New York, both directions. After the opening bar, buy when a wick breaks the prior 12-bar low by any amount and closes strictly inside the prior range. Reverse for shorts. No location filter. Wait up to six subsequent bars total for the first directional three-candle FVG starting on or after the sweep and a later retest. A touch counts unless the candle closes beyond the far side. Enter next open, stop 1.5 ATR from confirmation close and target 1.5R from fill.

Check that the draft matches the manual example. The editable JSON is also available under **Import or copy rule JSON**.

```json
{
  "version": "v2",
  "trigger": "rejection",
  "lookback": 12,
  "threshold": 0,
  "direction": "both",
  "session": "both",
  "location": "any",
  "stop_atr": 1.5,
  "target_r": 1.5,
  "confirmation": "fvg_retest",
  "wait_bars": 6
}
```

## What counts as confirmation

Any [Studio trigger](M7-Studio.md) can start a sequence. Direction and range location are checked on the setup candle. The first qualifying setup locks its side. A later setup cannot reset the timer while this one is active. Each session has its own state.

| Confirmation | Long | Short | Minimum wait setting |
|---|---|---|---|
| close_break | Close above preceding high | Close below preceding low | 1 |
| engulfing | Body covers preceding bearish body | Body covers preceding bullish body | 1 |
| fvg | Current low strictly above high two bars ago | Current high strictly below low two bars ago | 2 |
| fvg_retest | Later touch of first bullish gap, close at or above lower edge | Later touch of first bearish gap, close at or below upper edge | 3 |

The first of the three gap candles can be the setup. The middle candle has no displacement requirement. Gap creation cannot also count as a retest. A close beyond the far edge cancels the pending retest. A wick alone can cross the far edge.

The deadline includes the last permitted bar and covers the entire sequence, up to 24 consecutive M5 bars. A missing bar or new session resets pending state. Expiry permits a fresh setup. Confirmation uses a completed bar, with ATR from preceding bars. The simulator applies normal next-open execution and cost rules. Session and position restrictions can prevent a fill.

Selecting **Immediate signal** restores v1. Saved v1 JSON and IDs remain unchanged. Studio comparison and seeded Discovery campaigns retain the confirmation and deadline as they vary base parameters. Unseeded Discovery defaults to v1. [Context exploration](M9-Strategy-Blocks.md) can generate both versions. These rules do not implement arbitrary code, discretionary zones, gap midpoint limit orders, trailing stops or a profitability guarantee.
