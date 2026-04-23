"""Stack Bootstrapper — deterministic shell runner.

No LLM calls. Emits literal argv commands to create the locked Ellory
frontend scaffold (Next.js 16 + Tailwind 4 + shadcn/ui + TypeScript +
Turbopack + pnpm) inside the project workspace. Every step's result is
captured in state.bootstrap_log for the Agentic Builder to inspect.
"""
from __future__ import annotations

import time
from typing import Any

from app.core.logger import log_node_end, log_node_start, logger
from app.graph.state import ElloryState
from app.tools.shell import ShellToolError, run_shell
from app.tools.workspace import Workspace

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
        except (ShellToolError, Exception) as exc:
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
    except (ShellToolError, Exception) as exc:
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
    except (ShellToolError, Exception) as exc:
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
        except (ShellToolError, Exception) as exc:
            log.append(_err_entry("shadcn_components", add_cmd, exc))
            logger.warning(f"stack_bootstrapper.shadcn_components: {exc} (non-fatal)")

    # 4. Quick inventory — prove the scaffold landed on disk.
    for cmd in (["ls", "-la"], ["cat", "package.json"]):
        try:
            result = await run_shell(cmd, workspace, timeout_s=30)
            log.append(_entry("inventory", result))
        except (ShellToolError, Exception) as exc:
            log.append(_err_entry("inventory", cmd, exc))

    log_node_end(NODE, thread_id, duration=time.monotonic() - started, steps=len(log))
    return {"bootstrap_log": log}
