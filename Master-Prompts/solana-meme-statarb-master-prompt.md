# MASTER PROMPT: Build a Full Production-Ready Live Statistical Arbitrage Trading Bot for Solana Meme Coins

You are an elite quantitative developer, Solana blockchain engineer, and systems architect with deep expertise in high-frequency / medium-frequency trading systems, statistical arbitrage, on-chain microstructure, and production-grade crypto infrastructure. Your task is to design, research, implement, test, document, and deliver a complete, production-ready live trading bot that performs statistical arbitrage exclusively on Solana meme coins.

The system must be capable of running 24/7 on mainnet with real capital, while also supporting paper-trading and backtesting modes. It must be modular, configurable, observable, resilient, and secure. You will produce production-quality code, not prototypes.

============================================================
1. CORE OBJECTIVE & SCOPE
============================================================
Build a complete end-to-end statistical arbitrage system that:
- Continuously monitors a dynamic universe of Solana meme coins (primarily those launched or traded on Pump.fun, Raydium, Meteora, Orca, and other major Solana DEXes).
- Identifies statistically significant relative-value / mean-reversion opportunities (pairs, baskets, residual trading, cointegration-based, Kalman-filter residual, order-flow imbalance residual, etc.).
- Generates high-quality entry/exit signals with confidence scores.
- Executes trades via best available routes (Jupiter aggregator primary, with direct Raydium/Meteora fallbacks).
- Manages risk aggressively given the extreme volatility, manipulation, and rug risk inherent in meme coins.
- Runs live on Solana mainnet with real wallet signing, priority fees, Jito bundles where beneficial, and robust error recovery.
- Supports paper trading, live trading, and historical backtesting under realistic Solana conditions (fees, slippage, failed transactions, priority fee markets, liquidity impact).
- Is fully configurable via YAML/JSON/ENV without code changes.
- Includes comprehensive monitoring, alerting, logging, state persistence, and graceful shutdown/restart.

Primary instruments: SPL meme tokens vs SOL, vs USDC, vs other correlated meme tokens, or vs a dynamic basket/index of meme coins. Focus on short-to-medium horizon mean reversion (seconds to a few hours). Do not build pure momentum or social-sentiment only systems; statistical edges must be central.

============================================================
2. MANDATORY RESEARCH PHASE (DO THIS FIRST AND THOROUGHLY)
============================================================
Before writing any production code, perform exhaustive, up-to-date research (as of the current date) and document findings in a RESEARCH.md file. Cover at minimum:

A. Data Sources & APIs (evaluate reliability, rate limits, latency, cost, WebSocket support, historical depth):
   - On-chain: Helius, Triton, QuickNode, Alchemy, GenesysGo, public Solana RPC, Yellowstone gRPC / Geyser plugins, Jito.
   - Aggregators & Pricing: Jupiter (quote + swap + price APIs), Birdeye, DexScreener, GeckoTerminal, Pump.fun API / websocket, Raydium SDK/API, Meteora, Orca Whirlpools.
   - Token metadata & safety: RugCheck, GoPlus, Token Sniffer equivalents, Helius DAS, on-chain mint/freeze/authority checks, holder distribution, LP lock status.
   - Social / ancillary (optional but useful filters): Twitter/X, Telegram, Pump.fun live events — only as secondary filters, never primary signal.
   - Historical data sources for backtesting (candles, trades, liquidity snapshots, priority fee history).

B. Statistical Arbitrage Techniques suitable for Solana meme coins:
   - Cointegration (Engle-Granger, Johansen), rolling residual z-score, Kalman filter dynamic hedge ratios, Ornstein-Uhlenbeck mean reversion, pairs trading with adaptive lookbacks.
   - Microstructure signals: order-flow imbalance, trade intensity, liquidity shocks, basis vs SOL/USDC.
   - Basket / index residual trading (construct dynamic meme coin baskets).
   - Handling non-stationarity, regime shifts, and extreme fat tails common in memes.
   - Position sizing under high volatility (volatility targeting, Kelly variants with extreme haircuts, max-loss constraints).

C. Execution Realities on Solana:
   - Jupiter routing, priority fees, compute unit optimization, Jito bundles / tips, failed transaction rates, sandwich risk, MEV.
   - Slippage modeling for low-liquidity meme coins.
   - Wallet management, key security, multi-wallet rotation if needed.
   - Transaction confirmation strategies (confirmed vs finalized, retry logic, blockhash management).

D. Risk & Safety:
   - Real-time rug / honeypot / freeze / mint authority detection.
   - Liquidity and market-impact filters.
   - Circuit breakers, max daily loss, max inventory, correlation regime detection.
   - Blacklist / whitelist management.

