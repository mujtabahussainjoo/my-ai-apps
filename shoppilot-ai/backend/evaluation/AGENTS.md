# AGENTS.md — backend/evaluation/

Evaluation framework: datasets, evaluators, metrics, regression, reports.

## Rules

- Datasets are versioned YAML in `datasets/`; runs and results persist to DB.
- Evaluators are pure functions over run artifacts (testable, no I/O).
- Never evaluate with real customer data; use fixtures/datasets only.
- Regression runs must produce comparable reports (stable metric keys).
- Security probes (injection/jailbreak/PII leakage/cross-tenant) are
  first-class datasets — never optional.
- CI gate: regression thresholds (Phase 9) must not silently regress.
