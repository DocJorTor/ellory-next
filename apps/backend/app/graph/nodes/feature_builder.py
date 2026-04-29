"""Feature Builder — adds one production feature to the existing MVP codebase.

Called by the graph after the user approves a feature from the upgrade_roadmap.
Spawns a single ReAct subagent (same tools as agentic_builder) with a
feature-focused task prompt. The subagent reads the existing codebase, adds
the feature, and verifies with typecheck + build.

On completion, marks the feature as completed in upgrade_history and clears
current_feature so the routing can proceed back to product_manager.
"""
from __future__ import annotations

import json
import time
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

NODE = "feature_builder"
PER_FEATURE_RECURSION_LIMIT = 150

_MAX_FINAL_SUMMARY = 2000
_MAX_SHELL_PREVIEW = 400


def _feature_task(feature: dict, state: ElloryState) -> str:
    parts: list[str] = [
        f"# Feature Upgrade: {feature['feature_name']}",
        "",
        f"**Description:** {feature['description']}",
        f"**Rationale:** {feature['rationale']}",
        f"**Complexity:** {feature['complexity']}",
    ]

    if feature.get("affected_files"):
        parts.append("")
        parts.append("## Estimated files to create or modify")
        for f in feature["affected_files"]:
            parts.append(f"- `{f}`")

    if feature.get("requires"):
        parts.append("")
        parts.append("## Completed prerequisites")
        for r in feature["requires"]:
            parts.append(f"- {r}")

    ri = state.get("refined_idea") or {}
    parts.append("")
    parts.append("## App context")
    parts.append(f"**{ri.get('title', '(untitled)')}** — {ri.get('core_problem', '')}")
    if ri.get("scope"):
        parts.append(f"Scope: {ri['scope']}")

    history = state.get("upgrade_history") or []
    completed = [h for h in history if h.get("status") == "completed"]
    if completed:
        parts.append("")
        parts.append("## Already upgraded (available to build on)")
        for h in completed:
            parts.append(f"- {h['feature_name']}")

    brief = state.get("design_brief") or {}
    if brief:
        parts.append("")
        parts.append("## Design Brief — maintain visual consistency")
        if brief.get("direction_summary"):
            parts.append(f"**Direction:** {brief['direction_summary']}")
        if brief.get("required_shadcn_components"):
            parts.append(
                f"**Installed shadcn components:** "
                f"{', '.join(brief['required_shadcn_components'])}"
            )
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
        parts.append("## Stack decisions")
        for d in decisions:
            parts.append(f"- **{d['question']}** → {d['chosen']}")

    proposals = state.get("architecture_proposals") or []
    if proposals:
        latest = proposals[-1]
        parts.append("")
        parts.append("## Architecture reference")
        parts.append(latest.get("summary", ""))
        if latest.get("components"):
            parts.append("")
            parts.append("Components:")
            for c in latest["components"]:
                parts.append(f"- **{c['name']}** — {c['responsibility']}")

    parts.append("")
    parts.append("---")
    parts.append(
        "Add this feature to the existing codebase. Read existing files before modifying. "
        "Run `pnpm typecheck` and `pnpm build` to verify. Report what you did in your final message."
    )
    parts.append("")
    parts.append(
        "**After implementing the feature**, update `README.md` to reflect the actual state "
        "of the app: add any new env vars, service signup steps, or run instructions introduced "
        "by this feature. Remove any placeholder or inaccurate setup steps. "
        "The README must match what is actually installed and required to run the app right now."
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


def _summarize_messages(msgs: list) -> dict[str, Any]:
    files_written: list[str] = []
    files_deleted: list[str] = []
    shell_runs: list[dict] = []
    tool_counts: dict[str, int] = {}
    final_summary = ""

    for msg in msgs:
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

    for msg in reversed(msgs):
        if isinstance(msg, AIMessage) and msg.content:
            content = (
                msg.content if isinstance(msg.content, str) else json.dumps(msg.content)
            )
            final_summary = content[:_MAX_FINAL_SUMMARY]
            break

    return {
        "message_count": len(msgs),
        "tool_counts": tool_counts,
        "files_written": files_written,
        "files_deleted": files_deleted,
        "shell_runs": shell_runs[-8:],
        "final_summary": final_summary,
    }


async def feature_builder_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    feature = state.get("current_feature")
    if not feature:
        logger.error(f"{NODE}: current_feature missing from state")
        return {"errors": [f"{NODE}: no current_feature in state"]}

    workspace = Workspace(thread_id)
    workspace.ensure_exists()

    tools = [
        *fs_tools_for(workspace),
        shell_tool_for(workspace),
        *get_context7_tools(),
    ]
    system_prompt = load_prompt("feature_builder.md")
    llm = get_builder_chat_model()
    agent = create_react_agent(model=llm, tools=tools, prompt=system_prompt)

    task = _feature_task(feature, state)
    feature_name = feature.get("feature_name", "unknown")

    try:
        result = await agent.ainvoke(
            {"messages": [HumanMessage(content=task)]},
            config={"recursion_limit": PER_FEATURE_RECURSION_LIMIT},
        )
    except Exception as exc:
        logger.exception(f"{NODE}: feature {feature_name!r} crashed: {exc}")
        duration = round(time.monotonic() - started, 2)
        log_node_end(NODE, thread_id, duration=duration, status="error")
        return {
            "build_log": [
                {
                    "phase": f"[upgrade] {feature_name}",
                    "status": "error",
                    "duration_s": duration,
                    "message_count": 0,
                    "tool_counts": {},
                    "files_written": [],
                    "files_deleted": [],
                    "shell_runs": [],
                    "final_summary": "",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            ],
            "upgrade_history": [{"feature_name": feature_name, "status": "error", "error": str(exc)}],
            "current_feature": None,
            "fixer_pass_index": 0,
        }

    summary = _summarize_messages(result.get("messages", []))
    duration = round(time.monotonic() - started, 2)

    log_node_end(
        NODE,
        thread_id,
        duration=duration,
        feature=feature_name,
        files=len(summary["files_written"]),
    )

    out: dict = {
        "build_log": [
            {
                "phase": f"[upgrade] {feature_name}",
                "status": "completed",
                "duration_s": duration,
                **summary,
            }
        ],
        "upgrade_history": [{"feature_name": feature_name, "status": "completed"}],
        "current_feature": None,
        "fixer_pass_index": 0,
    }

    github_repo: str | None = state.get("github_repo")
    commit_msg = f"feat: {feature_name}"
    record = await git_commit_push(workspace, commit_msg, NODE, github_repo)
    if record:
        out["git_commits"] = [record]

    settings = get_settings()
    if github_repo and settings.github_token and settings.github_owner:
        feature_key = f"feature:{feature_name}"
        issue_map: dict = state.get("github_issue_map") or {}
        issue_num = issue_map.get(feature_key)
        if issue_num:
            github = GitHubService(settings.github_token, settings.github_owner)
            try:
                await github.close_issue(
                    github_repo, issue_num,
                    f"Shipped in commit {record['sha'] if record else '?'}"
                )
            finally:
                await github.aclose()

    return out
