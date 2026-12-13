# AMIS M5 • Pine reference and review

Baseline reviewed at b133e32298ce154700fd19160542cc0708b07d15. Keep both originals byte-preserved. Run sha256sum -c SHA256SUMS from this directory. The trace script is an independent diagnostic copy of the strategy with append-only logging. No TradingView trace is included. Keep reference_missing until genuine observations exist.

## Capture without Strategy Tester export

1. Paste Session_5m_Trace.pine into a private TradingView Pine script. Use ordinary M5 candles. Record exact feed/ticker, tick size, timeframe, loaded first and last bars, session inputs, split, model, target policy, cost and horizon. Use a short complete interval with enough preceding history. Keep the loaded history unchanged across comparisons.
2. Open Pine Logs from the script menu. Enable Log every confirmed OHLC bar for same-feed input if permitted. Capture lines including AMIS_BAR and AMIS_SIG from exactly one run in a text file. Logs can truncate. Confirm the first bar and expected end are present. Do not silently trim a missing prefix, which may change EMA, session state or calibration. Keep feed data private and respect usage permissions.
3. Run python convert.py capture.txt output-01 in this folder. Use a fresh output directory per run. Signals use bar OPEN UTC, not the instant of availability. For close-stamped AMIS events map using the known five-minute interval and preserve both stamps. The optional bars.csv is OHLC only. Without it use independently matched same-feed candles. A different broker feed cannot settle algorithm parity.
4. Call backend/atos/research/pine_parity.py run_parity with signals.csv bytes and an AMIS callback producing PineSignal objects. Supply all fired signals including training, or explicitly filter BOTH sets by the same cutoff. ind_holdout distinguishes them. No fills or screenshot trade rows should enter this comparison. Verify unique keys on both sides before matching. Require nonempty data for each model under test. Compare indicators separately as well as levels. Report missing/extra timestamps, wrong direction, first divergence and price differences in ticks. Confirm tick-rounded prices exactly. Treat floating indicator tolerances separately.
5. Test fixed 1.5R and one model at a time, then Auto, then calibrated mode. Preserve AMIS next-open fills as a distinct execution policy. Report signal parity, level parity and fill parity separately. If logs are inaccessible, use manual observations as limited spot checks only.

## Nine questions in Research/Quant-Process/Session-Model-Pine-Differences.md

1. EMA calls ta.ema(close,20/50) directly. Do not assume AMIS SMA initialization matches. Capture early values and compare both seeding conventions on identical history. Trace logs diagnostics at signals only. Add per-bar probes for seed investigation.
2. ATR uses ta.atr(14)[1], the previous completed value. Verify the initial true range and Wilder seed against a per-bar trace.
3. Efficiency uses previous 12-bar path and close[1] versus close[13]. A zero path returns 0, not None.
4. Bar one is keyed to the session open by time(). The opening bar must match the configured local HHmm and be warm. Missing open invalidates the session. First three observed bars build the range. Opening break is eligible on bars 4–15.
5. Compute max(0.7 ATR, directional distance from anchor + 0.15 ATR), then ceil to an even tick count. Apply 2.5 ATR cap after rounding. Round final stop and target to tick.
6. Reserve from signal bar. At horizon end release before new signals, except a selected-target timeout blocks re-entry on that same bar. A stop or early target alone does not release the reservation.
7. Cost defaults to 2 ticks. Require cost × tick <= 0.20 × rounded width. Paper R subtracts cost × tick / risk. Strategy Properties charges are separate.
8. New York gets first consideration, then London. During overlap the same price action may still be considered by London after NY was used. Auto priority is opening break, trend pullback, sweep reclaim. A chosen model failing the width/cost gate does not fall through to another model in the same session on that bar.
9. Continuous bar_index >= 60 with positive prior ATR and valid prior range. Eligibility is latched at session start. A session opening before warm-up remains invalid.

## Review status

See [M6](../../M6-Intelligence.md) for implemented checks and outstanding evidence. Pine compilation and live parity remain unverified.

## M6 command

After conversion, from the repository root with AMIS installed, run

    python -m atos.research.compare_pine output-01/bars.csv output-01/signals.csv --instrument XAUUSD --model auto --target 1.5 > comparison.json

Use a matching fixed target in TradingView, the same complete history including warm-up and no partial session prefix. Run again with each model separately. Exit 2 reports mismatches or missing evidence. The report hashes both inputs. This compares the existing AMIS decision stream against Pine, including differences such as suppression and priority. It does not validate the broker emulator. Keep real captures private.
