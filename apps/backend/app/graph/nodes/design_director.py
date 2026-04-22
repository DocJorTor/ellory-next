"""Design Director — commits the project to a specific visual direction.

Runs after the Planner, before the Stack Bootstrapper. Produces a
`DesignBrief` that the Bootstrapper (for component installation) and the
Builder (for everything else) follow literally.
"""
from __future__ import annotations

import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_model
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.prompts import load_prompt
from app.graph.schemas import DesignBrief
from app.graph.state import ElloryState

NODE = "design_director"


def _format_context(state: ElloryState) -> str:
    ri = state.get("refined_idea") or {}
    parts = [
        "# Project",
        f"**Title:** {ri.get('title', '(unknown)')}",
        f"**Target audience:** {ri.get('target_audience', '(unknown)')}",
        f"**Core problem:** {ri.get('core_problem', '(unknown)')}",
        f"**Scope:** {ri.get('scope', '(unknown)')}",
    ]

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
                parts.append(f"- **{c['name']}** — {c['responsibility']}")
        if latest.get("routing_strategy"):
            parts.append("")
            parts.append(f"Routing: {latest['routing_strategy']}")

    plan = state.get("implementation_plan") or {}
    if plan.get("phases"):
        parts.append("")
        parts.append("## Implementation plan")
        for ph in plan["phases"]:
            parts.append(f"- {ph.get('name')}: {ph.get('goal', '')}")

    parts.append("")
    parts.append(
        "Commit to ONE aesthetic direction. Produce the DesignBrief. "
        "Every rule you write will be enforced by the Builder and the Code Reviewer."
    )
    return "\n".join(parts)


async def design_director_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    try:
        model = get_chat_model(temperature=0.35).with_structured_output(DesignBrief)
        brief: DesignBrief = await model.ainvoke(
            [
                SystemMessage(content=load_prompt("design_director.md")),
                HumanMessage(content=_format_context(state)),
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
        components=len(brief.required_shadcn_components),
        patterns=len(brief.layout_patterns),
    )
    return {"design_brief": brief.model_dump()}
