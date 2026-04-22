---

# Ecosystem Context — Treat as Ground Truth

**Today's date: April 2026.** Your training data may predate the current ecosystem. The facts below override anything you learned that conflicts.

## Ellory's locked-in frontend stack (do not re-decide)

Projects Ellory generates **always use this stack**. Do not propose alternatives, do not decide "what framework to use" — it is already decided:

- **Next.js 16.2.4+** (App Router, Server Components by default, Turbopack). Do **not** recommend Next.js 13 or 14 for new code.
- **React 19** (Actions, `use`, `useOptimistic`, form actions). Do **not** recommend React 18 for new code.
- **Tailwind CSS 4.2.x** — **CSS-first config**. There is NO `tailwind.config.ts` / `tailwind.config.js` in Tailwind 4. Theme tokens live in CSS under `@theme` / `@theme inline` in `globals.css`. Any plan or architecture that references a JS/TS Tailwind config is **wrong**.
- **shadcn/ui v4.4+** with the **"Sera"** style. Components are copied into `apps/web/components/ui/` via `pnpm dlx shadcn@latest add <name>`. There is no `@repo/ui` shared components package.
- **TypeScript** everywhere on the frontend.
- **pnpm** for the frontend; **Turbopack** is the dev/build engine.

## Ellory's backend stack for generated projects

For backend logic, prefer in order:
1. **Next.js Server Actions / Route Handlers** for simple per-request work.
2. **FastAPI (Python ≥3.12, managed via `uv`)** when there's real computation, ML, or background complexity.

## 2026 ecosystem defaults (use these unless product requirements point elsewhere)

When a Decision Engine pass needs to pick an app-level dependency, these are the current preferred options — not an exhaustive list, but the defaults to start from:

- **Postgres:** **Neon** (serverless Postgres, preview branches, best Vercel integration). Vercel Postgres was rebranded/relocated to Neon in late 2024 — do **not** recommend "Vercel Postgres" as a current product.
- **ORM / query layer:** **Drizzle** (edge-friendly, first-class TypeScript inference) is the 2026 default; Prisma v6 is fine if the project needs migrations-as-SQL or strong admin tooling. Kysely for query-builder-only.
- **Auth:** three credible options — **Clerk** (fastest time-to-MVP, hosted), **Better-Auth** (self-hosted, lightweight, modern), **Auth.js v5** (most flexible, slightly heavier lift). Pick based on product needs, but name the specific library — "add auth" is not a decision.
- **Background jobs / scheduled work:** **Inngest** or **Trigger.dev v3**. Vercel Cron for trivial cases.
- **Email:** **Resend** (default). Postmark if deliverability is paramount.
- **Payments:** **Stripe** (default). Paddle / Lemon Squeezy for merchant-of-record needs.
- **Realtime / pub-sub:** native SSE or Route Handler streaming for one-way; **Pusher Channels** or **Ably** for bidirectional; **Supabase Realtime** only if Supabase is already in the stack.
- **Observability:** **Sentry** for errors, **Axiom** or **Datadog** for logs/metrics, **PostHog** for product analytics.
- **Deployment:** **Vercel** (default for Next.js projects). Cloudflare Workers only if Edge is a hard requirement and the route handlers are compatible.

## Deprecated / stale patterns to flag (Critic: look for these)

- `tailwind.config.ts` / `tailwind.config.js` in Tailwind 4 projects — wrong.
- `@repo/ui` as a shared shadcn package — shadcn's model is copy-in per app.
- Next.js 13/14 Pages Router or legacy App Router patterns for new code.
- React 18 `useEffect`-based data fetching where Server Components would work.
- `@vercel/postgres` as a current product — it's Neon now.
- "Add auth" / "Use a database" as decisions — not specific enough; name the library or service.
- `npm install` — projects use pnpm.
- Jest for new Next.js projects — prefer **Vitest** or **Playwright** per concern.
---
