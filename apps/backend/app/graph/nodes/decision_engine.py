import time

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_model
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.prompts import load_prompt
from app.graph.schemas import Decision
from app.graph.state import ElloryState

NODE = "decision_engine"


def _load_prompt() -> str:
    return load_prompt("decision_engine.md")


def _format_context(state: ElloryState) -> str:
    ri = state.get("refined_idea") or {}
    parts = [
        "# Refined idea",
        f"**Title:** {ri.get('title', '(unknown)')}",
        f"**Target audience:** {ri.get('target_audience', '(unknown)')}",
        f"**Core problem:** {ri.get('core_problem', '(unknown)')}",
        f"**Scope:** {ri.get('scope', '(unknown)')}",
    ]

    decisions = state.get("decisions") or []
    parts.append("")
    parts.append("# Prior decisions")
    if not decisions:
        parts.append("(none yet — this is the first decision)")
    else:
        for i, d in enumerate(decisions, start=1):
            parts.append(f"{i}. **Q:** {d['question']}")
            parts.append(f"   **Chose:** {d['chosen']}")
            parts.append(f"   **Rationale:** {d['rationale']}")

    parts.append("")
    parts.append("Now make the next most important decision.")
    return "\n".join(parts)


async def decision_engine_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    iteration = len(state.get("decisions") or []) + 1
    log_node_start(NODE, thread_id, iteration=iteration)
    started = time.monotonic()

    try:
        model = get_chat_model().with_structured_output(Decision)
        result: Decision = await model.ainvoke(
            [
                SystemMessage(content=_load_prompt()),
                HumanMessage(content=_format_context(state)),
            ]
        )
        log_node_end(
            NODE,
            thread_id,
            duration=time.monotonic() - started,
            iteration=iteration,
            question=result.question[:80],
        )
        return {"decisions": [result.model_dump()]}
    except Exception as exc:
        logger.exception(f"Decision engine [{iteration}] failed: {exc}")
        return {"errors": [f"decision_engine[{iteration}]: {exc}"]}
