"""Stack Bootstrapper — deterministic shell runner.

No LLM calls. Emits literal argv commands to create the locked Ellory
frontend scaffold (Next.js 16 + Tailwind 4 + shadcn/ui + TypeScript +
Turbopack + pnpm) inside the project workspace. Every step's result is
captured in state.bootstrap_log for the Agentic Builder to inspect.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from app.core.logger import log_node_end, log_node_start, logger
from app.core.settings import get_settings
from app.graph.state import ElloryState
from app.tools.shell import ShellToolError, run_shell
from app.tools.workspace import Workspace

# The canonical AGENTS.md template lives alongside the other prompts so edits
# to stack rules only need to happen in one place.
_AGENTS_MD_TEMPLATE = (
    Path(__file__).parent.parent / "prompts" / "agents_workspace.md"
).read_text(encoding="utf-8")

NODE = "stack_bootstrapper"

_PREVIEW_CHARS = 800


def _entry(step: str, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "step": step,
        "cmd": result["cmd"],
        "exit_code": result["exit_code"],
        "stdout": result["stdout"][:_PREVIEW_CHARS],
        "stderr": result["stderr"][:_PREVIEW_CHARS],
    }


def _err_entry(step: str, cmd: list[str], exc: Exception) -> dict[str, Any]:
    return {
        "step": step,
        "cmd": cmd,
        "exit_code": -1,
        "stdout": "",
        "stderr": f"{type(exc).__name__}: {exc}"[:_PREVIEW_CHARS],
    }


async def stack_bootstrapper_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    workspace = Workspace(thread_id)
    workspace.ensure_exists()
    log: list[dict[str, Any]] = []

    # 1. Sanity — node + pnpm reachable.
    for cmd in (["node", "--version"], ["pnpm", "--version"]):
        try:
            result = await run_shell(cmd, workspace, timeout_s=30)
            log.append(_entry("sanity", result))
            if result["exit_code"] != 0:
                err = f"sanity {cmd} exit {result['exit_code']}"
                log_node_end(NODE, thread_id, duration=time.monotonic() - started, steps=len(log))
                return {"bootstrap_log": log, "errors": [f"stack_bootstrapper: {err}"]}
        except Exception as exc:
            log.append(_err_entry("sanity", cmd, exc))
            log_node_end(NODE, thread_id, duration=time.monotonic() - started, steps=len(log))
            return {"bootstrap_log": log, "errors": [f"stack_bootstrapper.sanity: {exc}"]}

    # 2. create-next-app — the heavy lift. `.` = current dir (workspace root).
    #    Locked flags per Ellory's committed stack.
    create_cmd = [
        "pnpm", "create", "next-app@latest", ".",
        "--ts",
        "--tailwind",
        "--eslint",
        "--app",
        "--use-pnpm",
        "--turbopack",
        "--import-alias", "@/*",
        "--empty",
        "--yes",
    ]
    try:
        result = await run_shell(create_cmd, workspace, timeout_s=600)
        log.append(_entry("create_next_app", result))
        if result["exit_code"] != 0:
            err = f"create-next-app exit {result['exit_code']}"
            log_node_end(NODE, thread_id, duration=time.monotonic() - started, steps=len(log))
            return {"bootstrap_log": log, "errors": [f"stack_bootstrapper: {err}"]}
    except Exception as exc:
        log.append(_err_entry("create_next_app", create_cmd, exc))
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, steps=len(log))
        return {"bootstrap_log": log, "errors": [f"stack_bootstrapper.create_next_app: {exc}"]}

    # 2b. Patch next.config.ts to set turbopack.root to the workspace directory.
    #     Without this, Next.js detects multiple lockfiles (the workspace's pnpm-lock.yaml
    #     alongside any parent-dir lockfile) and warns about an incorrect inferred root.
    next_config_content = """\
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  turbopack: {
    root: __dirname,
  },
};

