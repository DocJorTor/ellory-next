"""Test Writer — TDD Red Phase for MVP.

Writes unit tests for the pure functions and business logic described in the
implementation plan BEFORE the Agentic Builder implements any code. Tests will
fail initially; the Builder's job is to make them pass.
"""
from __future__ import annotations

import json
import time
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.prebuilt import create_react_agent

from app.core.llm import get_builder_chat_model
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.prompts import load_prompt
from app.graph.state import ElloryState
from app.services.git_service import git_commit_push
from app.tools.fs import fs_tools_for
from app.tools.shell import shell_tool_for
from app.tools.workspace import Workspace

NODE = "test_writer"
RECURSION_LIMIT = 60

_MAX_SUMMARY = 2000


def _task(state: ElloryState) -> str:
    plan = state.get("implementation_plan") or {}
    phases = plan.get("phases") or []
    ri = state.get("refined_idea") or {}
    proposals = state.get("architecture_proposals") or []
    latest_arch = proposals[-1] if proposals else {}

    parts: list[str] = [
        "# Write Unit Tests (TDD Red Phase)",
        "",
        f"**App:** {ri.get('title', '(untitled)')} — {ri.get('core_problem', '')}",
        "",
        "You are writing unit tests BEFORE the implementation exists.",
        "Tests WILL fail now — that is expected and correct.",
        "The Agentic Builder will implement the code to make them pass.",
        "",
        "## Implementation Plan",
    ]

    for idx, phase in enumerate(phases, 1):
        parts.append(f"### Phase {idx}: {phase.get('name', f'phase-{idx}')}")
        parts.append(f"**Goal:** {phase.get('goal', '')}")
        files = phase.get("files") or []
        if files:
            parts.append("**Files:**")
            for f in files:
                parts.append(f"- `{f['path']}` — {f.get('purpose', '')}")
                if f.get("key_contents"):
                    for kc in f["key_contents"]:
                        parts.append(f"  - {kc}")
        parts.append("")

    if latest_arch.get("components"):
        parts.append("## Architecture Components")
        for c in latest_arch["components"]:
            parts.append(f"- **{c['name']}** — {c['responsibility']}")
        parts.append("")

    decisions = state.get("decisions") or []
    if decisions:
        parts.append("## Decisions")
        for d in decisions:
            parts.append(f"- **{d['question']}** → {d['chosen']}")
        parts.append("")

    parts.append("---")
    parts.append(
        "Write unit tests for the pure functions and business logic in this plan. "
        "See your system prompt for detailed instructions on what to test and how."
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


def _summarize(msgs: list) -> dict[str, Any]:
    files_written: list[str] = []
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

    for msg in reversed(msgs):
        if isinstance(msg, AIMessage) and msg.content:
            content = msg.content if isinstance(msg.content, str) else json.dumps(msg.content)
            final_summary = content[:_MAX_SUMMARY]
            break

    return {
        "message_count": len(msgs),
        "tool_counts": tool_counts,
        "files_written": files_written,
        "final_summary": final_summary,
    }


async def test_writer_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    plan = state.get("implementation_plan")
    if not plan or not plan.get("phases"):
        log_node_end(NODE, thread_id, duration=time.monotonic() - started)
        return {"errors": [f"{NODE}: no implementation_plan in state"]}

    workspace = Workspace(thread_id)
    workspace.ensure_exists()

    tools = [*fs_tools_for(workspace), shell_tool_for(workspace)]
    system_prompt = load_prompt("test_writer.md", include_stack_context=False)
    llm = get_builder_chat_model()
    agent = create_react_agent(model=llm, tools=tools, prompt=system_prompt)

    task = _task(state)

    try:
        result = await agent.ainvoke(
            {"messages": [HumanMessage(content=task)]},
            config={"recursion_limit": RECURSION_LIMIT},
        )
    except Exception as exc:
        logger.exception(f"{NODE}: crashed: {exc}")
        duration = round(time.monotonic() - started, 2)
        log_node_end(NODE, thread_id, duration=duration, status="error")
        return {
            "test_log": [
                {
                    "type": "mvp_tests",
                    "status": "error",
                    "duration_s": duration,
                    "files_written": [],
                    "final_summary": f"{type(exc).__name__}: {exc}",
                }
            ],
        }

    summary = _summarize(result.get("messages", []))
    duration = round(time.monotonic() - started, 2)

    log_node_end(
        NODE,
        thread_id,
        duration=duration,
        test_files=len(summary["files_written"]),
    )

    out: dict = {
        "test_log": [
            {
                "type": "mvp_tests",
                "status": "completed",
                "duration_s": duration,
                **summary,
            }
        ]
    }

    github_repo: str | None = state.get("github_repo")
    n_files = len(summary["files_written"])
    commit_msg = f"tests: TDD red phase — {n_files} test file{'s' if n_files != 1 else ''}"
    record = await git_commit_push(workspace, commit_msg, NODE, github_repo)
    if record:
        out["git_commits"] = [record]

    return out
