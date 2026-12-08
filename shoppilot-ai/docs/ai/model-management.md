# Model Management

## Model registry

Every model is a database row: provider reference, model identifier,
temperature/top-p/max tokens, timeout, retries, streaming support, context
window, cost per input/output token, **purpose** and enabled flag.

## Purposes

`conversation` · `intent_classification` · `embedding` · `reranking` ·
`evaluation` · `summarization`

Defaults resolve: agent override → tenant purpose default → platform default
(`DEFAULT_LLM_PROVIDER` / `DEFAULT_LLM_MODEL`). No provider or model name is
hardcoded anywhere in agent code; agents receive clients via the provider
abstraction (`app/ai/providers/base.py`).

## Cost accounting

Token usage is recorded per LLM request (tenant, model, purpose) and priced
using the configured per-token costs to produce the dashboard cost metrics.
