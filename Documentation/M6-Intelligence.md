# Intelligence workspace

Back up the existing SQLite database with the server stopped before upgrading. Migration 007 adds research turns. Keep the API and web server on loopback. The research header is a browser request guard and provides no user authentication.

## First comparison

1. Run `make install` from the repository root, then `make dev-api`.
2. Run `make dev-web` in another terminal. Open the printed local URL and select Intelligence.
3. Use Offline, the XAUUSD fixture, all modes and 1.5R. Review spread and slippage in price units and the USD fee per fill. Defaults are examples. Enter a research note and submit.
4. Compare auto with isolated opening break, sweep reclaim and trend pullback. Inspect the linked reports. Auto can suppress lower-priority signals. These runs share observations. Never pool them as independent trades.
5. Import real M5 data in Market Data for XAUUSD, US30 or US100. Check the source, timestamps, contract size, gaps and costs independently. Select the intended dataset before submitting. Each study is limited to 100,000 bars. Imported data alone does not establish independent verification.

Offline mode uses controls directly and saves the prompt as a note. To interpret natural language, configure a provider in the API terminal before starting the server.

- For Ollama, set `ATOS_OLLAMA_MODEL` to a locally installed tool-capable model and serve it on 127.0.0.1 port 11434.
- For OpenAI, set `ATOS_OPENAI_MODEL` to a Responses model supporting function calls and supply `OPENAI_API_KEY` through the server environment. Keep keys out of files, prompts and the frontend. Opt in before sending. API usage can incur charges.

Try “Compare opening breaks with sweep reclaims at 1.5R. Explain trade counts, drawdown and whether costs change the conclusion.” Check every claim against the actual run records. The model can select predefined simulations and bounded parameter variants. It cannot deploy code or send orders.

## Data and limits

SQLite retains prompts, responses and results locally. The browser remembers the current thread ID. Cloud requests can include the prompt, up to three prior turns, instrument context and tool summaries. OpenAI requests use `store: false`. Keep sensitive information out of chat. Offline works without provider requests.

Each model turn permits up to two requests and four tool calls. The 240-second cooperative budget and cancellation apply between operations. In-flight work may finish and persisted runs remain available. There is no dollar cap. Use one API worker. Interrupted turns can remain pending until stale recovery on a later submission. These are exploratory runs. Declared confirmation jobs check overlapping holdout windows by hypothesis family and data checksum. This cannot prevent manual reuse of previously viewed history.

## Evidence

The corrected synthetic demo run `run.0a5db75c8458` has ten trades. Its mean cash result is −$0.112284 and its mean normalized result is +0.274591 R. Different trade risks can give these averages opposite signs. The manifest now flags the fixture and the trade CSV is unchanged. No market edge follows from this demo.

Run `make check` and `make demo-session`. Provider tests use simulated responses. Verify a real provider separately. For [Pine comparison](evidence/pine/README.md), capture actual TradingView logs and reconcile timestamps, warm-up, signal priority and fills before claiming parity. The command checks signals only.
