# AGENTS.md — frontend/

Two independent Next.js applications:

- `admin-dashboard/` — enterprise administration console
- `chat-widget/` — embeddable customer assistant

Shared rules:

1. No backend business logic in Next.js — both apps are API clients only.
2. All server state through TanStack Query; forms via React Hook Form + Zod.
3. Never expose secrets; only `NEXT_PUBLIC_*` values reach client bundles.
4. TypeScript strict; ESLint must pass; components accessible and responsive.
5. Every page implements loading, empty and error states — no dead buttons,
   no hardcoded fake metrics.
6. Validate: `npm run lint && npm run typecheck && npm run test && npm run build`.
