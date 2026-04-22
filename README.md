# Ellory 2.0

**An autonomous AI engineering organization that turns raw product ideas into production-grade Next.js + shadcn/ui codebases.**

You give Ellory a product idea ("An app that helps roommates split bills fairly"). It debates, scopes, designs, bootstraps a real workspace, builds iteratively with live tools, critiques its own work, and returns a complete, runnable codebase as a ZIP — complete with architecture decision records and full reasoning history.

Ellory is built to solve the #1 problem with most AI coding tools: **outdated knowledge and hallucinated code**. It does this by executing real commands, using live MCP tools for up-to-date documentation and components, and enforcing quality gates at every stage.

## Purpose

Most AI coding assistants generate isolated snippets or first-draft code that quickly breaks.  
**Ellory generates coherent, production-ready systems** by mirroring how a real engineering team operates:

- It leaves **artifacts** (refined brief, strategic decisions, architecture proposals, critic feedback, implementation plan).
- It **executes** in a sandboxed workspace (real `create-next-app`, `shadcn init`, installs, builds).
- It **iterates** with feedback loops (Architect ↔ Critic, Code Generator → Reviewer).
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

### Primary MCP Servers
- **Context7** (by Upstash) — The documentation backbone. Provides version-specific, up-to-date docs and examples for Next.js, React, Tailwind, Supabase, and 1000+ other libraries. Agents are instructed to query it explicitly (often via "use context7" in prompts).
- **shadcn/ui MCP** — Browse, search, and install canonical components/blocks directly. Handles registry interactions and prevents hallucinated props or outdated component patterns.
- **Next.js MCP** (built-in to Next.js 16+ dev server + next-devtools-mcp) — Runtime introspection, route discovery, error diagnosis, and dev server context.

Additional tools:
- Filesystem operations (read/write/list files in the workspace)
- Safe Shell execution (run `pnpm install`, `pnpm build`, `npx shadcn@latest add ...`, etc.)
- Structured logging visible in terminal + streamed to UI

All tool calls are logged and become part of the project audit trail.

## Architecture & Pipeline

Ellory is implemented as a **LangGraph** stateful multi-agent graph with PostgreSQL persistence.

### Core Nodes (Agents)

1. **CEO** — Refines the raw idea, identifies target audience, key risks, suggested improvements, and scopes the project.
2. **Decision Engine** (runs 3× sequentially) — Makes the most important strategic/technical decisions one at a time (auth, data persistence, real-time needs, etc.). Each decision informs the next.
3. **Stack Bootstrapper** — Always bootstraps the fixed Next.js + shadcn + Tailwind stack in a fresh workspace:
   - Runs latest `create-next-app@latest`
   - Executes `pnpm dlx shadcn@latest init`
   - Connects MCP servers
   - Performs smoke tests
4. **Architect** ↔ **Critic** (up to 3 revisions) — Designs production-grade architecture. Critic only approves at ≥ 9/10 score and must address risks.
5. **Implementation Planner** — Breaks the approved architecture into ordered phases (Dependency Manifest → Data Models → Core Services → UI → Integration).
6. **Agentic Builder** — Tool-using agent (ReAct-style) that executes the plan file-by-file in the workspace, using MCP tools, shell, and Context7 for guidance. Handles revisions based on feedback.
7. **Consistency Fixer** — Static analysis across all generated files (imports, types, missing deps).
8. **Code Reviewer** — Final quality gate (≥ 8/10). Checks for security issues, startup blockers, best practices.

**Graph Flow Summary** (simplified):
```
START → CEO → Decision Engine (×3) → Stack Bootstrapper
→ Architect ⇄ Critic (loop until ≥9 or max revisions)
→ Implementation Planner → Agentic Builder → Consistency Fixer → Code Reviewer
→ END (or loop on code review failure)
```

State is fully checkpointed after every node using **LangGraph's AsyncPostgresSaver** (keyed by `thread_id`).

## Persistence & Artifacts

- **PostgreSQL** stores:
  - Project metadata
  - Refined idea, decisions, architecture proposals
  - Critic reviews, implementation plans
  - Code generation summaries
- Full file contents live on disk under `$WORKSPACE_ROOT/<project_id>/` (source of truth). LangGraph checkpoints store orchestration state only — node progress, decisions, plan structure, critic scores, revision counters — not file bodies.
- `/projects/{id}/code/download` endpoint streams a ZIP built directly from the on-disk workspace (excludes `node_modules`, `.next`, `.git`).
- Structured logging (Loguru + Rich) per run, with JSONL export for debugging.

## Project Structure

```
ellory/
├── apps/
│   ├── web/               # Next.js 16 UI: idea submission, live SSE streaming, project timeline, ZIP download
│   └── backend/           # FastAPI + LangGraph pipeline
│       ├── app/
│       │   ├── core/      # logger, llm, workspace, tools (fs, shell, mcp)
│       │   ├── graph/     # builder.py, nodes.py, state.py
│       │   ├── db/        # SQLAlchemy models + service
│       │   └── routers/   # API endpoints
│       └── migrations/
├── docker-compose.yml     # Postgres + pgAdmin
├── turbo.json
└── README.md
```

## Getting Started (Development)

See detailed setup in the repository (or run the bootstrap script from earlier conversations).

Key prerequisites:
- Node.js ≥ 18 + pnpm
- Python ≥ 3.12 + uv
- Docker (for Postgres and optional workspace sandbox)
- LLM API key (OpenAI recommended; LiteLLM compatible)
- Context7 API key (for MCP)

```bash
# Start DB
docker compose up -d

# Backend
cd apps/backend
uv sync
uv run uvicorn app.main:app --reload --port 8000

# Frontend
cd apps/web
pnpm install
pnpm dev
```

Open http://localhost:3000 to start generating.

## API

- `POST /generate` — Synchronous run
- `POST /generate/stream` — SSE streaming of node completions, tool calls, logs
- `GET /projects` / `GET /projects/{id}` — Project history + timeline
- `GET /projects/{id}/code/download` — Download ZIP

## Design Decisions & Philosophy

- **Opinionated where it matters** (frontend stack + tooling) → higher reliability.
- **Flexible where it adds value** (strategic decisions, backend choices, future multi-stack via Context7).
- **Execution over hallucination** — Real shell + MCP + sandbox is core.
- **Quality gates** — Critic (≥9) and Reviewer (≥8) prevent low-quality output.
- **Transparency** — Every decision, critique, tool call, and revision is logged and stored.
- **Logging first** — Structured, rich logging built in from day one for easy debugging and progress visibility.

Ellory is not just another code generator.  
It is a **full AI engineering team** that ships real software.

---

**Status**: Actively under development (fresh v2.0 rebuild with tooling-first approach).

Contributions, ideas, and feedback welcome. Let's build the most reliable autonomous engineering org possible.
```

This README is self-contained, decision-oriented, and gives any new contributor or user an instant understanding of **what** Ellory is, **why** the choices were made, **how** the system is organized, and **where** the power (MCP + execution loops) comes from.

You can drop this directly into your repo root (or tweak the intro if you want a more personal tone). Let me know if you'd like a shorter version, expanded "How it Works" section with Mermaid diagram, or any other adjustments!