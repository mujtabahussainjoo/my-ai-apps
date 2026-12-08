# Guardrails Architecture

Guardrails are independent, composable modules — never LLM-only. Policies are
configured per tenant from the admin dashboard and versioned.

## Stages

```mermaid
flowchart LR
    subgraph Input["1 · Input"]
        PI["Prompt injection"] --> JB["Jailbreak"]
        JB --> PII["PII detect/mask"]
        PII --> SP["Spam/abuse"]
        SP --> SZ["Size limits"]
    end
    subgraph Context["2 · Context"]
        TI["Tenant isolation"] --> CD["Customer authorization"]
        CD --> TB["Token budget"]
        TB --> DV["Untrusted doc validation"]
    end
    subgraph Tool["3 · Tool"]
        TS["Schema validation"] --> AU["AuthN/AuthZ"]
        AU --> OWN["Tenant ownership"]
        OWN --> BR["Business rules"]
        BR --> TO["Timeout + audit"]
    end
    subgraph Output["4 · Output"]
        OL["PII/secret leakage"] --> HC["Hallucination check"]
        HC --> PS["Schema/policy validation"]
        PS --> UF["Unsafe content filter"]
    end
```

## Design rules

1. **Deterministic first.** Regex/heuristic/schema checks run before any
   LLM-based detector; LLM detectors never carry authorization decisions.
2. **Fail closed.** A guardrail failure blocks the response (HTTP 400 with
   code `guardrail_blocked`) rather than passing content through.
3. **Every guardrail has tests.** `backend/tests/guardrails/*` mirrors the
   modules 1:1, including a security dataset of injection/jailbreak probes.
4. **Sensitive actions require confirmation.** Cancellation/refund tools
   return a pending-confirmation payload that the customer must confirm;
   ambiguous ownership triggers escalation to a human.

## Tool security

Every tool declares: input schema, required auth scope, tenant ownership
validator, execution timeout, retry policy (safe/idempotent only) and audit
logging. The registry refuses to execute unregistered or unauthorized tools —
the LLM can choose a tool, but never grant itself permission.
