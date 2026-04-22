import time

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_model
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.prompts import load_prompt
from app.graph.schemas import ImplementationPlan
from app.graph.state import ElloryState

NODE = "planner"


def _load_prompt() -> str:
    return load_prompt("planner.md")


def _format_context(state: ElloryState) -> str:
    ri = state.get("refined_idea") or {}
    proposals = state.get("architecture_proposals") or []
    reviews = state.get("critic_reviews") or []
    latest_proposal = proposals[-1] if proposals else {}
    latest_review = reviews[-1] if reviews else None

    parts = [
        "# Refined idea",
        f"**Title:** {ri.get('title', '(unknown)')}",
        f"**Target audience:** {ri.get('target_audience', '(unknown)')}",
        f"**Core problem:** {ri.get('core_problem', '(unknown)')}",
        f"**Scope:** {ri.get('scope', '(unknown)')}",
        "",
        "# Prior decisions",
    ]

    decisions = state.get("decisions") or []
    if not decisions:
        parts.append("(no prior decisions)")
    else:
        for i, d in enumerate(decisions, start=1):
            parts.append(
                f"{i}. Q: {d['question']}\n   Chose: {d['chosen']}\n   Rationale: {d['rationale']}"
            )

    parts.append("")
    parts.append("# Architecture (latest)")
    parts.append(f"**Summary:** {latest_proposal.get('summary', '')}")

    parts.append("")
    parts.append("## Components")
    for c in latest_proposal.get("components") or []:
        parts.append(f"- **{c['name']}** — {c['responsibility']}")
        parts.append(f"  Stack: {c['stack']}")

    parts.append("")
    parts.append("## Data model")
    for e in latest_proposal.get("data_model") or []:
        parts.append(f"- **{e['name']}** — fields: {', '.join(e.get('key_fields', []))}")

    parts.append(f"\n## Routing strategy\n{latest_proposal.get('routing_strategy', '')}")

    if latest_proposal.get("integration_points"):
        parts.append("\n## Integration points")
        for ip in latest_proposal["integration_points"]:
            parts.append(f"- {ip}")

    if latest_review is not None:
        parts.append("")
        parts.append("# Critic review of latest architecture")
        parts.append(
            f"**Score:** {latest_review['score']}/10 — {'APPROVED' if latest_review.get('approved') else 'NOT APPROVED (max revisions reached)'}"
        )
        if not latest_review.get("approved"):
            if latest_review.get("weaknesses"):
                parts.append("**Unresolved weaknesses:**")
                for w in latest_review["weaknesses"]:
                    parts.append(f"- {w}")
            if latest_review.get("required_revisions"):
                parts.append("**Outstanding required revisions:**")
                for r in latest_review["required_revisions"]:
                    parts.append(f"- {r}")
            parts.append(
                "\nAcknowledge these in the plan's `notes` field and proceed pragmatically."
            )

    research = state.get("research_notes") or []
    if research:
        parts.append("")
        parts.append("# Live docs from Context7 (use these for file contents — ignore stale training patterns)")
        for note in research:
            parts.append(f"\n## {note['library']} — {note['query']}")
            parts.append(f"_source: {note['library_id']}_")
            parts.append(note["docs"])

    parts.append("")
    parts.append("Produce the ordered implementation plan now.")
    return "\n".join(parts)


async def planner_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    try:
        model = get_chat_model().with_structured_output(ImplementationPlan)
        result: ImplementationPlan = await model.ainvoke(
            [
                SystemMessage(content=_load_prompt()),
                HumanMessage(content=_format_context(state)),
            ]
        )
        log_node_end(
            NODE,
            thread_id,
            duration=time.monotonic() - started,
            phases=len(result.phases),
        )
        return {"implementation_plan": result.model_dump()}
    except Exception as exc:
        logger.exception(f"Planner failed: {exc}")
        return {"errors": [f"planner: {exc}"]}
