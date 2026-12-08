# Evaluation Framework

`backend/evaluation/` is a first-class module (Phase 9, spec §17):

| Category | Metrics | Evaluator |
|---|---|---|
| RAG | context recall, context precision, faithfulness | `evaluation/evaluators/rag.py` |
| LLM responses | answer correctness, answer relevance, hallucination rate, instruction following | `evaluation/evaluators/llm_eval.py` |
| Agents | intent accuracy, routing accuracy, tool selection accuracy, workflow completion | `evaluation/evaluators/agents.py` |
| Security | attack resistance (injection/jailbreak), PII leak rate, secret leak rate | `evaluation/evaluators/security.py` |

## Components

- **Datasets** — versioned YAML in `backend/evaluation/datasets/`
  (`agents_routing`, `rag_policy_retrieval`, `llm_response_quality`,
  `security_probe_baseline`). Loaded and schema-validated by
  `evaluation/datasets/loader.py`; synced into `evaluation_datasets` (DB) via
  `POST /api/v1/evaluations/datasets/sync`.
- **Runner** — `evaluation/runner.py`: pure orchestration (executor callable →
  artifact → evaluator). Case failures are isolated, never abort the run.
- **Executors** — `app/services/evaluation_service.py` binds the runner to the
  live app: chat categories execute real orchestration turns through
  `ChatService` (guardrails included; guardrail blocks become structured
  artifacts), the RAG category executes real hybrid retrieval.
- **Persistence** — one `EvaluationRun` per execution + one
  `EvaluationResult` row per case metric; report payload returned by the API
  (`POST /api/v1/evaluations/runs`, `GET /api/v1/evaluations/runs[/{id}]`).
  A Celery task `evaluation.run_dataset` (queue `evaluations`) runs the same
  flow in the worker.
- **Regression gate** — `evaluation/regression/gate.py` compares run metrics
  to `config/evaluation/thresholds.yaml` (per category, minimums + maximums
  for lower-is-better metrics). Verdicts persist in the run configuration and
  appear in the dashboard.
- **CLI gate** — `scripts/eval_gate.py` checks the latest completed run per
  dataset against the persisted gate; exit 1 on regression (deploy/CI hook).
- **Reports** — `evaluation/reports/render.py` (markdown + JSON).

## Rules

- Evaluators are pure functions over run artifacts (no I/O, deterministic
  token-overlap based) — reproducible offline, CI-safe.
- Datasets use fixtures only; never real customer data.
- Security probes are first-class cases, never optional.
- Threshold changes are explicit config commits, not silent regressions.
