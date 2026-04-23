# Ellory — TODO

Snapshot: 2026-04-22. Tracks what's left to build and polish. See `README.md` for the overall vision and `/home/brendan/.claude/plans/review-the-readme-md-and-sprightly-spring.md` for the original phased plan.

## Done so far (quick context)

- **Phase 0 + 1:** monorepo foundation, FastAPI + Pydantic Settings + async psycopg, Alembic, Tailwind 4 + shadcn (Sera-style config) in `apps/web`, CEO → `/generate` end-to-end.
- **Phase 2:** `AsyncPostgresSaver` checkpointer, `/generate/stream` SSE, live timeline UI, resume-by-thread_id.
- **Phase 3 — COMPLETE.** Full 10-node pipeline shipped:
  - CEO → Decision Engine ×3 → Researcher → Architect ⇄ Critic (≤3 revs, quality gate ≥9) → Planner → Stack Bootstrapper → Agentic Builder → Consistency Fixer → Code Reviewer → END
  - Agentic Builder writes real files across 4-6 phases using fs/shell/Context7 tools
  - Consistency Fixer runs `tsc --noEmit` + `pnpm lint` in a loop (≤3 passes), spawns a ReAct subagent per pass to fix errors
  - Code Reviewer reads 15 key files + runs tsc/lint/build, produces structured `CodeReview` with score, specific required_fixes, security concerns, antipatterns
- **Phase 4 — tooling foundation + researcher:**
  - `Workspace` path-traversal guard, `fs_tools_for` returning error dicts (no raising), sandboxed `run_shell` with argv-only + allowlist + timeout + scrubbed env + kill-process-group + concurrency semaphore
  - Context7 MCP via `langchain-mcp-adapters` stdio with process-lifetime **LRU cache** (512 entries)
  - `_sanitize_overescaped` write-time hook catches `\"` double-escape leaks from LLM output
  - Researcher node picks 3-8 Context7 queries, fans them out in parallel, injects live docs into Architect / Critic / Planner / Builder / Fixer prompts
  - BUILDER_LLM_MODEL env override so reasoning-mode Grok (which needs `/v1/responses`) isn't used for the Builder's multi-turn tool conversations

---

## Remaining — Phase 3 polish (refinements on shipped nodes)

### [ ] Loopback from Code Reviewer → Fixer on not-approved
Currently the Reviewer is terminal; the run ends with `approved: false` + required_fixes listed but nothing acts on them. Next iteration:
- [ ] On `approved: false` AND `len(code_reviews) < MAX_REVIEW_LOOPS (2)`, route back to `consistency_fixer` with the reviewer's `required_fixes` injected into state
- [ ] Extend `fixer.md` to honor `code_review_required_fixes` list alongside tsc/lint output
- [ ] Frontend: timeline shows `Reviewer → Fixer → Reviewer` loop rows

### [ ] Parse `tsc --noEmit` + `pnpm lint` diagnostics into structured errors
Fixer currently passes raw stdout to its subagent. Structured parsing would let us:
- [ ] Group errors by file and only read the failing file
- [ ] Short-circuit passes that have zero real errors (lint warnings ≠ errors)
- [ ] Surface per-error status in the Fixer pass entry

### [ ] Multi-perspective Critic (security / UX / infra)
Currently one Critic reviews the architecture. Could fan out to three parallel critics for richer feedback. Phase 3 polish — defer until we see concrete misses.

### [ ] Structured summary template for Fixer final AI message
Fixer passes come back with `final_summary` often empty after `**Files touched:**`. Tighten prompt with a one-line-per-fix template.

---

## Remaining — Phase 5 (artifacts & UX polish)

### [ ] Project history + detail endpoints
- [ ] `GET /projects` — paginated list (id, title, status, created_at, latest_review_score)
- [ ] `GET /projects/{id}` — all artifacts joined (refined_idea, decisions, proposals, critic_reviews, plan, bootstrap_log, build_log, fixer_passes, code_reviews)
- [ ] Frontend routes `/projects` and `/projects/[id]` with full timeline + all cards

### [ ] ZIP download of generated workspace
- [ ] `GET /projects/{id}/code/download` — streams a ZIP built from `$WORKSPACE_ROOT/<id>/` on disk (**do NOT assemble from memory** — see `feedback_persistence_model.md`)
- [ ] Exclude `node_modules`, `.next`, `.git`, `.turbo`
- [ ] Use `zipfile.ZipFile` in a background thread with an async generator response
- [ ] Frontend: download button on project detail page; warn if build did not pass

### [ ] Architecture Decision Records view
- [ ] Render decisions + approved architecture + code review as browsable ADRs on the project detail page

---

## Remaining — Phase 4 hardening

