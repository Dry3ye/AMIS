# Autonomous research in AMIS

## Start on Ubuntu

Use the release checkout that contains your database. Stop the previous API first. The AI environment is pinned for Linux x86-64 with Python 3.12 and venv, Node 20+ and npm. Install the Ubuntu libgomp1 runtime if LightGBM reports a missing OpenMP library. Allow a few GB for packages and installation caches.

```bash
bash amis.sh --ai
```

Open [Discovery Lab](http://127.0.0.1:8000/discovery). Standard mode remains available with `bash amis.sh`. Both use the same database. Only run one API at a time. A new checkout defaults to an empty data directory. To use an existing database from another checkout, stop the previous instance, back up the data directory and set ATOS_DB_PATH to the absolute database path.

1. Save reviewed M5 history in Market Data. For meaningful validation choose enough dates for at least 30 trades on the later 30% alone. A two-week starter dataset is only useful for a smoke test.
2. Choose one market. Check the spread, slippage and fixed fee assumptions. FX costs are quoted in price units, so 0.00010 is one pip. AI mode searches one market per campaign. Standard discovery retains multi-market checks.
3. Enable **Autonomous AI research**. Leave **Local ML only** selected to run without model accounts. Start from scratch, a Studio rule or a reviewed Atlas seed. Context exploration varies confirmations, filters and exits. A seed is a starting point, not a hard constraint on every subsequent proposal.
4. Set 24 trials for an initial run. The campaign accepts 4–128 simulated training candidates plus at most two later runs. The optional two-worker mode fits independent models concurrently. It does not parallelise the SQLite writer. Start discovery and leave the terminal running. You may close the browser. Cancellation is checked between operations. A slow model request or simulation can run past the time budget before the next check.
5. Inspect the leaderboard and open **Trade chart** for a full simulation. **Use as seed** creates a new setup with AI and cloud sharing off. Re-enable AI and verify settings if needed. Studio stores trial rules automatically. The chart can transfer a rule to Forward Lab for a separate paper experiment.

## Optional model adviser

The local ML engine runs the search even when no language model is installed. Text objectives guide the optional adviser. Only numeric screening settings are enforced. Select an adviser after starting the server with its configuration in the environment.

- Ollama needs a local model supporting structured JSON at 127.0.0.1 port 11434. Run `ollama list` and set `export ATOS_OLLAMA_MODEL='your-installed-model'` before launch.
- For OpenAI, set `ATOS_OPENAI_MODEL` to a model supporting structured outputs on the Responses API. Supply `OPENAI_API_KEY` through the server environment. In Bash, use `read -rs OPENAI_API_KEY` and then `export OPENAI_API_KEY`. Do not enter secrets into the objective. API usage may incur charges.

A fresh campaign with an adviser requests a single proposed rule at trial five. The request contains the objective, instrument, training summary, first four rule definitions and scores. It excludes raw candles, account information and the later period. OpenAI requires explicit campaign consent. The objective is saved in the local campaign database. A failed, unsupported or duplicate draft falls back to local search. A resumed campaign with saved trials skips the adviser. Model text cannot execute code or submit an order. No tools or live accounts are granted to models.

## What gets measured

| Component | Job |
| --- | --- |
| LangGraph | Coordinate proposal generation and ranking at each training checkpoint |
| Polars and DuckDB | Prepare close-to-close changes and calculate training volatility |
| VectorBT | Calculate 12/48 moving averages and a lagged, gross long-or-flat benchmark on training bars |
| Optuna and DEAP | Suggest categorical parameter sets and select parents for crossover plus mutation |
| scikit-learn, XGBoost CPU and LightGBM | Estimate candidate scores from prior trials to choose which rule to simulate next |
| SHAP | Show the strongest feature contribution in the Extra Trees score estimate |
| QuantStats | Calculate closed-equity drawdown as a fraction of peak equity |
| MLflow Skinny | Record local per-trial metrics, run references and campaign settings in SQLite |
| Python worker pool | Fit up to two models concurrently without starting a distributed runtime |

The first four trials explore. From trial five the optimiser proposes candidate pools. From trial nine, when earlier scores vary, the model ensemble ranks these pools using mean predicted score plus an exploration allowance. Feature contributions explain a fitted model, not a causal edge. Every reported P&L is from the AMIS simulator. The moving-average benchmark is a diagnostic without trading costs.

The search uses the first 70% of UTC dates. The adjusted score accounts for session-day variation, a 50% training cost surcharge and the configured number of trials. Minimum trades, minimum 20 traded dates, session coverage, positive expectancy, positive adjusted score, profit factor and intrabar drawdown must pass separately at each stage. The intrabar cap uses drawdown divided by starting USD capital. Capital is a reference for reporting, not a margin or liquidation model. Risk sizing uses a fixed USD budget. Ranking screens after simulation and does not stop a drawdown as it occurs.

Only the highest-scoring qualifying training rule advances. Normal and 1.5× cost tests reuse the same later dates. If no rule qualifies, the later sample is left untouched. Repeated campaigns on the same history introduce selection bias. Reserve independent dates and paper-test any surviving rule. There is no automatic broker execution.

The default local tracking database is `data/ai-tracking/experiments.db` beside the AMIS database. Restarted campaigns keep the AMIS ledger and create a new tracking segment. MLflow is optional for viewing the results. Inspect trial details in the AMIS dashboard without a separate tracking server.

## Verification

A local CPU run on 17,354 imported GBP/USD bars from 6 January through 31 March 2025 tested 16 rules. None passed. Only three showed a positive net result and they had one, two and three trades. The run used $2,500 reference capital, $12.50 risk, 0.00012 spread, 0.00002 slippage and zero fixed fees. This is a functional check. The release does not ship those raw prices or a trained trading model.
