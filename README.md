# Ellory 2.0

**An autonomous AI engineering organization that turns raw product ideas into production-grade Next.js + shadcn/ui codebases.**

You give Ellory a product idea ("An app that helps roommates split bills fairly"). It debates, scopes, designs, bootstraps a real workspace, builds iteratively with live tools, critiques its own work, and returns a complete, runnable codebase — complete with architecture decision records and full reasoning history.

Ellory is built to solve the #1 problem with most AI coding tools: **outdated knowledge and hallucinated code**. It does this by executing real commands, using live MCP tools for up-to-date documentation and components, and enforcing quality gates at every stage.

## Purpose

Most AI coding assistants generate isolated snippets or first-draft code that quickly breaks.  
**Ellory generates coherent, production-ready systems** by mirroring how a real engineering team operates:

- It leaves **artifacts** (refined brief, strategic decisions, architecture proposals, critic feedback, implementation plan).
- It **executes** in a sandboxed workspace (real `create-next-app`, `shadcn init`, installs, builds).
- It **iterates** with feedback loops (Architect ↔ Critic, Builder → Reviewer).
- It stays **grounded** using live tools instead of stale training data.

The result: high-quality, consistent Next.js applications that actually compile and run.

## Why This Specific Stack (Opinionated Gold Path)

We deliberately moved away from full stack flexibility in v2.0. Choosing arbitrary frameworks often led to outdated patterns because the LLM lacked live tooling and execution feedback for less-supported stacks.

**Locked-in frontend stack (as of April 2026):**

- **Next.js 16.2.4+** (App Router, React 19, TypeScript, Turbopack) — Mature, AI-friendly, excellent MCP support.
- **Tailwind CSS 4.2.x** — Lightning-fast Oxide engine, CSS-first config, zero-config setup.
- **shadcn/ui v4.4+** — Copy-paste components with full CLI/MCP support. New "Sera" style and `shadcn apply` make it even more agent-friendly.
- **TypeScript** everywhere.

**Backend options** remain pragmatic:
- Next.js Server Actions / API Routes for simple cases.
- FastAPI (Python) for heavier backend logic when needed.

**Why this combination?**
- Richest ecosystem of MCP tools and agent-optimized workflows in 2026.
- shadcn/ui + Next.js has official/strong MCP support for component discovery, installation, and runtime introspection.
- Eliminates version drift and hallucination for the most common modern web app use cases.
- Still allows evolution — the architecture makes it straightforward to add multi-stack support later via Context7.

This focus dramatically increases success rate, code quality, and development speed while preserving the spirit of "build whatever makes sense" through strong strategic decision-making earlier in the pipeline.

## Tooling & Live Grounding (The Anti-Cutoff Layer)

Ellory uses the **Model Context Protocol (MCP)** + filesystem/shell execution to stay current:

### Active MCP Servers
- **Context7** (by Upstash) — The documentation backbone. Provides version-specific, up-to-date docs and examples for Next.js, React, Tailwind, Supabase, and 1000+ other libraries. Agents are instructed to query it explicitly (often via "use context7" in prompts).

### Additional tools
- Filesystem operations (read/write/list files in the workspace)
- Safe shell execution (run `pnpm install`, `pnpm build`, `npx shadcn@latest add ...`, etc.)
- Structured logging visible in terminal + streamed to UI

All tool calls are logged and become part of the project audit trail.

> **Planned:** shadcn/ui MCP (component registry browsing/install) and Next.js dev server MCP (runtime introspection) are on the roadmap — see `TODO.md`.

## Architecture & Pipeline

Ellory is implemented as a **LangGraph** stateful multi-agent graph with PostgreSQL persistence.

### Core Nodes (Agents)

**Planning phase:**
1. **CEO** — Refines the raw idea, identifies target audience, key risks, and scopes the project.
2. **Decision Engine** (loops up to 3×) — Makes the most important strategic/technical decisions one at a time (auth, data persistence, real-time needs, etc.). Each decision informs the next.
3. **Researcher** — Fans out parallel Context7 queries to pull live docs for the chosen stack into state; injects them into downstream prompts.
4. **Architect** ↔ **Critic** (up to 3 revisions) — Designs production-grade architecture. Critic only approves at ≥ 9/10 and must address all risks.
5. **Planner** — Breaks the approved architecture into ordered build phases (Dependency Manifest → Data Models → Core Services → UI → Integration).

**Setup phase:**
6. **GitHub Setup** — Creates the GitHub repo (optional; skipped if `GITHUB_TOKEN` is unset).
7. **Stack Researcher** — Pulls final stack-specific context (package versions, config patterns) from Context7 immediately before bootstrapping.
8. **Design Director** — Establishes the visual design language (color palette, typography, component style) that the builder will follow.
9. **Stack Bootstrapper** — Deterministic shell runner: `create-next-app@latest`, `shadcn init`, vitest setup, smoke tests. No LLM calls.

