from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import BaseTool

from app.core.llm import get_chat_model, retry_on_transient
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.prompts import load_prompt
from app.graph.schemas import ResearchQuery, ResearchQueryPlan
from app.graph.state import ElloryState
from app.tools.mcp import get_context7_tools

NODE = "researcher"

_PER_QUERY_TIMEOUT_S = 30
_MAX_DOCS_LEN = 2000  # cap per library in state — keeps checkpoints small


def _find_tool(tools: list[BaseTool], *names: str) -> BaseTool | None:
    for t in tools:
        if t.name in names:
            return t
    return None


def _format_plan_context(state: ElloryState) -> str:
    ri = state.get("refined_idea") or {}
    parts = [
        "# Refined idea",
        f"**Title:** {ri.get('title', '(unknown)')}",
        f"**Scope:** {ri.get('scope', '(unknown)')}",
        "",
        "# Decisions",
    ]
    decisions = state.get("decisions") or []
    if not decisions:
        parts.append("(none)")
    else:
        for i, d in enumerate(decisions, start=1):
            parts.append(f"{i}. Q: {d['question']}\n   Chose: {d['chosen']}")
    parts.append("\nPick 3-8 Context7 queries that will maximally help the Architect design with current docs.")
    return "\n".join(parts)


async def _resolve_library_id(
    tool: BaseTool, *, library_name: str, query: str
) -> str | None:
    """Resolve a library name via Context7. Returns the best `/org/project` id or None."""
    try:
        raw = await asyncio.wait_for(
            tool.ainvoke({"libraryName": library_name, "query": query}),
            timeout=_PER_QUERY_TIMEOUT_S,
        )
    except Exception as exc:
        logger.warning(f"resolve-library-id failed for {library_name!r}: {exc}")
        return None

    text = _extract_text(raw)
    if not text:
        return None
    # Pick the first ID listed; Context7 orders by relevance to `query`.
    m = re.search(r"Context7-compatible library ID:\s*(\S+)", text)
    return m.group(1) if m else None


async def _query_docs(tool: BaseTool, *, library_id: str, query: str) -> str:
    try:
        raw = await asyncio.wait_for(
            tool.ainvoke({"libraryId": library_id, "query": query}),
            timeout=_PER_QUERY_TIMEOUT_S,
        )
    except Exception as exc:
        logger.warning(f"query-docs failed for {library_id!r}: {exc}")
        return ""
    text = _extract_text(raw)
    return text[:_MAX_DOCS_LEN]


def _extract_text(raw: Any) -> str:
    """Context7 tools return a list of content blocks; extract the text."""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        parts: list[str] = []
        for item in raw:
            if isinstance(item, dict):
                t = item.get("text")
                if isinstance(t, str):
                    parts.append(t)
                    continue
            parts.append(str(item))
        return "\n\n".join(parts)
    return str(raw)


async def _fetch_one(
    resolve_tool: BaseTool,
    docs_tool: BaseTool,
    q: ResearchQuery,
) -> dict | None:
    library_id = await _resolve_library_id(
        resolve_tool, library_name=q.library, query=q.query
    )
    if not library_id:
        logger.debug(f"researcher: no Context7 match for {q.library!r}")
        return None
    docs = await _query_docs(docs_tool, library_id=library_id, query=q.query)
    if not docs:
        return None
    return {
        "library": q.library,
        "library_id": library_id,
        "query": q.query,
        "docs": docs,
    }


async def researcher_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    # Pull Context7 tools from the lifespan-managed holder. BaseTool instances
    # don't round-trip through LangGraph's checkpointer, so we keep them out
    # of state/config entirely.
    mcp_tools: list[BaseTool] = get_context7_tools()
    if not mcp_tools:
        logger.warning("researcher: Context7 tools unavailable — skipping")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, notes=0)
        return {"research_notes": []}

    resolve_tool = _find_tool(mcp_tools, "resolve-library-id", "resolve_library_id")
    docs_tool = _find_tool(mcp_tools, "query-docs", "query_docs")
    if resolve_tool is None or docs_tool is None:
        logger.warning("researcher: required Context7 tools missing — skipping")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, notes=0)
        return {"research_notes": []}

    # Step 1: LLM picks which queries to run.
    try:
        planner = get_chat_model(temperature=0.2).with_structured_output(ResearchQueryPlan)
        plan: ResearchQueryPlan = await retry_on_transient(planner.ainvoke)(
            [
                # Researcher picks Context7 query strings — stack ecosystem details
                # from stack_context.md are not relevant to query selection.
                SystemMessage(content=load_prompt("researcher.md", include_stack_context=False)),
                HumanMessage(content=_format_plan_context(state)),
            ]
        )
    except Exception as exc:
        logger.exception(f"researcher plan failed: {exc}")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, notes=0)
        return {"errors": [f"researcher.plan: {exc}"]}

    logger.info(
        f"researcher planned {len(plan.queries)} queries: "
        f"{[q.library for q in plan.queries]}"
    )

    # Step 2: fan out Context7 queries in parallel.
    results = await asyncio.gather(
        *(_fetch_one(resolve_tool, docs_tool, q) for q in plan.queries),
        return_exceptions=True,
    )
    notes: list[dict] = []
    for q, r in zip(plan.queries, results):
        if isinstance(r, Exception):
            logger.warning(f"researcher fetch failed for {q.library!r}: {r!r}")
            continue
        if r is None:
            logger.debug(f"researcher: no docs returned for {q.library!r}")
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
