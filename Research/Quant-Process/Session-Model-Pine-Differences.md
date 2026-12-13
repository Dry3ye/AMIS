# Session models and Pine evidence

The original strategy and indicator are in [the reference directory](../../Documentation/evidence/pine/README.md). Review its nine source findings before using the harness. Runtime parity remains unverified.

The AMIS opening model uses a rolling range instead of the first three session bars. The trend model uses prior-history averages, a different slope window and a bounded indicator history. The original strategy uses continuous calculations. Tick rounding, move filters, overlap and signal reservations also differ. Changing those would change the registered AMIS strategy. Keep the baseline intact and version any challenger separately.

Use the fixed target comparison documented in the reference directory. Compare decisions first, before simulator slippage or execution. A match on one capture cannot establish general strategy equivalence.
