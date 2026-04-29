"""Code Reviewer — final quality gate over the generated workspace.

Hybrid approach: the outer Python code deterministically walks the workspace,
picks ~15 key files, runs tsc/lint/build, then hands everything to a single
structured-output LLM call that produces a `CodeReview`. No ReAct — we've
pre-computed the evidence.
"""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_model, retry_on_transient
from app.core.logger import log_node_end, log_node_start, logger
from app.core.settings import get_settings
from app.graph.prompts import load_prompt
from app.graph.schemas import CodeReview
from app.graph.state import ElloryState
from app.services.github_service import GitHubService
from app.tools.shell import run_shell
from app.tools.workspace import Workspace

NODE = "code_reviewer"

# File-tree walking.
_SKIP_DIRS: frozenset[str] = frozenset({
    "node_modules", ".next", ".turbo", ".git", "dist", "out", "coverage",
    ".vscode", ".idea",
})
_TRACKED_EXTENSIONS: frozenset[str] = frozenset({
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
    ".css", ".json", ".md", ".env", ".example",
})

# Key file selection — highest-priority paths read in full, extras as tree entries.
_KEY_FILE_GLOBS: tuple[str, ...] = (
    "AGENTS.md",
    "package.json",
    "next.config.ts", "next.config.mjs", "next.config.js",
    "tsconfig.json",
    "middleware.ts",
    "postcss.config.mjs", "postcss.config.js",
    "components.json",
    ".env.example",
    "app/layout.tsx",
    "app/page.tsx",
    "app/globals.css",
    "app/global-error.tsx",
    "app/error.tsx", "app/loading.tsx", "app/not-found.tsx",
    "lib/db.ts", "lib/schema.ts",
    "lib/db/schema.ts", "lib/db/index.ts",
    "lib/auth.ts",
    "lib/utils.ts",
    "lib/actions.ts",
)

_MAX_FILES_TO_READ = 15
_MAX_FILE_CHARS = 6000  # truncate individual files
_MAX_TREE_ENTRIES = 200  # cap the tree listing
_MAX_DIAGNOSTIC_CHARS = 6000  # cap tsc / lint / build output


