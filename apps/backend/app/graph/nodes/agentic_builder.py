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
from app.graph.prompts import load_prompt
from app.graph.state import ElloryState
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

    # Research notes are REDUNDANT here — they already shaped the architecture
    # and the plan above. If the Builder needs specifics on a library, it can
    # call `query-docs(libraryId, specificQuery)` at runtime. Dropping them
    # saves ~1.5-2K tokens per phase prompt.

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

    tools = [
        *fs_tools_for(workspace),
        shell_tool_for(workspace),
        *get_context7_tools(),
    ]
    system_prompt = load_prompt("builder.md")
    llm = get_builder_chat_model()
    # Compile the ReAct agent once — llm/tools/prompt are identical across phases.
    agent = create_react_agent(model=llm, tools=tools, prompt=system_prompt)

    build_log: list[dict] = []
    phases = plan["phases"]

    for idx, phase in enumerate(phases, start=1):
        phase_name = phase.get("name") or f"phase-{idx}"
        logger.info(f"{NODE}: starting phase {idx}/{len(phases)} — {phase_name!r}")
        phase_started = time.monotonic()

        task = _phase_task(idx, len(phases), phase, state)

        try:
            result = await agent.ainvoke(
                {"messages": [HumanMessage(content=task)]},
                config={"recursion_limit": PER_PHASE_RECURSION_LIMIT},
            )
        except Exception as exc:
            logger.exception(f"{NODE}: phase {idx} {phase_name!r} crashed: {exc}")
            build_log.append(
                {
                    "phase": phase_name,
                    "status": "error",
                    "duration_s": round(time.monotonic() - phase_started, 2),
                    "message_count": 0,
                    "tool_counts": {},
                    "files_written": [],
                    "files_deleted": [],
                    "shell_runs": [],
                    "final_summary": "",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            continue

        summary = _summarize_messages(result.get("messages", []))
        entry = {
            "phase": phase_name,
            "status": "completed",
            "duration_s": round(time.monotonic() - phase_started, 2),
            **summary,
        }
        build_log.append(entry)
        logger.info(
            f"{NODE}: phase {idx} done — "
            f"{len(summary['files_written'])} files, "
            f"{summary['message_count']} msgs, "
            f"{entry['duration_s']}s"
        )

    log_node_end(
        NODE,
        thread_id,
        duration=time.monotonic() - started,
        phases=len(phases),
        completed=sum(1 for e in build_log if e["status"] == "completed"),
    )
    return {"build_log": build_log}
