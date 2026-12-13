# From a video to a research campaign

## Start locally

Use the normal AMIS installation first. On an existing checkout, pull main, stop the old API and run the following from the project root. The optional video package enables public links. File upload and pasted text work without it.

```bash
make video-tools
ollama list
export ATOS_OLLAMA_MODEL='replace-with-an-installed-model-name'
make dev-api
```

Keep Ollama running on 127.0.0.1 port 11434. Choose a model with JSON schema support and vision for charts. In another terminal run `make dev-web` and open **Strategy Studio** at /studio. Environment variables must be set in the shell starting the API.

For OpenAI drafting, use a model supporting structured Responses output. Set these before starting the API in Bash.

```bash
export ATOS_OPENAI_MODEL='gpt-4.1-mini'
read -rsp 'OpenAI API key: ' OPENAI_API_KEY
echo
export OPENAI_API_KEY
make dev-api
```

An API key alone enables optional OpenAI transcription with local drafting. Cloud requests require consent and may incur charges. Keep secrets out of the strategy text. Provider options reflect configuration, not a connectivity test.

## Build your first rule

1. Select **Add example** for a quick test, or paste a public YouTube video, Short or Instagram Reel URL and select **Read link**. Use only material you have permission to process. Imports contact the source platform without account cookies. English YouTube captions are tried first. If unavailable, the importer tries a public MP4 up to 10 minutes and 24 MB. Login requirements, format restrictions or platform changes can prevent imports.
2. If blocked, paste your notes or add TXT, VTT, SRT, screenshots or a clip. For a clip, pause on the setup and select **Add current frame**. Include up to six images and 40,000 characters. Transcription sends the entire selected media file (up to 24 MB) to OpenAI. For local-only drafting, supply text or images and choose Ollama. A link alone does not tell the model what happened on screen.
3. Select **Draft strategy**. Compare the evidence and assumptions with the source. Answer questions in the review panel and revise. Check direction, session, lookback, threshold, location, stop and target. Review is necessary because a model can misread charts or omit conditions.
4. Confirm and select **Use reviewed rules**. This copies a draft into the manual controls. Select a five-minute dataset, check costs, and run the Studio comparison separately. Clear the source between unrelated ideas. Changing the source does not erase a rule already copied into the manual form.
5. To search variations, open **Discovery Lab** at /discovery and choose the registered rule as the seed. Leave the seed empty to generate ideas independently.

Source files and drafts are transient. The intake API does not save the video or draft in the research database. Keep a copy of your notes. Studio records the rule when you submit it. OpenAI drafting requests use store=false. External providers have their own data handling policies.

The engine accepts [Studio](M7-Studio.md) momentum, reversion, breakout and wick rejection rules. One signal per selected session is the upper limit. Unresolved questions, missing evidence and reported unsupported conditions prevent loading the draft. For [ordered confirmations](M8-Sequences.md), use v2. Gap midpoint limit orders, arbitrary Pine scripts, custom indicators and trailing stops need engine extensions. No generated code is executed.

## Understand Discovery Lab

One API process runs one campaign at a time. Closing the browser is fine. Keep the API running. The database stores the plan, dataset identity, seed, split, trial reasons and linked simulation runs. Use at least five UTC dates of imported M5 history, up to 100,000 bars. Use realistic costs for the selected instrument.

- Choose 4–128 candidates, 1–720 minutes and a minimum coverage per requested session (default 80%). The split uses the first floor(70% of distinct UTC dates) for training. Later dates start fresh with their own warmup.
- The seeded search mutates sampled candidates and periodically tries fresh rules. It screens for at least 30 trades across 20 traded dates, coverage, positive net R and positive R after charging another 50% of costs on the same fills.
- The ranking score subtracts a trading-date clustered standard error multiplied by the normal quantile at 1 minus 0.05 divided by the planned candidate count. A positive score is required. This heuristic cannot establish significance after adaptive searches or repeated studies.
- Only the top qualifying rule gets two later-period simulations, at base and 1.5 times costs. If none qualify, those dates stay unused by this campaign. Results remain exploratory, especially on previously inspected history. Reserve independent data for confirmation.
- Stop and time limits apply between trials. Restarting the API marks unfinished campaigns interrupted. Resume uses saved trials and the original deadline. An abrupt crash during a simulation can leave an incomplete run requiring investigation. Avoid multiple workers or editing backend files during a search with auto-reload enabled.

The search never places orders or promotes a strategy to live use.
