"""Stack Researcher node — runs after the implementation plan is finalized.

Fetches implementation-specific documentation for the exact stack decided,
so the Agentic Builder has up-to-date patterns for every library it will use.
"""
from __future__ import annotations

import asyncio
import time

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import BaseTool

from app.core.llm import get_chat_model, retry_on_transient
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.nodes.researcher import (
    _extract_text,  # noqa: PLC2701
    _fetch_one,
    _find_tool,
)
from app.graph.prompts import load_prompt
from app.graph.schemas import ResearchQueryPlan
from app.graph.state import ElloryState
from app.tools.mcp import get_context7_tools

NODE = "stack_researcher"


def _format_context(state: ElloryState) -> str:
    ri = state.get("refined_idea") or {}
    parts = [
        "# Refined idea",
        f"**Title:** {ri.get('title', '(unknown)')}",
        f"**Scope:** {ri.get('scope', '(unknown)')}",
    ]
    constraints = ri.get("explicit_user_constraints") or []
    if constraints:
        parts.append("**User tech constraints:** " + "; ".join(constraints))

    parts.append("")
    parts.append("# Decisions")
    decisions = state.get("decisions") or []
    if not decisions:
        parts.append("(none)")
    else:
        for i, d in enumerate(decisions, start=1):
            parts.append(f"{i}. **{d['question']}** → {d['chosen']}")

    parts.append("")
    parts.append("# Implementation plan phases")
    plan = state.get("implementation_plan") or {}
    phases = plan.get("phases") or []
    if not phases:
        parts.append("(no plan yet)")
    else:
        for ph in phases:
            parts.append(f"- **{ph.get('name', '?')}**: {ph.get('goal', '')}")
            files = ph.get("files") or []
            for f in files[:5]:
                parts.append(f"  - {f.get('path', '?')}: {f.get('purpose', '')}")

    # Tell it what the first researcher already covered to avoid re-fetching.
    existing = state.get("research_notes") or []
    if existing:
        parts.append("")
        parts.append("# Already fetched (do NOT re-query these)")
        for n in existing:
            parts.append(f"- {n.get('library', '?')}: {n.get('query', '?')}")

    parts.append("")
    parts.append(
        "Pick 3-6 implementation-specific Context7 queries the Builder will need. "
        "Focus on patterns and APIs, not general introductions."
    )
    return "\n".join(parts)


async def stack_researcher_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    mcp_tools: list[BaseTool] = get_context7_tools()
    if not mcp_tools:
        logger.warning(f"{NODE}: Context7 tools unavailable — skipping")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, notes=0)
        return {}

    resolve_tool = _find_tool(mcp_tools, "resolve-library-id", "resolve_library_id")
    docs_tool = _find_tool(mcp_tools, "query-docs", "query_docs")
    if resolve_tool is None or docs_tool is None:
        logger.warning(f"{NODE}: required Context7 tools missing — skipping")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, notes=0)
        return {}

    try:
        planner = get_chat_model(temperature=0.2).with_structured_output(ResearchQueryPlan)
        plan: ResearchQueryPlan = await retry_on_transient(planner.ainvoke)(
            [
                SystemMessage(content=load_prompt("stack_researcher.md", include_stack_context=False)),
                HumanMessage(content=_format_context(state)),
            ]
        )
    except Exception as exc:
        logger.exception(f"{NODE} plan failed: {exc}")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, notes=0)
        return {"errors": [f"{NODE}.plan: {exc}"]}

    logger.info(
        f"{NODE} planned {len(plan.queries)} queries: "
        f"{[q.library for q in plan.queries]}"
    )

    results = await asyncio.gather(
        *(_fetch_one(resolve_tool, docs_tool, q) for q in plan.queries),
        return_exceptions=True,
    )
    notes: list[dict] = []
    for q, r in zip(plan.queries, results):
        if isinstance(r, Exception):
            logger.warning(f"{NODE} fetch failed for {q.library!r}: {r!r}")
            continue
        if r is None:
            continue
        notes.append(r)

    log_node_end(
        NODE,
        thread_id,
        duration=time.monotonic() - started,
        queries_planned=len(plan.queries),
        notes_returned=len(notes),
    )
    return {"research_notes": notes}