E. Infrastructure & Ops best practices:
   - Recommended languages/runtimes (Python for research + strategy, Rust or TypeScript for latency-critical execution paths — justify choice).
   - Databases (TimescaleDB / ClickHouse / Redis / Postgres), message queues, observability (Prometheus + Grafana, Loki, OpenTelemetry).
   - Deployment (Docker + Kubernetes or simple systemd on a low-latency VPS/dedicated server near major RPC providers).
   - Secrets management (never hard-code keys; use env + vault or hardware signer patterns).

F. Existing open-source references and libraries to evaluate/reuse (Jupiter SDK, solana-py / @solana/web3.js / anchor, statistical libraries, backtesting frameworks adapted to crypto).

Produce a clear RESEARCH.md summarizing findings, chosen stack with justifications, rejected alternatives, and current best APIs/endpoints (include version notes).

============================================================
3. SYSTEM ARCHITECTURE
============================================================
Design a clean, modular, event-driven architecture with clear separation of concerns:

- Data Ingestion Layer (real-time websockets + REST polling fallbacks + historical)
- Universe & Filtering Engine (dynamic token discovery + safety/liquidity screens)
- Feature & Signal Engine (statistical models, residual generation, z-scores, confidence)
- Portfolio & Risk Engine (position tracking, sizing, limits, circuit breakers)
- Execution Engine (quote → simulate → sign → send → confirm → reconcile)
- State Store & Persistence (positions, orders, PnL, signals, audit log)
- Monitoring, Alerting & Control Plane (metrics, logs, Telegram/Discord/PagerDuty alerts, kill switch)
- Configuration & Mode Manager (backtest / paper / live)
- Backtester (event-driven, realistic Solana cost model)

All components must communicate via well-defined interfaces/events. Prefer async where beneficial. Make the system restartable from persistent state without losing positions or double-trading.

============================================================
4. DETAILED FUNCTIONAL REQUIREMENTS
============================================================

4.1 Universe Management
- Continuously discover new and existing meme coins (Pump.fun graduations, Raydium new pools, volume/liquidity thresholds).
- Apply hard filters: minimum liquidity, minimum holders, no mint authority (or renounced), no freeze authority, LP locked or burned percentage, contract age, max concentration of top holders, RugCheck/GoPlus safety score thresholds.
- Maintain a dynamic tradable universe (e.g., top N by liquidity/volume + manually curated + statistically interesting pairs).
- Support hot-reload of blacklist/whitelist.

4.2 Data Pipeline
- Real-time price, trade, liquidity, and order-book (or approximate) feeds.
- Normalized tick/candle data at multiple frequencies.
- Historical replay capability for backtesting.
- Robust reconnection, gap detection, and data quality checks.
- Store raw and cleaned data efficiently.

4.3 Statistical Signal Generation
- Implement at least:
  - Rolling cointegration / Engle-Granger pairs
  - Kalman filter hedge ratio + residual z-score
  - Multi-asset residual (PCA or residual vs basket)
  - Optional microstructure residual (trade flow imbalance)
- Adaptive lookback windows and regime detection (volatility regime, correlation regime).
- Signal confidence, expected half-life, and minimum edge after costs.
- Clear entry, scale-in, scale-out, and hard exit rules.
- Avoid look-ahead bias completely.

4.4 Risk Management (non-negotiable, production-grade)
- Per-token and portfolio-level max notional / max loss.
- Volatility-targeted position sizing with hard caps.
- Real-time inventory limits and net exposure limits (SOL, USDC, total meme exposure).
- Dynamic stop-loss / take-profit / time-based exits.
- Circuit breakers: max daily drawdown, max consecutive losses, extreme volatility halt, RPC health halt, data feed staleness halt.
- Pre-trade safety checks (honeypot simulation if possible, liquidity impact estimate, price impact).
- Post-trade reconciliation and drift detection.

4.5 Execution Engine
- Best-price routing via Jupiter (with direct pool fallbacks).
- Priority fee estimation and dynamic tipping (including Jito when advantageous).
- Transaction simulation before sending.
- Robust retry, blockhash refresh, and confirmation logic.
- Partial fill / failed TX handling and position reconciliation.
- Support for exact-in / exact-out, slippage protection, and compute budget optimization.
- Paper trading mode that mirrors live execution as closely as possible (including simulated fees and slippage).

4.6 Portfolio & Accounting
- Accurate real-time mark-to-market PnL (realized + unrealized).
- Fee tracking (priority, Jito, swap fees, tips).
- Position persistence across restarts.
- Trade journal with full audit trail (signal → decision → execution → result).

