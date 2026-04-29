"""Agentic Builder — iterates through ImplementationPlan phases.

Outer deterministic loop owns phase ordering; each phase is implemented by a
fresh ReAct subagent (langgraph.prebuilt.create_react_agent) with the full
tool suite: filesystem + shell + Context7. Per-phase failure is captured in
build_log but does not abort the run — the Consistency Fixer / Code Reviewer
(next nodes to build) are responsible for cleanup.
"""
from __future__ import annotations

import json
import time
from collections.abc import Iterable
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.prebuilt import create_react_agent

from app.core.llm import get_builder_chat_model
from app.core.logger import log_node_end, log_node_start, logger
from app.core.settings import get_settings
from app.graph.prompts import load_prompt
from app.graph.state import ElloryState
from app.services.git_service import git_commit_push
from app.services.github_service import GitHubService
from app.tools.fs import fs_tools_for
from app.tools.mcp import get_context7_tools
from app.tools.shell import shell_tool_for
from app.tools.workspace import Workspace

NODE = "agentic_builder"

# Caps per-phase ReAct super-steps. ~100 super-steps ≈ ~50 tool calls — enough
# for a phase with 8-10 files + install + typecheck + build, with some slack
# for debugging a failed verification.
PER_PHASE_RECURSION_LIMIT = 100

# Truncations — keeps build_log entries bounded for the DB + stream payload.
_MAX_FINAL_SUMMARY = 2000
_MAX_SHELL_PREVIEW = 400


def _phase_task(
    phase_idx: int, total: int, phase: dict, state: ElloryState
) -> str:
    parts: list[str] = [
        f"# Phase {phase_idx}/{total}: {phase['name']}",
        "",
        f"**Goal:** {phase['goal']}",
    ]

    if phase.get("files"):
        parts.append("")
        parts.append("## Files to create or modify")
        has_page = False
        for f in phase["files"]:
            parts.append("")
            parts.append(f"### `{f['path']}`")
            parts.append(f"**Purpose:** {f['purpose']}")
            if f.get("key_contents"):
                parts.append("**Key contents:**")
                for kc in f["key_contents"]:
                    parts.append(f"- {kc}")
            if f["path"].endswith("page.tsx"):
                has_page = True
        if has_page:
            parts.append("")
            parts.append(
                "> ⚠ This phase includes one or more `page.tsx` files. "
                "The bootstrapper already created stub versions that say 'Hello world'. "
                "You MUST overwrite each `page.tsx` with a complete, wired-up implementation "
                "that imports and renders the real components. Never leave a page as a stub."
            )

    if phase.get("dependencies"):
        parts.append("")
        parts.append(
            f"## Dependencies (completed prior phases)\n{', '.join(phase['dependencies'])}"
        )

    if phase.get("verification"):
        parts.append("")
        parts.append("## Verification")
        parts.append(
            "After writing files, run each of these via `run_shell`. "
            "If any fails, debug the cause and re-run until it passes."
        )
        for v in phase["verification"]:
            parts.append(f"- {v}")

    # Global context — enough to act, small enough to keep prompt token cost sane.
    ri = state.get("refined_idea") or {}
    parts.append("")
    parts.append("## Refined idea")
    parts.append(f"**{ri.get('title', '(untitled)')}** — {ri.get('core_problem', '')}")
    if ri.get("scope"):
        parts.append(f"Scope: {ri['scope']}")

    brief = state.get("design_brief") or {}
    if brief:
        parts.append("")
        parts.append("## Design Brief — follow literally")
        if brief.get("direction_summary"):
            parts.append(f"**Direction:** {brief['direction_summary']}")
        if brief.get("required_shadcn_components"):
            parts.append(
                f"**Installed shadcn components (compose, don't rewrite):** "
                f"{', '.join(brief['required_shadcn_components'])}"
            )
        # Palette + typography are baked into `app/globals.css` under @theme
        # already; no need to re-list them every phase.
        if brief.get("layout_patterns"):
            parts.append("")
            parts.append("**Layout patterns:**")
            for p in brief["layout_patterns"]:
                parts.append(f"- {p}")
        if brief.get("anti_patterns"):
            parts.append("")
            parts.append("**ANTI-PATTERNS — never do these:**")
            for p in brief["anti_patterns"]:
                parts.append(f"- {p}")

    decisions = state.get("decisions") or []
    if decisions:
        parts.append("")
        parts.append("## Decisions")
        for d in decisions:
            parts.append(f"- **{d['question']}** → {d['chosen']}")

    proposals = state.get("architecture_proposals") or []
    if proposals:
        latest = proposals[-1]
        parts.append("")
        parts.append("## Architecture")
        parts.append(latest.get("summary", ""))
        if latest.get("components"):
            parts.append("")
            parts.append("Components:")
            for c in latest["components"]:
                # Keep names + responsibilities; stack/interactions add token bulk.
                parts.append(f"- **{c['name']}** — {c['responsibility']}")

    # Research notes — live Context7 docs fetched specifically for this project's stack.
    # Include them so the Builder uses current documentation, not stale training data.
    notes = state.get("research_notes") or []
    if notes:
        parts.append("")
        parts.append("## Live docs from Context7 — trust these over your training data")
        parts.append(
            "These were fetched for this project's exact stack. "
            "Follow the API patterns shown here."
        )
        _MAX_NOTE_CHARS = 1200  # per note; balances coverage vs. token cost
        for n in notes:
            lib = n.get("library", "?")
            query = n.get("query", "?")
            content = (n.get("content") or "").strip()
            if not content:
                continue
            if len(content) > _MAX_NOTE_CHARS:
                content = content[:_MAX_NOTE_CHARS] + "\n…[truncated]"
            parts.append(f"\n### {lib} — {query}\n{content}")

    parts.append("")
    parts.append("---")
    parts.append(
        "Implement this phase. Write the files, run the verification, report "
        "what you did in your final message."
    )
    return "\n".join(parts)


