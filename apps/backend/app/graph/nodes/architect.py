import time

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm import get_chat_model
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.prompts import load_prompt
from app.graph.schemas import ArchitectureProposal
from app.graph.state import ElloryState

NODE = "architect"


def _load_prompt() -> str:
    return load_prompt("architect.md")


def _format_context(state: ElloryState) -> str:
    ri = state.get("refined_idea") or {}
    parts = [
        "# Refined idea",
        f"**Title:** {ri.get('title', '(unknown)')}",
        f"**Target audience:** {ri.get('target_audience', '(unknown)')}",
        f"**Core problem:** {ri.get('core_problem', '(unknown)')}",
        f"**Scope:** {ri.get('scope', '(unknown)')}",
        "",
        "# Decisions",
    ]

    decisions = state.get("decisions") or []
    if not decisions:
        parts.append("(no prior decisions)")
    else:
        for i, d in enumerate(decisions, start=1):
            parts.append(f"{i}. **Q:** {d['question']}")
            parts.append(f"   **Chose:** {d['chosen']}")
            parts.append(f"   **Rationale:** {d['rationale']}")

    research = state.get("research_notes") or []
    if research:
        parts.append("")
        parts.append("# Live docs from Context7 (trust these over your training data)")
        for note in research:
            parts.append(f"\n## {note['library']} — {note['query']}")
            parts.append(f"_source: {note['library_id']}_")
            parts.append(note["docs"])

    reviews = state.get("critic_reviews") or []
    if reviews:
        last = reviews[-1]
        parts.append("")
        parts.append("# Latest critic review (previous revision)")
        parts.append(f"**Score:** {last['score']}/10 — {'approved' if last['approved'] else 'revision required'}")
        if last.get("weaknesses"):
            parts.append("**Weaknesses:**")
            for w in last["weaknesses"]:
                parts.append(f"- {w}")
        if last.get("decision_conflicts"):
            parts.append("**Decision conflicts:**")
            for c in last["decision_conflicts"]:
                parts.append(f"- {c}")
        if last.get("missing_decisions"):
            parts.append("**Missing decisions flagged:**")
            for m in last["missing_decisions"]:
                parts.append(f"- {m}")
        if last.get("required_revisions"):
            parts.append("**Required revisions (you MUST address each):**")
            for r in last["required_revisions"]:
                parts.append(f"- {r}")

    parts.append("")
    if reviews:
        parts.append("Produce the next revision of the architecture, addressing every required_revisions item.")
    else:
        parts.append("Produce the initial architecture proposal.")
    return "\n".join(parts)


async def architect_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    revision = len(state.get("architecture_proposals") or []) + 1
    log_node_start(NODE, thread_id, revision=revision)
    started = time.monotonic()

    try:
        model = get_chat_model().with_structured_output(ArchitectureProposal)
        result: ArchitectureProposal = await model.ainvoke(
            [
                SystemMessage(content=_load_prompt()),
                HumanMessage(content=_format_context(state)),
            ]
        )
        log_node_end(
            NODE,
            thread_id,
            duration=time.monotonic() - started,
            revision=revision,
            components=len(result.components),
        )
        return {"architecture_proposals": [result.model_dump()]}
    except Exception as exc:
        logger.exception(f"Architect [rev {revision}] failed: {exc}")
        return {"errors": [f"architect[rev{revision}]: {exc}"]}
