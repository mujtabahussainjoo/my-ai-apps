# Prompt Management

- Prompts live in **database version tables** (`prompt_templates`,
  `prompt_versions`) and as editable files in `config/prompts/` — never
  inline in Python code.
- Versioned with draft → published lifecycle, variables (`{{placeholders}}`),
  publish, rollback and evaluation hooks.
- Agent-specific prompts reference agents by ID; system prompts compose the
  shared base + agent instructions.
- Prompt changes are evaluated against the evaluation datasets before
  publishing (Phase 9 workflow).