def _maybe_parse_json(raw: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s or s[0] not in "{[":
        return None
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return None


def _summarize_messages(msgs: Iterable) -> dict[str, Any]:
    files_written: list[str] = []
    files_deleted: list[str] = []
    shell_runs: list[dict] = []
    tool_counts: dict[str, int] = {}
    final_summary = ""

    msg_list = list(msgs)
    for msg in msg_list:
        if not isinstance(msg, ToolMessage):
            continue
        name = msg.name or "?"
        tool_counts[name] = tool_counts.get(name, 0) + 1
        parsed = _maybe_parse_json(msg.content)
        if (
            name == "write_file"
            and isinstance(parsed, dict)
            and parsed.get("ok")
            and "path" in parsed
        ):
            files_written.append(str(parsed["path"]))
        elif (
            name == "delete_file"
            and isinstance(parsed, dict)
            and parsed.get("ok")
            and parsed.get("deleted")
            and "path" in parsed
        ):
            files_deleted.append(str(parsed["path"]))
        elif name == "run_shell" and isinstance(parsed, dict):
            shell_runs.append(
                {
                    "cmd": parsed.get("cmd"),
                    "exit_code": parsed.get("exit_code"),
                    "ok": parsed.get("ok"),
                    "stdout_preview": (parsed.get("stdout") or "")[:_MAX_SHELL_PREVIEW],
                    "stderr_preview": (parsed.get("stderr") or "")[:_MAX_SHELL_PREVIEW],
                }
            )

    for msg in reversed(msg_list):
        if isinstance(msg, AIMessage) and msg.content:
            content = (
                msg.content if isinstance(msg.content, str) else json.dumps(msg.content)
            )
            final_summary = content[:_MAX_FINAL_SUMMARY]
            break

    # Keep only the last few shell runs — most relevant ones are verification at end.
    return {
        "message_count": len(msg_list),
        "tool_counts": tool_counts,
        "files_written": files_written,
        "files_deleted": files_deleted,
        "shell_runs": shell_runs[-8:],
        "final_summary": final_summary,
    }


def _code_review_fix_task(state: ElloryState) -> str:
    reviews = state.get("code_reviews") or []
    latest = reviews[-1]
    ri = state.get("refined_idea") or {}
    required_fixes = latest.get("required_fixes") or []
    antipatterns = latest.get("antipatterns") or []
    best_practice_violations = latest.get("best_practice_violations") or []
    security_concerns = latest.get("security_concerns") or []
    summary = latest.get("summary", "")

    parts = [
        "# Code Review Fix Pass",
        "",
        f"**App:** {ri.get('title', '(untitled)')}",
        "",
        f"The staff engineer scored this **{latest.get('score', '?')}/10** and did NOT approve it.",
        "You must address every item listed below. This is not optional — the project will not ship until these are fixed.",
        "",
        "## ⚠ MVP constraints — these override any reviewer request",
        "This is a **browser-only MVP**. Some reviewer requests may ask for server-side features. Apply these rules first:",
        "- **Do NOT create `lib/db/`, `lib/db/schema.ts`, `lib/db/index.ts`, or `app/actions.ts`** — the MVP uses localStorage, not a database.",
        "- **Do NOT install or import `drizzle-orm`, `@neondatabase/serverless`, `@clerk/nextjs`, or any auth/ORM package.** If a reviewer asked for this, replace the database call with localStorage instead.",
        "- **Do NOT add `.env` variables or hardcode connection strings** — the MVP runs with zero configuration.",
        "- **`app/global-error.tsx` and `app/error.tsx` MUST start with `\"use client\"`.** If the build fails with `TypeError: Cannot read properties of null (reading 'useContext')` in a prerender, this is the fix — add `\"use client\"` and remove any hooks/context imports.",
        "- **`app/not-found.tsx` and `app/loading.tsx`** — if they import components that use hooks, add `\"use client\"` to the file.",
        "",
        "## Reviewer summary",
        summary,
        "",
        "## How to approach this",
        "1. Work through each item in 'Required Fixes' one by one.",
        "2. For each item: `read_file` the flagged file, locate the exact line/pattern, fix it.",
        "3. Do NOT skip items because they seem minor — fix them all.",
        "4. Do NOT refactor unrelated code.",
        "5. After all edits, run `pnpm build` to confirm the build passes.",
        "",
    ]
    if required_fixes:
        parts.append("## Required Fixes — fix EVERY one of these")
        for fix in required_fixes:
            parts.append(f"- {fix}")
        parts.append("")
    if antipatterns:
        parts.append("## Antipatterns to remove")
        for ap in antipatterns:
            parts.append(f"- {ap}")
        parts.append("")
    if best_practice_violations:
        parts.append("## Best practice violations")
        for v in best_practice_violations:
            parts.append(f"- {v}")
        parts.append("")
    if security_concerns:
        parts.append("## Security concerns (fix immediately)")
        for s in security_concerns:
            parts.append(f"- {s}")
        parts.append("")
    parts.extend([
        "---",
        "After fixing everything, run `npx tsc --noEmit` and `pnpm build` to verify.",
        "In your final message, list each item you fixed and how you fixed it.",
    ])
    return "\n".join(parts)


async def agentic_builder_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    plan = state.get("implementation_plan")
    if not plan or not plan.get("phases"):
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, phases=0)
        return {"errors": [f"{NODE}: no implementation_plan in state"]}

    workspace = Workspace(thread_id)
    workspace.ensure_exists()

    tools = [*fs_tools_for(workspace), shell_tool_for(workspace), *get_context7_tools()]
    system_prompt = load_prompt("builder.md")
    llm = get_builder_chat_model()
    agent = create_react_agent(model=llm, tools=tools, prompt=system_prompt)

    phases = plan["phases"]
    code_reviews = state.get("code_reviews") or []
    build_phase_index = state.get("build_phase_index") or 0

    # Determine mode: code-review fix pass OR next phase
    if code_reviews:
        phase_name = "[code-review-fix]"
        task = _code_review_fix_task(state)
        logger.info(f"{NODE}: running code-review fix pass")
    else:
        if build_phase_index >= len(phases):
            log_node_end(NODE, thread_id, duration=time.monotonic() - started, phases=0)
            return {}
        phase = phases[build_phase_index]
        phase_name = phase.get("name") or f"phase-{build_phase_index + 1}"
        task = _phase_task(build_phase_index + 1, len(phases), phase, state)
        logger.info(f"{NODE}: starting phase {build_phase_index + 1}/{len(phases)} — {phase_name!r}")

    phase_started = time.monotonic()

    try:
        result = await agent.ainvoke(
            {"messages": [HumanMessage(content=task)]},
            config={"recursion_limit": PER_PHASE_RECURSION_LIMIT},
        )
    except Exception as exc:
        logger.exception(f"{NODE}: {phase_name!r} crashed: {exc}")
        duration = round(time.monotonic() - phase_started, 2)
        log_node_end(NODE, thread_id, duration=duration)
        entry = {
            "phase": phase_name,
            "status": "error",
            "duration_s": duration,
            "message_count": 0,
            "tool_counts": {},
            "files_written": [],
            "files_deleted": [],
            "shell_runs": [],
            "final_summary": f"{type(exc).__name__}: {exc}",
            "error": f"{type(exc).__name__}: {exc}",
        }
        out: dict = {"build_log": [entry], "fixer_pass_index": 0}
        if not code_reviews:
            out["build_phase_index"] = build_phase_index + 1
        return out

    summary = _summarize_messages(result.get("messages", []))
    duration = round(time.monotonic() - phase_started, 2)
    entry = {
        "phase": phase_name,
        "status": "completed",
        "duration_s": duration,
        **summary,
    }
    logger.info(
        f"{NODE}: {phase_name!r} done — "
        f"{len(summary['files_written'])} files, "
        f"{summary['message_count']} msgs, "
        f"{duration}s"
    )
    log_node_end(NODE, thread_id, duration=time.monotonic() - started)

    out: dict = {"build_log": [entry], "fixer_pass_index": 0}
    if not code_reviews:
        out["build_phase_index"] = build_phase_index + 1

    # Commit + push, then close the relevant GitHub issue
    github_repo: str | None = state.get("github_repo")
    issue_map: dict = state.get("github_issue_map") or {}
    settings = get_settings()

    if code_reviews:
        review_seq = len(code_reviews) - 1
        commit_msg = f"fix: address code review pass {review_seq + 1}"
        record = await git_commit_push(workspace, commit_msg, NODE, github_repo)
        if record:
            out["git_commits"] = [record]
        # Close all review issues from this pass
        if github_repo and settings.github_token and settings.github_owner:
            github = GitHubService(settings.github_token, settings.github_owner)
            try:
                for key, issue_num in issue_map.items():
                    if key.startswith(f"review:{review_seq}:"):
                        await github.close_issue(github_repo, issue_num, f"Fixed in {record['sha'] if record else '?'}")
            finally:
                await github.aclose()
    else:
        n_files = len(summary["files_written"])
        commit_msg = f"feat(phase-{build_phase_index + 1}): {phase_name} — {n_files} file{'s' if n_files != 1 else ''}"
        record = await git_commit_push(workspace, commit_msg, NODE, github_repo)
        if record:
            out["git_commits"] = [record]
        # Close the phase GitHub issue
        if github_repo and settings.github_token and settings.github_owner:
            phase_key = f"phase:{phase_name}"
            issue_num = issue_map.get(phase_key)
            if issue_num:
                github = GitHubService(settings.github_token, settings.github_owner)
                try:
                    await github.close_issue(
                        github_repo, issue_num,
                        f"Built in commit {record['sha'] if record else '?'}"
                    )
                finally:
                    await github.aclose()

    return out