export default nextConfig;
"""
    try:
        next_config_path = workspace.root / "next.config.ts"
        next_config_path.write_text(next_config_content, encoding="utf-8")
        log.append({
            "step": "patch_next_config",
            "cmd": ["write", "next.config.ts"],
            "exit_code": 0,
            "stdout": "Set turbopack.root = __dirname",
            "stderr": "",
        })
    except Exception as exc:
        log.append(_err_entry("patch_next_config", ["write", "next.config.ts"], exc))
        logger.warning(f"stack_bootstrapper.patch_next_config: {exc} (non-fatal)")

    # 2c. Write AGENTS.md — the canonical stack rules all agents reference.
    #     create-next-app generates a stub; overwrite it with our comprehensive template.
    try:
        (workspace.root / "AGENTS.md").write_text(_AGENTS_MD_TEMPLATE, encoding="utf-8")
        log.append({
            "step": "write_agents_md",
            "cmd": ["write", "AGENTS.md"],
            "exit_code": 0,
            "stdout": "Stack rules written to AGENTS.md",
            "stderr": "",
        })
    except Exception as exc:
        log.append(_err_entry("write_agents_md", ["write", "AGENTS.md"], exc))
        logger.warning(f"stack_bootstrapper.write_agents_md: {exc} (non-fatal)")

    # 2d. Seed framework-required files that have strict Next.js constraints.
    #     These are written now so the builder never regenerates them from scratch
    #     with incorrect imports. The builder may read and ENHANCE error.tsx and
    #     not-found.tsx, but MUST NOT overwrite global-error.tsx with shadcn imports.
    _FRAMEWORK_FILES: dict[str, str] = {
        "app/global-error.tsx": """\
"use client";

// global-error.tsx renders OUTSIDE the root layout — no Providers, no shadcn.
// Only plain HTML and inline styles are allowed here.
export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html>
      <body
        style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          minHeight: "100vh",
          fontFamily: "system-ui, sans-serif",
          background: "#0a0a0a",
          color: "#ededed",
          gap: "1rem",
        }}
      >
        <h2 style={{ margin: 0 }}>Something went wrong</h2>
        <button
          onClick={reset}
          style={{
            padding: "0.5rem 1.25rem",
            background: "#ededed",
            color: "#0a0a0a",
            border: "none",
            borderRadius: "6px",
            cursor: "pointer",
            fontSize: "0.875rem",
          }}
        >
          Try again
        </button>
      </body>
    </html>
  );
}
""",
        "app/loading.tsx": """\
// loading.tsx is a Server Component — no "use client" directive needed.
export default function Loading() {
  return (
    <div className="flex min-h-[200px] items-center justify-center">
      <div className="h-8 w-8 animate-spin rounded-full border-4 border-muted border-t-foreground" />
    </div>
  );
}
""",
        "app/not-found.tsx": """\
import Link from "next/link";