def _walk_tree(workspace: Workspace) -> list[str]:
    """Return workspace-relative paths of all tracked files, sorted."""
    root = workspace.root
    paths: list[str] = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        # Skip anything under a skipped dir.
        if any(part in _SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if p.suffix and p.suffix not in _TRACKED_EXTENSIONS:
            continue
        paths.append(str(p.relative_to(root)))
    paths.sort()
    return paths


def _pick_key_files(tree: list[str]) -> list[str]:
    """Choose up to _MAX_FILES_TO_READ paths worth reading in full."""
    tree_set = set(tree)
    chosen: list[str] = []
    seen: set[str] = set()

    # 1. Known key files in priority order.
    for g in _KEY_FILE_GLOBS:
        if g in tree_set and g not in seen:
            chosen.append(g)
            seen.add(g)

    # 2. Any route pages + layouts not already picked.
    route_matches = sorted(
        p for p in tree if (p.startswith("app/") and (p.endswith("page.tsx") or p.endswith("layout.tsx")))
    )
    for p in route_matches:
        if p not in seen:
            chosen.append(p)
            seen.add(p)
        if len(chosen) >= _MAX_FILES_TO_READ:
            break

    # 3. Top components by path.
    if len(chosen) < _MAX_FILES_TO_READ:
        comp_matches = sorted(
            p for p in tree
            if p.startswith("components/") and (p.endswith(".tsx") or p.endswith(".ts"))
        )
        for p in comp_matches:
            if p not in seen:
                chosen.append(p)
                seen.add(p)
            if len(chosen) >= _MAX_FILES_TO_READ:
                break

    # 4. Any remaining lib/ files.
    if len(chosen) < _MAX_FILES_TO_READ:
        lib_matches = sorted(
            p for p in tree if p.startswith("lib/") and p not in seen
        )
        for p in lib_matches:
            if p not in seen:
                chosen.append(p)
                seen.add(p)
            if len(chosen) >= _MAX_FILES_TO_READ:
                break

    return chosen


def _read_truncated(workspace: Workspace, path: str) -> str:
    p = workspace.root / path
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"[read failed: {type(exc).__name__}: {exc}]"
    if len(text) > _MAX_FILE_CHARS:
        return text[:_MAX_FILE_CHARS] + f"\n\n…[truncated {len(text) - _MAX_FILE_CHARS} chars]"
    return text


def _truncate_output(s: str, n: int = _MAX_DIAGNOSTIC_CHARS) -> str:
    if len(s) <= n:
        return s
    return s[:n] + f"\n\n…[truncated {len(s) - n} chars]"


async def _diagnose(workspace: Workspace) -> dict:
    """Run tsc + lint + build in parallel."""
    tsc_task = run_shell(["npx", "tsc", "--noEmit"], workspace, timeout_s=180)
    lint_task = run_shell(["pnpm", "lint"], workspace, timeout_s=120)
    build_task = run_shell(["pnpm", "build"], workspace, timeout_s=300)
    tsc, lint, build = await asyncio.gather(
        tsc_task, lint_task, build_task, return_exceptions=True
    )

    def _normalize(r):
        if isinstance(r, Exception):
            return {"exit_code": -1, "stdout": "", "stderr": f"{type(r).__name__}: {r}"}
        return r

    return {
        "tsc": _normalize(tsc),
        "lint": _normalize(lint),
        "build": _normalize(build),
    }


def _format_diagnostic(name: str, result: dict) -> str:
    combined = (result.get("stdout") or "") + (
        ("\n" + result["stderr"]) if result.get("stderr") else ""
    )
    return (
        f"### `{name}` — exit {result.get('exit_code')}\n"
        "```\n"
        f"{_truncate_output((combined or '(no output)').strip())}\n"
        "```"
    )


def _format_review_context(
    state: ElloryState,
    tree: list[str],
    key_files: dict[str, str],
    diag: dict,
) -> str:
    parts: list[str] = []

    ri = state.get("refined_idea") or {}
    parts.append("# Project context")
    parts.append(f"**Title:** {ri.get('title', '(unknown)')}")
    parts.append(f"**Scope:** {ri.get('scope', '(unknown)')}")
    parts.append(f"**Core problem:** {ri.get('core_problem', '(unknown)')}")

    decisions = state.get("decisions") or []
    if decisions:
        parts.append("")
        parts.append(
            "## Decisions made (⚠ PRODUCTION TARGETS — not MVP requirements)\n"
            "> These describe the eventual production app. The MVP intentionally does NOT implement\n"
            "> databases, ORMs, auth, or server actions. Do NOT flag localStorage or missing Drizzle/Neon/Clerk."
        )
        for d in decisions:
            parts.append(f"- **{d['question']}** → {d['chosen']}")

    proposals = state.get("architecture_proposals") or []
    if proposals:
        latest = proposals[-1]
        parts.append("")
        parts.append("## Architecture (approved — production target, not MVP scope)")
        parts.append(latest.get("summary", ""))

    plan = state.get("implementation_plan") or {}
    if plan.get("phases"):
        parts.append("")
        parts.append("## Implementation plan — phases shipped")
        for ph in plan["phases"]:
            parts.append(f"- **{ph.get('name', '(unnamed)')}** — {ph.get('goal', '')}")

    fixer = state.get("fixer_passes") or []
    if fixer:
        last = fixer[-1]
        parts.append("")
        parts.append(
            f"## Fixer outcome — {len(fixer)} passes, final status: "
            f"`{last.get('status', '?')}`, tsc exit {last.get('typecheck_exit', '?')}, "
            f"lint exit {last.get('lint_exit', '?')}"
        )
        if last.get("final_summary"):
            parts.append(f"> {last['final_summary'][:400]}")

    parts.append("")
    parts.append(f"# File tree (first {_MAX_TREE_ENTRIES}, excluding node_modules/.next)")
    parts.append(f"Total files tracked: **{len(tree)}**")
    parts.append("```")
    for p in tree[:_MAX_TREE_ENTRIES]:
        parts.append(p)
    if len(tree) > _MAX_TREE_ENTRIES:
        parts.append(f"…[truncated {len(tree) - _MAX_TREE_ENTRIES} more]")
    parts.append("```")

    parts.append("")
    parts.append("# Static analysis")
    parts.append(_format_diagnostic("npx tsc --noEmit", diag["tsc"]))
    parts.append("")
    parts.append(_format_diagnostic("pnpm lint", diag["lint"]))
    parts.append("")
    parts.append(_format_diagnostic("pnpm build", diag["build"]))

    parts.append("")
    parts.append(f"# Key file contents ({len(key_files)} files)")
    for path, content in key_files.items():
        parts.append("")
        parts.append(f"## `{path}`")
        parts.append("```")
        parts.append(content)
        parts.append("```")

    parts.append("")
    parts.append("---")
    parts.append(
        "Produce the CodeReview now. Be strict. Every `required_fix` must name a "
        "specific file and a specific change."
    )
    return "\n".join(parts)


async def code_reviewer_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    workspace = Workspace(thread_id)
    workspace.ensure_exists()

    # Walk the tree and read key files off the event loop to avoid blocking it.
    tree = await asyncio.to_thread(_walk_tree, workspace)
    key_paths = _pick_key_files(tree)
    key_files: dict[str, str] = await asyncio.to_thread(
        lambda: {p: _read_truncated(workspace, p) for p in key_paths}
    )

    logger.info(
        f"{NODE}: collected {len(tree)} files, reading {len(key_files)} key files; running diagnostics"
    )
    diag = await _diagnose(workspace)

    try:
        model = get_chat_model(temperature=0.2).with_structured_output(CodeReview)
        review: CodeReview = await retry_on_transient(model.ainvoke)(
            [
                SystemMessage(content=load_prompt("code_reviewer.md")),
                HumanMessage(
                    content=_format_review_context(state, tree, key_files, diag)
                ),
            ]
        )
    except Exception as exc:
        logger.exception(f"{NODE} failed: {exc}")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started)
        return {"errors": [f"{NODE}: {exc}"]}

    log_node_end(
        NODE,
        thread_id,
        duration=time.monotonic() - started,
        score=review.score,
        approved=review.approved,
        required_fixes=len(review.required_fixes),
    )

    out: dict = {"code_reviews": [review.model_dump()]}

    # Create GitHub issues for each required fix (non-approved reviews only)
    settings = get_settings()
    github_repo: str | None = state.get("github_repo")
    if not review.approved and github_repo and settings.github_token and settings.github_owner:
        existing_map: dict = state.get("github_issue_map") or {}
        seq = len(state.get("code_reviews") or [])  # 0-indexed seq before appending
        new_entries: dict = {}
        github = GitHubService(settings.github_token, settings.github_owner)
        try:
            for i, fix in enumerate(review.required_fixes):
                issue = await github.create_issue(
                    github_repo,
                    fix[:72],
                    fix,
                    labels=["code-review"],
                )
                if issue:
                    new_entries[f"review:{seq}:{i}"] = issue["number"]
        finally:
            await github.aclose()
        if new_entries:
            out["github_issue_map"] = {**existing_map, **new_entries}

    return out
