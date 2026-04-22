import time

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_model
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.prompts import load_prompt
from app.graph.schemas import CriticReview
from app.graph.state import ElloryState

NODE = "critic"


def _load_prompt() -> str:
    return load_prompt("critic.md")


def _format_context(state: ElloryState) -> str:
    ri = state.get("refined_idea") or {}
    proposals = state.get("architecture_proposals") or []
    if not proposals:
        return "(no architecture proposal to review)"
    latest = proposals[-1]
    revision = len(proposals)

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
    parts.append(f"# Architecture proposal (revision {revision})")
    parts.append(f"**Summary:** {latest.get('summary', '')}")

    parts.append("")
    parts.append("## Components")
    for c in latest.get("components") or []:
        parts.append(f"- **{c['name']}** — {c['responsibility']}")
        parts.append(f"  Stack: {c['stack']}")
        if c.get("interactions"):
            parts.append(f"  Interacts with: {', '.join(c['interactions'])}")

    parts.append("")
    parts.append("## Data model")
    for e in latest.get("data_model") or []:
        parts.append(f"- **{e['name']}** — fields: {', '.join(e.get('key_fields', []))}")
        if e.get("relationships"):
            parts.append(f"  Relationships: {', '.join(e['relationships'])}")

    parts.append("")
    parts.append(f"## Routing strategy\n{latest.get('routing_strategy', '')}")

    if latest.get("integration_points"):
        parts.append("")
        parts.append("## Integration points")
        for ip in latest["integration_points"]:
            parts.append(f"- {ip}")

    if latest.get("open_questions"):
        parts.append("")
        parts.append("## Open questions from architect")
        for q in latest["open_questions"]:
            parts.append(f"- {q}")

    if latest.get("revision_notes"):
        parts.append("")
        parts.append(f"## Revision notes\n{latest['revision_notes']}")

    research = state.get("research_notes") or []
    if research:
        parts.append("")
        parts.append("# Live docs from Context7 (ground truth — compare the architecture against these)")
        for note in research:
            parts.append(f"\n## {note['library']} — {note['query']}")
            parts.append(f"_source: {note['library_id']}_")
            parts.append(note["docs"])

    parts.append("")
    parts.append(
        "Review this proposal. Score it strictly, and name specific "
        "decision conflicts, missing decisions, and required revisions. "
        "If the architecture contradicts the live Context7 docs above (e.g. "
        "names deprecated APIs or wrong versions), flag it as a required revision."
    )
    return "\n".join(parts)


async def critic_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    revision = len(state.get("architecture_proposals") or [])
    log_node_start(NODE, thread_id, reviewing_revision=revision)
    started = time.monotonic()

    try:
        model = get_chat_model(temperature=0.2).with_structured_output(CriticReview)
        result: CriticReview = await model.ainvoke(
            [
                SystemMessage(content=_load_prompt()),
                HumanMessage(content=_format_context(state)),
            ]
        )
        log_node_end(
            NODE,
            thread_id,
            duration=time.monotonic() - started,
            reviewing_revision=revision,
            score=result.score,
            approved=result.approved,
        )
        return {"critic_reviews": [result.model_dump()]}
    except Exception as exc:
        logger.exception(f"Critic [reviewing rev {revision}] failed: {exc}")
        return {"errors": [f"critic[rev{revision}]: {exc}"]}