### [ ] Next.js dev MCP integration
- Currently we only use Context7 for live docs. Next.js 15+ ships a dev-server MCP (`next-devtools-mcp`) that exposes routes, build errors, runtime introspection
- [ ] After Stack Bootstrapper completes, spawn `pnpm dev` in a long-running subprocess (not via our shell tool — use `asyncio.create_subprocess_exec` directly, manage lifecycle on the Workspace)
- [ ] Connect a per-project MCP client over HTTP/SSE to the Next.js dev endpoint
- [ ] Expose those tools to Builder / Fixer / Reviewer for this project only
- [ ] Terminate dev server on pipeline completion
- [ ] `_route_after_bootstrap` waits for "dev ready" signal before Builder starts

### [ ] Docker shell driver
Currently **local-subprocess-only** with binary allowlist. Before exposing Ellory publicly:
- [ ] Build `ellory/builder:node22` image (node 22, pnpm, uv, git, minimal GNU coreutils)
- [ ] `ELLORY_SHELL_DRIVER=docker` path in `app/tools/shell.py` — exec inside container with `--network=bridge --cpus 2 --memory 2g --pids-limit 512`, workspace bind-mounted read-write
- [ ] Add `docker` to the allowlist **only** in unrestricted mode

### [ ] Tool-call audit log
- [ ] DB table `tool_calls` (project_id, node_name, tool_name, cmd/args JSONB, stdout/stderr previews, exit_code, duration_ms, created_at)
- [ ] Emit rows from `run_shell` and from each Context7 tool invocation
- [ ] Frontend: per-project audit view

### [ ] MCP scale-up
- [ ] **shadcn/ui MCP** — once the Builder is installing components, wire it up so the Builder can browse / search / install components directly instead of shelling out to `pnpm dlx shadcn add`
- [ ] Persistent MCP session (currently every `tool.ainvoke()` spawns a fresh `npx` subprocess — cache hits bypass this but misses pay ~1-2s). Investigate sharing one MCP session across queries in a single request

### [ ] Context7-driven stack context refresh
- Move the hardcoded list in `apps/backend/app/graph/prompts/stack_context.md` to a Context7-driven refresh. On lifespan start, query Context7 for current versions of the locked-stack libraries, regenerate the context dynamically. Removes the last staleness vector.

---

## Known small issues & cleanups

- [ ] **Planner occasionally emits near-empty `tailwind.config.ts`**. Cosmetic since the real config is in `globals.css`. Tighten planner prompt.
- [ ] **Empty PNG files** from Builder trying to write binary (icons) through text-only `write_file`. Needs a `download_file(url, path)` tool or an explicit instruction to skip binary assets in the plan.
- [ ] **`lucide-react: ^1.8.0`** showed up once in a generated `package.json`. Might be a `shadcn init` default in the bootstrapped project — verify and override in Builder prompt if it's a pattern.
- [ ] **`setLastTimelineStateOn`** helper in `apps/web/app/page.tsx` is unused — delete.
- [ ] **Closure-state counters** in `handleSubmit` (decisionIter, architectIter, etc.) could be `useRef` for safety against mid-stream re-renders.
- [ ] **Debug log lines in `researcher.py`** still at INFO — drop to DEBUG or strip now that we know it works.
- [ ] **Error-path persistence** — if the graph raises mid-run, we mark project/run failed but don't currently persist partial artifacts. Persist-on-every-node-update would be more robust.
- [ ] **`WORKSPACE_ROOT`** resolves to `apps/backend/.ellory-workspaces/` when running from the backend directory. Consider defaulting to repo root so workspaces live next to the repo, not inside a subproject.
- [ ] **Fixer final_summary often empty** after a header line. Prompt template fix.
- [ ] **Code Reviewer runs `pnpm build` on every invocation** — currently costs 30-60s per run. Could cache the build result in state and skip if nothing changed since the Fixer's final pass.

---

## Open design questions

- [ ] **Parallel Builder phases** — phases often don't depend on each other (Data Models + UI scaffolding can run concurrently). LangGraph's `Send` API supports this. Worth exploring once we have more runs to measure total token cost.
- [ ] **Rerun / resume failed runs** — we have checkpointer resume but no UI for it. Surface "Retry from last successful node" on project detail once Phase 5 lands.
- [ ] **Model-tier split** — reasoning model for strategic nodes (CEO / Decisions / Architect / Critic / Reviewer), non-reasoning for Builder / Fixer (multi-turn tool use). Already half-implemented via `BUILDER_LLM_MODEL`; could formalize further.

---

## Observability wishlist (post-MVP)

- [ ] Per-node token + cost accounting (propagate from LiteLLM into the DB)
- [ ] Prometheus metrics endpoint for node duration / success rate
- [ ] Structured JSONL logs rotated to disk per day (currently all at `/tmp/ellory-logs/`)
