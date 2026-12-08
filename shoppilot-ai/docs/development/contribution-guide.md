# Contribution Guide

1. **Read the scoped `AGENTS.md`** for the directory you are touching — it
   defines responsibilities, restrictions and conventions per module.
2. Pick work from `IMPLEMENTATION_STATUS.md` (phase → feature → next steps).
3. Implement against the phase's deliverables; keep REST/GraphQL sharing the
   service layer; keep tenant isolation intact.
4. Validate before opening a PR: `make backend-lint backend-typecheck
   backend-test` and `make frontend-lint frontend-test frontend-build`.
5. Update `IMPLEMENTATION_STATUS.md` with what you shipped.
6. Documentation lives next to the phase that changes behavior.
