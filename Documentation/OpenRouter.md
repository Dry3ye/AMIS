# OpenRouter free models in Pine Research

AMIS can use OpenRouter for cloud Pine proposals without a local model or an
OpenAI API key. This provider is restricted to `openrouter/free` or an explicit
model ID ending in `:free`. Paid model IDs, `openrouter/auto`, plugins and paid
model fallback lists are not enabled. Requests also set zero prompt, completion
and per-request provider price ceilings.

## Start the backend

Create an API key at https://openrouter.ai/settings/keys. Do not send it in chat,
commit it, paste it into Pine, or use an OpenAI key for this provider.

Stop the AMIS backend with Ctrl+C. From the actual project directory:

```bash
cd ~/projects/AMIS/AMIS
source .venv/bin/activate
read -rsp "OpenRouter API key: " OPENROUTER_API_KEY
echo
export OPENROUTER_API_KEY
export ATOS_OPENROUTER_MODEL='openrouter/free'
make dev-api
```

The key is entered at a hidden terminal prompt and lasts for that terminal
session. Set it in the shell that launches the backend; this integration reads
process environment variables. No key is saved to the research database.

Keep `make dev-web` running in a second terminal. Refresh `/pine/research`,
inspect your Pine, select **OpenRouter · free cloud models**, and read/check the
cloud-consent option. It sends source and goal to OpenRouter and its selected
upstream model provider. Historical test prices/results are not sent. Provider
privacy policies still apply.

Click **Draft rule changes**, review the diffs and select candidates, then start
research. Drafting makes one model request for one concise candidate with up to three small edits. Backtests, folds, stress tests and
replay run locally and do not call OpenRouter for every candidate.

## Model selection and limits

`openrouter/free` selects an available free model supporting the requested
structured output. Model availability, speed, quota and output quality vary;
it is not necessarily an OpenAI/ChatGPT model. To pin a particular free model,
set `ATOS_OPENROUTER_MODEL` to its full current `provider/model:free` ID. The
proposal records both the requested and returned model identity when supplied.

AMIS requests structured JSON and validates the result, Pine compatibility and
protected sizing dependencies before accepting a proposal. An unavailable
compatible endpoint, malformed/truncated output or refusal is an error, not a
successful strategy proposal. There is no automatic paid-model fallback.

- 401: check `OPENROUTER_API_KEY` on the backend.
- 402/403: check account/key limits, permissions and provider privacy settings.
- 404: no compatible free endpoint; choose an available `:free` model supporting
  structured output.
- 429: free quota/rate limit reached; wait before trying again.
- Provider failures/timeouts: retry later. AMIS does not loop requests or switch
  to a paid model to bypass them.

Quotas are controlled by OpenRouter and can change. Consult the official
[free-router guide](https://openrouter.ai/docs/guides/routing/routers/free-router)
and [limits](https://openrouter.ai/docs/api/reference/limits). Zero token pricing
does not mean unlimited requests or guaranteed availability.


AMIS requests a 1,024-token reasoning budget within the 9,000-token output
allowance using OpenRouter's `reasoning.max_tokens` control. Provider support
varies; this reduces reasoning exhaustion rather than guaranteeing completion.
See the official [reasoning controls](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens).
Draft progress and failures appear beside the button. An output-token-limit
error means the answer was truncated: narrow the goal or choose another compatible
`:free` model, then draft again. Increasing the research evaluation budget does
not change the model's drafting token budget. No incomplete JSON is executed.