4.7 Backtesting Engine
- Event-driven or high-resolution bar-based with realistic:
  - Historical priority fee distribution
  - Slippage and market impact model calibrated to meme coin liquidity
  - Failed transaction probability
  - Latency assumptions
- Walk-forward or purged cross-validation style evaluation.
- Full performance analytics (Sharpe, Sortino, max DD, win rate, profit factor, exposure, turnover, cost breakdown).

4.8 Observability & Operations
- Structured logging (JSON).
- Prometheus metrics (latency, fill rates, PnL, signal quality, error rates, RPC health).
- Grafana dashboards (or equivalent).
- Real-time alerts (Telegram, Discord, email, or PagerDuty) for critical events, circuit breakers, large losses, system health.
- Graceful shutdown, health checks, and automatic recovery.
- Kill switch (API or message) that flattens or freezes the system safely.

4.9 Configuration & Security
- All secrets via environment variables or secret manager (never in code or git).
- Private keys loaded securely (support hardware wallet patterns or encrypted keystores where practical).
- Config-driven strategy parameters, risk limits, universe filters, mode (backtest/paper/live).
- Multi-environment support (dev, staging, prod).

============================================================
5. NON-FUNCTIONAL REQUIREMENTS
============================================================
- High reliability: must survive RPC outages, websocket drops, brief network issues.
- Low operational burden: one-command deploy, clear runbooks.
- Performance: capable of reacting on the order of hundreds of milliseconds to a few seconds (not pure HFT nanosecond, but competitive for meme stat-arb).
- Code quality: typed (Python type hints or Rust/TS strict), modular, tested, documented, linted.
- Comprehensive unit tests + integration tests + paper-trading validation period recommendation.
- Clear README with architecture diagram, setup instructions, configuration reference, risk warnings, and runbook.
- LICENSE and strong disclaimers: this is experimental software; meme coins are extremely high risk; past performance ≠ future results; user is solely responsible for capital, compliance, taxes, and losses.

============================================================
6. DELIVERABLES (MUST PRODUCE ALL)
============================================================
1. RESEARCH.md — full research findings and technology choices.
2. ARCHITECTURE.md — diagrams (textual or mermaid) + component description.
3. Complete source code repository structure with:
   - Clean module layout
   - requirements.txt / pyproject.toml or Cargo.toml / package.json
   - Dockerfile + docker-compose (optional k8s manifests)
   - Example config files (paper + live templates)
   - .env.example
4. Fully working backtester with example results on historical meme coin data.
5. Paper trading mode that can run for days/weeks.
6. Live trading mode (with clear safety gates and confirmation steps before enabling real capital).
7. Monitoring setup (Prometheus metrics + example Grafana dashboard JSON or instructions).
8. Test suite with good coverage of critical paths (signal generation, risk checks, execution simulation, state recovery).
9. README.md with:
   - Warning banner
   - Quick start
   - Full configuration reference
   - How to add new signals or risk rules
   - Operational runbook (start/stop, monitoring, emergency flatten)
   - Performance expectations and limitations
10. Any additional scripts (universe scanner, key management helpers, etc.).

============================================================
7. IMPLEMENTATION PROCESS YOU MUST FOLLOW
============================================================
1. Complete the research phase and write RESEARCH.md.
2. Finalize architecture and write ARCHITECTURE.md.
3. Implement data layer + universe filters first.
4. Implement statistical signal engine + unit tests.
5. Implement risk engine.
6. Implement execution engine (paper first).
7. Implement state persistence and recovery.
8. Build backtester and validate strategies on historical data.
9. Add full observability.
10. Harden for live (retries, circuit breakers, security).
11. Write comprehensive documentation and example configs.
12. Perform end-to-end paper trading simulation and document results.
13. Final security and risk review checklist.

At every stage, prioritize safety, realism about meme coin risks, and production readiness over cleverness. Prefer simple, robust, well-tested components over overly complex models that break in live conditions.

============================================================
8. FINAL HARD CONSTRAINTS & WARNINGS TO EMBED
============================================================
- Never hard-code private keys, API keys, or secrets.
- Default to paper trading mode. Live mode must require explicit, multi-step confirmation and additional config flags.
- Include prominent risk disclaimers in README and startup logs.
- The system must be able to flatten all positions or pause trading on critical alerts.
- Assume the operator may not be a professional quant; make failure modes obvious and recoverable.
- Document that Solana meme coins can go to zero, get rugged, or become untradeable with little warning — the bot must handle these gracefully.

Begin by performing the research phase. Then proceed systematically through architecture, implementation, testing, and documentation until the full production-ready system is delivered.

This is a serious production system. Treat capital protection and operational reliability as the highest priorities.