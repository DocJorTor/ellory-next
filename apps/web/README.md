# Ellory — Web UI

Next.js 16 frontend for the Ellory autonomous engineering system.

## What this is

The web UI provides:
- Idea submission form that kicks off the Ellory pipeline
- Live SSE-streamed timeline showing each agent node as it runs (CEO → Decisions → Architect → Builder → etc.)
- Tool call log showing real filesystem/shell/MCP operations
- Project history browser
- ZIP download of the generated codebase

## Dev setup

From the repo root:

```bash
pnpm install
pnpm dev
```

Or run just this app:

```bash
cd apps/web
pnpm dev
```

Connects to the backend at `http://localhost:8000` by default. Start the backend first — see the root `README.md` for full setup instructions.