**Build phase (TDD loop):**
10. **Test Writer** — Writes failing tests for the MVP before any implementation code is written.
11. **Agentic Builder** — Tool-using ReAct agent that implements the plan phase-by-phase in the workspace, using shell and Context7. Loops until all phases are done.
12. **Consistency Fixer** — Runs `tsc --noEmit` + `pnpm lint` in a loop (≤ 3 passes), spawning a ReAct subagent per pass to fix errors.
13. **Code Reviewer** — Final quality gate (≥ 8/10). Checks security, startup blockers, best practices. Loops back to Agentic Builder on failure (up to 3 cycles).
14. **Docs Writer** — Generates a `README.md` and `AGENTS.md` inside the generated project workspace.

**Progressive upgrade loop:**
15. **Product Manager** — Decides what feature to build next based on the approved architecture. Exits when all features are shipped.
16. **Feature Test Writer** — Writes tests for the next feature before implementation.
17. **Feature Builder** — Implements the feature, then hands back to Consistency Fixer.

### Graph Flow

```
START → CEO → Decision Engine (loops ×3) → Researcher
      → Architect ⇄ Critic (loop until ≥9 or max revisions)
      → Planner → GitHub Setup → Stack Researcher → Design Director → Stack Bootstrapper
      → Test Writer → Agentic Builder (per-phase loop)
      → Consistency Fixer (multi-pass loop) → Code Reviewer
      → (fix loop: Code Reviewer → Agentic Builder → Consistency Fixer → Code Reviewer)
      → Docs Writer → Product Manager
      → (upgrade loop: Product Manager → Feature Test Writer → Feature Builder → Consistency Fixer → Product Manager)
      → END
```

State is fully checkpointed after every node using **LangGraph's AsyncPostgresSaver** (keyed by `thread_id`).

## Persistence & Artifacts

- **PostgreSQL** stores:
  - Project metadata
  - Refined idea, decisions, architecture proposals
  - Critic reviews, implementation plans
  - Code generation summaries and review scores
- **Disk** (`$WORKSPACE_ROOT/<project_id>/`) is the source of truth for generated file contents. LangGraph checkpoints store orchestration state only — node progress, decisions, plan structure, critic scores, revision counters — not file bodies.
- Structured logging (Loguru + Rich) per run.

## Project Structure

```
ellory-next/
├── apps/
│   ├── web/               # Next.js 16 UI: idea submission, live SSE streaming, project timeline
│   └── backend/           # FastAPI + LangGraph pipeline
│       ├── app/
│       │   ├── core/      # settings, logger, llm client, checkpointer
│       │   ├── graph/     # builder.py (graph definition), state.py, nodes/, prompts/
│       │   ├── db/        # SQLAlchemy models + service layer
│       │   ├── routers/   # API endpoints (generate, projects, tools)
│       │   ├── services/  # GitHub + git integrations
│       │   └── tools/     # fs, shell, workspace, mcp tools
│       └── migrations/    # Alembic DB migrations
├── docker-compose.yml     # Postgres + pgAdmin
├── turbo.json
└── README.md
```

## Getting Started (Development)

### Prerequisites

- Node.js ≥ 18 + pnpm
- Python ≥ 3.12 + [uv](https://docs.astral.sh/uv/)
- Docker (for Postgres)
- An LLM API key (OpenAI, Anthropic, or any LiteLLM-compatible provider)
- A [Context7](https://context7.com) API key

### 1. Start the database

```bash
docker compose up -d
```

### 2. Configure the backend

```bash
cp apps/backend/.env.example apps/backend/.env
```

Edit `apps/backend/.env` and set at minimum:

```
LLM_MODEL=openai/gpt-4o-mini     # or anthropic/claude-opus-4-7, etc.
OPENAI_API_KEY=sk-...             # whichever provider your model needs
CONTEXT7_API_KEY=ctx7sk-...
```

Optional (enables GitHub repo creation):
```
GITHUB_TOKEN=ghp_...
GITHUB_OWNER=your-github-username
```

### 3. Start the backend

```bash
cd apps/backend
uv sync
uv run uvicorn app.main:app --port 8000
```

### 4. Start the frontend

```bash
cd apps/web
pnpm install
pnpm dev
```

Open http://localhost:3000 to start generating.

## API

- `POST /generate` — Synchronous run (waits for completion)
- `POST /generate/stream` — SSE streaming of node completions, tool calls, logs
- `POST /projects/{id}/resume/stream` — Resume a checkpointed run from its last node
- `GET /projects` / `GET /projects/{id}` — Project history + artifacts
- `GET /projects/{id}/features` — Feature list for the progressive upgrade loop
- `GET /projects/{id}/checkpoint` — Raw LangGraph checkpoint state

## Design Decisions & Philosophy

- **Opinionated where it matters** (frontend stack + tooling) → higher reliability.
- **Flexible where it adds value** (strategic decisions, backend choices, future multi-stack via Context7).
- **Execution over hallucination** — Real shell + MCP + sandbox is core.
- **Quality gates** — Critic (≥9) and Reviewer (≥8) prevent low-quality output.
- **TDD** — Tests are written before implementation code so the builder has a concrete target.
- **Transparency** — Every decision, critique, tool call, and revision is logged and stored.
- **Logging first** — Structured, rich logging built in from day one for easy debugging and progress visibility.

Ellory is not just another code generator.  
It is a **full AI engineering team** that ships real software.

---

**Status**: Actively under development (v2.0 rebuild with tooling-first approach).

Contributions, ideas, and feedback welcome.
