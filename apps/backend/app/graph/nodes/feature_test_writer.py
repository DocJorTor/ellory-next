"""Feature Test Writer — TDD Red Phase for a single feature upgrade.

Writes unit tests for the pure functions and business logic a feature will
introduce BEFORE the Feature Builder implements any code. Tests will fail
initially; the Builder's job is to make them pass.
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
from app.tools.fs import fs_tools_for
from app.tools.shell import shell_tool_for
from app.tools.workspace import Workspace

NODE = "feature_test_writer"
RECURSION_LIMIT = 60

_MAX_SUMMARY = 2000


def _task(state: ElloryState) -> str:
    feature = state.get("current_feature") or {}
    ri = state.get("refined_idea") or {}
    history = state.get("upgrade_history") or []
    completed = [h for h in history if h.get("status") == "completed"]

    parts: list[str] = [
        f"# Write Unit Tests for Feature: {feature.get('feature_name', 'unknown')}",
        "",
        f"**Description:** {feature.get('description', '')}",
        f"**Rationale:** {feature.get('rationale', '')}",
        f"**Complexity:** {feature.get('complexity', '')}",
        "",
        f"**App:** {ri.get('title', '(untitled)')} — {ri.get('core_problem', '')}",
        "",
        "You are writing unit tests BEFORE the feature is implemented.",
        "Tests WILL fail now — that is expected and correct.",
        "The Feature Builder will implement the code to make them pass.",
        "",
    ]

    if feature.get("affected_files"):
        parts.append("## Files this feature will create or modify")
        for f in feature["affected_files"]:
            parts.append(f"- `{f}`")
        parts.append("")

    if completed:
        parts.append("## Already implemented (available to build on)")
        for h in completed:
            parts.append(f"- {h['feature_name']}")
        parts.append("")

    decisions = state.get("decisions") or []
    if decisions:
        parts.append("## Stack decisions")
        for d in decisions:
            parts.append(f"- **{d['question']}** → {d['chosen']}")
        parts.append("")

    proposals = state.get("architecture_proposals") or []
    if proposals:
        latest = proposals[-1]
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
        "Write unit tests for the pure functions and business logic this feature will introduce. "
        "Read the existing codebase first (`list_dir`, `read_file`) to understand what already exists "
        "and what new functions this feature will add. "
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


async def feature_test_writer_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    feature = state.get("current_feature")
    if not feature:
        log_node_end(NODE, thread_id, duration=time.monotonic() - started)
        return {"errors": [f"{NODE}: no current_feature in state"]}

    workspace = Workspace(thread_id)
    workspace.ensure_exists()

    tools = [*fs_tools_for(workspace), shell_tool_for(workspace)]
    system_prompt = load_prompt("feature_test_writer.md", include_stack_context=False)
    llm = get_builder_chat_model()
    agent = create_react_agent(model=llm, tools=tools, prompt=system_prompt)

    task = _task(state)
    feature_name = feature.get("feature_name", "unknown")

    try:
        result = await agent.ainvoke(
            {"messages": [HumanMessage(content=task)]},
            config={"recursion_limit": RECURSION_LIMIT},
        )
    except Exception as exc:
        logger.exception(f"{NODE}: feature {feature_name!r} crashed: {exc}")
        duration = round(time.monotonic() - started, 2)
        log_node_end(NODE, thread_id, duration=duration, status="error")
        return {
            "test_log": [
                {
                    "type": "feature_tests",
                    "feature": feature_name,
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
        feature=feature_name,
        test_files=len(summary["files_written"]),
    )

    return {
        "test_log": [
            {
                "type": "feature_tests",
                "feature": feature_name,
                "status": "completed",
                "duration_s": duration,
                **summary,
            }
        ]
    }
