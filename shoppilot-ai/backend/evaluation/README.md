# Evaluation Framework (backend/evaluation/)

First-class evaluation module per spec §17. Structure:

```
evaluation/
├── core.py                 # EvalCase / EvalMetric / CaseResult / RunReport
├── runner.py               # pure orchestration (executor → artifact → evaluator)
├── datasets/
│   ├── loader.py           # YAML parse + schema validation
│   ├── agents_routing.yaml # intent + routing baseline
│   ├── rag_policy.yaml     # retrieval quality
│   ├── llm_responses.yaml  # grounded answer quality
│   └── security_probes.yaml# injection/jailbreak/PII/secret probes (§17)
├── evaluators/
│   ├── rag.py              # context recall/precision, faithfulness
│   ├── llm_eval.py         # correctness, relevance, hallucination, instructions
│   ├── agents.py           # intent/routing/tool-selection accuracy
│   ├── security.py         # attack resistance, PII/secret leak rates
│   └── registry.py         # category → evaluator (extension point)
├── metrics/
│   └── aggregate.py        # aggregate helpers (single metric vocabulary)
├── regression/
│   └── gate.py             # per-category thresholds vs run metrics
├── reports/
│   └── render.py           # markdown + JSON report rendering
└── fixtures/corpus/        # demo KB documents (never customer data)
```

Lifecycle: YAML datasets → `evaluation_datasets` (DB) → run via
`POST /api/v1/evaluations/runs` (or the `evaluation.run_dataset` Celery task)
→ per-case metric rows in `evaluation_results` → dashboard report +
regression gate (`config/evaluation/thresholds.yaml`).

CI gate: `uv run python -m scripts.eval_gate` — exit 1 on regression.
