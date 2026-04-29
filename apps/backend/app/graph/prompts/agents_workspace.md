# Ellory workspace — stack rules

This file is the authoritative reference for every agent working in this workspace.
Read it before writing any code. All rules here are **non-negotiable** for this stack.

---

## Locked stack

| Layer | Choice | Notes |
|---|---|---|
| Framework | Next.js 16 — **App Router only** | No Pages Router (`pages/`, `getServerSideProps`, `_app.tsx`) |
| Language | TypeScript — strict mode | No `any` to dodge type errors |
| UI | React 19 | Use React 19 APIs (`use()`, `useActionState`); avoid React 18 idioms |
| Styling | Tailwind CSS 4 — **CSS-first** | Config lives in `app/globals.css` under `@theme` — see below |
| Components | shadcn/ui | Primitives in `components/ui/`; compose with `variant`/`size` props |
| Package manager | pnpm | Never use `npm install` or `yarn add` |

---

## Next.js App Router — hard rules

### Client Component directive (`"use client"`)

These files **must** have `"use client"` as their very first line or the build will crash:

- **`app/global-error.tsx`** — replaces the root layout when the app throws at the top level. No Provider is mounted above it, so `useContext` and every hook that reads context will throw `TypeError: Cannot read properties of null`. Content must be completely self-contained: plain HTML/CSS only, no shadcn components, no custom hooks.
- **`app/error.tsx`** — Next.js enforces `"use client"` at build time for all error boundaries.

`app/not-found.tsx` and `app/loading.tsx` are Server Components by default. Add `"use client"` only if they need hooks; otherwise keep them server-side.

### Diagnosing `TypeError: Cannot read properties of null (reading 'useContext')`

This error during `pnpm build` prerendering of `_global-error`, `_not-found`, or `_error` means a file is calling `useContext` (directly or via an imported component) without a Provider in scope.

**Diagnosis steps:**
1. Check whether the file shown in the stack trace has `"use client"` as its first line.
2. If it does have `"use client"`, inspect its imports — one of them is calling `useContext`. Replace that import with a static JSX fallback (no hooks, no shadcn Providers).
3. Do **not** add `try/catch`, suppress the error, or remove the file.

### Server vs. Client Components

- Server Components: fetch data with `async/await` directly — no `useEffect`, no SWR.
- Client Components: use SWR, React Query, or `fetch` inside `useEffect`.
- Never call `useEffect` in a Server Component — it doesn't exist there.
- Never import `"server-only"` modules into Client Components.

### Route conventions

- `app/page.tsx` — route page (Server Component by default)
- `app/layout.tsx` — layout wrapper
- `app/loading.tsx` — Suspense fallback (Server Component unless hooks needed)
- `app/error.tsx` — error boundary (`"use client"` required)
- `app/not-found.tsx` — 404 page
- `app/global-error.tsx` — root-level crash boundary (`"use client"` required; no Providers)

---

## Tailwind CSS 4 — CSS-first config

Tailwind 4 uses **no JavaScript config file**. All theme customisation lives in `app/globals.css`:

```css
@import "tailwindcss";

@theme {
  --color-brand: oklch(55% 0.2 250);
  --font-sans: "Inter", sans-serif;
}
```

- **No `tailwind.config.ts` or `tailwind.config.js`** — delete it if you see one.
- **No `tailwindcss-animate`** — that's a Tailwind 3 plugin; it won't work here. Note: `tw-animate-css` is **different** — it is installed by `shadcn init` and is correct for Tailwind 4. Do NOT remove it.
- `@apply` is allowed in component files but prefer utility classes.

### Allowed color tokens (shadcn palette)

Only use tokens that are defined in `app/globals.css`. The standard shadcn set:

`bg-background`, `bg-foreground`, `bg-card`, `bg-card-foreground`, `bg-popover`, `bg-primary`, `bg-primary-foreground`, `bg-secondary`, `bg-secondary-foreground`, `bg-muted`, `bg-muted-foreground`, `bg-accent`, `bg-accent-foreground`, `bg-destructive`, `bg-destructive-foreground`, `bg-border`, `bg-input`, `bg-ring`

And their `text-*` / `border-*` equivalents.

**Do NOT use invented colors**: `bg-water-500`, `text-cyan-600`, `from-brand-primary`, `border-purple-300` — these either don't exist or break the palette.

---

## shadcn/ui — composition rules

- Installed components live in `components/ui/`. Run `ls components/ui/` before assuming a component is present.
- Use `variant` and `size` props to customise. If no variant fits, add one in `button.tsx` via `cva` — do **not** pile 10 utility classes onto `className` to rebuild the component from scratch.
- **Raw HTML elements are banned when the shadcn primitive is installed**: no `<button>` when `Button` is available, no `<input>` when `Input` is available, no `<select>` when `Select` is available.

---

## Anti-patterns — never produce these

| Pattern | Why banned |
|---|---|
| `hover:scale-105 active:scale-95` on buttons | Playful bounce; real products don't ship this |
| `bg-gradient-to-r bg-clip-text text-transparent` headlines | Cliché AI-slop |
| `text-7xl font-black` decorative numbers | Hero sizes only when the number IS the product |
| `shadow-2xl` on buttons | Use `shadow-sm`, `shadow-md`, or none |
| Emoji in UI chrome (buttons, badges, labels) | Use lucide-react icons |
| `flex flex-col items-center justify-center min-h-screen` on product pages | Product pages are grids, not centered columns |
| `@ts-ignore` / `eslint-disable` | Fix the root cause instead |
| `console.log` left in production code | Remove before shipping |
| `pages/` directory or `getServerSideProps` | App Router only |
