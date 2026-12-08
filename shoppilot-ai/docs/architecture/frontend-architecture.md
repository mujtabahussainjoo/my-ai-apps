# Frontend Architecture

Two independent Next.js applications share no build-time code:

| App | Path | Purpose |
|---|---|---|
| Admin Dashboard | `frontend/admin-dashboard` | Enterprise SaaS console for platform administrators |
| Chat Widget | `frontend/chat-widget` | Embeddable customer-facing assistant (Phase 8) |

## Admin dashboard stack

- **Next.js (App Router)** + **React 19** + **TypeScript**
- **Tailwind CSS** with a design-token theme (light/dark)
- **shadcn/ui** component primitives (Phase 6 adds them as they are used)
- **TanStack Query** for all server state (no duplicated caches)
- **Zustand** for cross-component client state
- **React Hook Form + Zod** for forms and schema validation
- **Recharts** for analytics visualizations
- **Vitest** unit tests, **Playwright** E2E

## Rules

1. **No backend business logic in Next.js.** The dashboard is a pure client of
   the FastAPI API. Nothing but transport + rendering.
2. **`src/lib/api.ts` is the single transport layer.** Components never call
   `fetch` directly; they use hooks built on TanStack Query.
3. **Server components by default.** Client components (`"use client"`) only
   where interactivity is required.
4. **No secrets in the browser.** Only `NEXT_PUBLIC_*` values reach client
   bundles. API keys are stored server-side (encrypted) and never rendered.
5. **Every page must have real states** — loading skeletons, empty states,
   error states — driven by the query layer, never placeholders.