// not-found.tsx is a Server Component — no "use client" directive needed.
export default function NotFound() {
  return (
    <div className="flex min-h-[50vh] flex-col items-center justify-center gap-4 text-center">
      <h2 className="text-2xl font-semibold">Page not found</h2>
      <p className="text-muted-foreground">
        The page you are looking for does not exist.
      </p>
      <Link
        href="/"
        className="inline-flex items-center justify-center rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground shadow transition-colors hover:bg-primary/90"
      >
        Go home
      </Link>
    </div>
  );
}
""",
    }
    app_dir = workspace.root / "app"
    app_dir.mkdir(exist_ok=True)
    seeded: list[str] = []
    for rel_path, content in _FRAMEWORK_FILES.items():
        try:
            dest = workspace.root / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            seeded.append(rel_path)
        except Exception as exc:
            logger.warning(f"stack_bootstrapper.seed_framework_files: {rel_path}: {exc}")
    if seeded:
        log.append({
            "step": "seed_framework_files",
            "cmd": ["write", *seeded],
            "exit_code": 0,
            "stdout": f"Seeded {len(seeded)} framework files: {', '.join(seeded)}",
            "stderr": "",
        })

    # 3. shadcn init — sets up components.json + lib/utils.ts inside the generated project.
    shadcn_cmd = ["pnpm", "dlx", "shadcn@latest", "init", "--yes", "--defaults"]
    try:
        result = await run_shell(shadcn_cmd, workspace, timeout_s=300)
        log.append(_entry("shadcn_init", result))
        if result["exit_code"] != 0:
            # Non-fatal: the Agentic Builder can rerun/retry shadcn.
            logger.warning(
                f"stack_bootstrapper: shadcn init exit {result['exit_code']} (non-fatal; Builder may retry)"
            )
    except Exception as exc:
        log.append(_err_entry("shadcn_init", shadcn_cmd, exc))
        logger.warning(f"stack_bootstrapper.shadcn: {exc} (non-fatal)")

    # 3b. Front-load shadcn components from the Design Brief. Doing this once up-front
    #     means the Builder starts with every component it needs — no mid-phase adds.
    brief = state.get("design_brief") or {}
    components = brief.get("required_shadcn_components") or []
    # Sanitize: lowercase, strip whitespace, dedupe, keep only plausible slugs.
    clean: list[str] = []
    seen: set[str] = set()
    for c in components:
        if not isinstance(c, str):
            continue
        slug = c.strip().lower()
        if not slug or not slug.replace("-", "").isalnum():
            continue
        if slug in seen:
            continue
        seen.add(slug)
        clean.append(slug)
    if clean:
        add_cmd = ["pnpm", "dlx", "shadcn@latest", "add", "--yes", *clean]
        try:
            result = await run_shell(add_cmd, workspace, timeout_s=300)
            log.append(_entry("shadcn_components", result))
            if result["exit_code"] != 0:
                logger.warning(
                    f"stack_bootstrapper: shadcn add exit {result['exit_code']} "
                    f"(components: {clean}; non-fatal, Builder may retry individually)"
                )
        except Exception as exc:
            log.append(_err_entry("shadcn_components", add_cmd, exc))
            logger.warning(f"stack_bootstrapper.shadcn_components: {exc} (non-fatal)")

    # 3c. Seed app/error.tsx after shadcn init so the Button import path is established.
    #     error.tsx CAN use shadcn because it renders within the root layout (Providers available).
    error_tsx_content = """\
"use client";

import { useEffect } from "react";
import { Button } from "@/components/ui/button";

export default function Error({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="flex flex-col items-start gap-4 p-6">
      <h2 className="text-xl font-semibold">Something went wrong</h2>
      <Button variant="outline" onClick={reset}>
        Try again
      </Button>
    </div>
  );
}
"""
    try:
        error_tsx_path = workspace.root / "app" / "error.tsx"
        error_tsx_path.write_text(error_tsx_content, encoding="utf-8")
        log.append({
            "step": "seed_error_tsx",
            "cmd": ["write", "app/error.tsx"],
            "exit_code": 0,
            "stdout": "Seeded app/error.tsx with shadcn Button",
            "stderr": "",
        })
    except Exception as exc:
        log.append(_err_entry("seed_error_tsx", ["write", "app/error.tsx"], exc))
        logger.warning(f"stack_bootstrapper.seed_error_tsx: {exc} (non-fatal)")
    vitest_cmd = ["pnpm", "add", "-D", "vitest"]
    try:
        result = await run_shell(vitest_cmd, workspace, timeout_s=120)
        log.append(_entry("vitest_install", result))
        if result["exit_code"] != 0:
            logger.warning(
                f"stack_bootstrapper: vitest install exit {result['exit_code']} (non-fatal)"
            )
    except Exception as exc:
        log.append(_err_entry("vitest_install", vitest_cmd, exc))
        logger.warning(f"stack_bootstrapper.vitest: {exc} (non-fatal)")

    # 4b. Write vitest.config.ts — node environment for pure-function unit tests.
    vitest_config_content = """\
import { defineConfig } from 'vitest/config'
import path from 'path'

