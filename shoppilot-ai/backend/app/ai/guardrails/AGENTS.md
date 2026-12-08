# AGENTS.md — backend/app/ai/guardrails/

Input, context and output guardrails as independent, composable modules.

## Rules

- Deterministic checks first (regex/heuristic/schema); LLM-based detectors
  never carry authorization decisions.
- Fail closed: `GuardrailBlockedError` — never pass blocked content through.
- Every module is standalone and reusable; policies come from tenant
  configuration (DB), not code constants.
- 1:1 test coverage in `backend/tests/guardrails/`, including injection and
  jailbreak probe datasets.
- Never log raw flagged customer content; log the verdict + reason codes.
