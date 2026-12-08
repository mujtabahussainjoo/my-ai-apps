# Fine-tuning (backend/finetuning/)

ShopPilot does not run training itself — it **prepares the data** and
**tracks external runs** (e.g. OpenAI fine-tuning API).

```
finetuning/
├── __init__.py          # façade (DatasetExporter, RunRegistry, redact_text)
├── dataset_export.py    # tenant-scoped JSONL export (chat format)
├── runs.py              # JSON-file run registry (runs.json)
├── export/              # generated datasets (git-ignored output)
└── README.md
```

## Dataset export

`POST /api/v1/finetuning/datasets/export` (limit ≤ 2000):

- source: the tenant's own conversations (customer → user, assistant →
  assistant), newest first, only complete exchanges
- optional deterministic policy Q&A pairs from the evaluation fixture corpus
- output: OpenAI fine-tune chat format JSONL under `finetuning/export/`
- safety: PII was masked at ingestion by guardrails; a second redaction pass
  strips secret-shaped tokens on export (defense in depth)
- tenant-scoped — never exports another tenant's data

## Run tracking

`GET/POST /finetuning/runs`, `PATCH/DELETE /finetuning/runs/{id}` — registry
of external runs (name, base model, provider, dataset, status:
registered → training → succeeded/failed/cancelled, external job id, notes).

**Promotion is explicit**: a fine-tuned model goes live only when the admin
registers it in AI Providers → Models (never automatically).

## Admin UI

Dashboard → **Fine-tuning** page: export button, dataset list (records +
size), run registration form, run list with status transitions
(`→ training`, `→ succeeded`).