export default defineConfig({
  test: {
    environment: 'node',
    globals: true,
    include: ['**/__tests__/**/*.test.ts', '**/*.test.ts'],
    exclude: ['node_modules', '.next'],
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, '.'),
    },
  },
})
"""
    try:
        (workspace.root / "vitest.config.ts").write_text(vitest_config_content, encoding="utf-8")
        log.append({
            "step": "vitest_config",
            "cmd": ["write", "vitest.config.ts"],
            "exit_code": 0,
            "stdout": "Vitest config written",
            "stderr": "",
        })
    except Exception as exc:
        log.append(_err_entry("vitest_config", ["write", "vitest.config.ts"], exc))
        logger.warning(f"stack_bootstrapper.vitest_config: {exc} (non-fatal)")

    # 4c. Add test scripts to package.json.
    pkg_path = workspace.root / "package.json"
    try:
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        pkg.setdefault("scripts", {})["test"] = "vitest run"
        pkg["scripts"]["test:watch"] = "vitest"
        pkg_path.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
        log.append({
            "step": "add_test_scripts",
            "cmd": ["patch", "package.json"],
            "exit_code": 0,
            "stdout": "Added scripts.test and scripts.test:watch",
            "stderr": "",
        })
    except Exception as exc:
        log.append(_err_entry("add_test_scripts", ["patch", "package.json"], exc))
        logger.warning(f"stack_bootstrapper.add_test_scripts: {exc} (non-fatal)")

    # 5. Quick inventory — prove the scaffold landed on disk.
    for cmd in (["ls", "-la"], ["cat", "package.json"]):
        try:
            result = await run_shell(cmd, workspace, timeout_s=30)
            log.append(_entry("inventory", result))
        except Exception as exc:
            log.append(_err_entry("inventory", cmd, exc))

    # 6. Git init + initial commit + push to GitHub (if configured).
    git_commits: list[dict] = []
    github_repo: str | None = state.get("github_repo")
    settings = get_settings()

    try:
        for cmd in (
            ["git", "init", "-b", "main"],
            ["git", "config", "user.name", "Ellory"],
            ["git", "config", "user.email", "ellory@ellory.dev"],
        ):
            r = await run_shell(cmd, workspace, timeout_s=30)
            log.append(_entry("git_init", r))

        await run_shell(["git", "add", "-A"], workspace, timeout_s=30)
        commit_msg = "chore: initial scaffold — Next.js 16, shadcn/ui, vitest"
        r = await run_shell(
            ["git", "commit", "-m", commit_msg], workspace, timeout_s=30
        )
        log.append(_entry("git_commit", r))

        if github_repo and settings.github_token:
            # Write credentials to a file inside .git/ so the token never
            # appears in shell argv (which would be logged by run_shell).
            creds_file = workspace.root / ".git" / "credentials"
            creds_file.write_text(
                f"https://x-access-token:{settings.github_token}@github.com\n",
                encoding="utf-8",
            )
            await run_shell(
                ["git", "config", "credential.helper", f"store --file {creds_file}"],
                workspace, timeout_s=10,
            )
            remote_url = f"https://github.com/{github_repo}.git"
            await run_shell(
                ["git", "remote", "add", "origin", remote_url], workspace, timeout_s=10
            )
            push_r = await run_shell(
                ["git", "push", "-u", "origin", "main"], workspace, timeout_s=120
            )
            log.append(_entry("git_push", push_r))

            sha_r = await run_shell(["git", "rev-parse", "HEAD"], workspace, timeout_s=10)
            sha = sha_r["stdout"].strip()[:40] if sha_r["exit_code"] == 0 else ""
            git_commits.append({
                "sha": sha[:7] if sha else "",
                "message": commit_msg,
                "url": f"https://github.com/{github_repo}/commit/{sha}" if sha else "",
                "node": NODE,
                "ts": int(time.time()),
            })
    except Exception as exc:
        logger.warning(f"{NODE}: git setup failed (non-fatal): {exc}")
        log.append(_err_entry("git_init", ["git", "..."], exc))

    log_node_end(NODE, thread_id, duration=time.monotonic() - started, steps=len(log))
    out: dict = {"bootstrap_log": log}
    if git_commits:
        out["git_commits"] = git_commits
    return out
