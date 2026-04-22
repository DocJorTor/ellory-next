from langgraph.graph import END, START, StateGraph

from app.core.settings import get_settings
from app.graph.nodes.agentic_builder import agentic_builder_node
from app.graph.nodes.architect import architect_node
from app.graph.nodes.ceo import ceo_node
from app.graph.nodes.code_reviewer import code_reviewer_node
from app.graph.nodes.consistency_fixer import consistency_fixer_node
from app.graph.nodes.critic import critic_node
from app.graph.nodes.decision_engine import decision_engine_node
from app.graph.nodes.design_director import design_director_node
from app.graph.nodes.docs_writer import docs_writer_node
from app.graph.nodes.planner import planner_node
from app.graph.nodes.researcher import researcher_node
from app.graph.nodes.stack_bootstrapper import stack_bootstrapper_node
from app.graph.state import ElloryState

MAX_ARCH_REVISIONS = 3


def _route_after_decision(state: ElloryState) -> str:
    if state.get("errors"):
        return END
    decisions = state.get("decisions") or []
    max_decisions = get_settings().max_decisions
    return "decision_engine" if len(decisions) < max_decisions else "researcher"


def _route_after_critic(state: ElloryState) -> str:
    if state.get("errors"):
        return END
    reviews = state.get("critic_reviews") or []
    if not reviews:
        return END
    latest = reviews[-1]
    proposals = state.get("architecture_proposals") or []
    if latest.get("approved") or len(proposals) >= MAX_ARCH_REVISIONS:
        return "planner"
    return "architect"


def _route_after_bootstrap(state: ElloryState) -> str:
    if state.get("errors"):
        return END
    return "agentic_builder"


def _route_after_builder(state: ElloryState) -> str:
    """Always proceed to consistency_fixer unless there are explicit errors.

    Previously this returned END when all phases had a non-'completed' status,
    which skipped the Consistency Fixer and Code Reviewer entirely. The fixer
    can clean up partial builds, so we only skip the pipeline on hard errors.
    """
    if state.get("errors"):
        return END
    return "consistency_fixer"


def _route_after_fixer(state: ElloryState) -> str:
    if state.get("errors"):
        return END
    return "code_reviewer"


def build_graph(checkpointer=None):
    settings = get_settings()
    graph = StateGraph(ElloryState)
    graph.add_node("ceo", ceo_node)
    graph.add_node("decision_engine", decision_engine_node)
    graph.add_node("researcher", researcher_node)
    graph.add_node("architect", architect_node)
    graph.add_node("critic", critic_node)
    graph.add_node("planner", planner_node)
    graph.add_node("design_director", design_director_node)
    graph.add_node("stack_bootstrapper", stack_bootstrapper_node)
    graph.add_node("agentic_builder", agentic_builder_node)
    graph.add_node("consistency_fixer", consistency_fixer_node)
    graph.add_node("code_reviewer", code_reviewer_node)
    graph.add_node("docs_writer", docs_writer_node)

    graph.add_edge(START, "ceo")
    graph.add_edge("ceo", "decision_engine")
    graph.add_conditional_edges(
        "decision_engine",
        _route_after_decision,
        {"decision_engine": "decision_engine", "researcher": "researcher", END: END},
    )
    graph.add_edge("researcher", "architect")
    graph.add_edge("architect", "critic")
    graph.add_conditional_edges(
        "critic",
        _route_after_critic,
        {"architect": "architect", "planner": "planner", END: END},
    )
    graph.add_edge("planner", "design_director")
    graph.add_edge("design_director", "stack_bootstrapper")
    graph.add_conditional_edges(
        "stack_bootstrapper",
        _route_after_bootstrap,
        {"agentic_builder": "agentic_builder", END: END},
    )
    graph.add_conditional_edges(
        "agentic_builder",
        _route_after_builder,
        {"consistency_fixer": "consistency_fixer", END: END},
    )
    graph.add_conditional_edges(
        "consistency_fixer",
        _route_after_fixer,
        {"code_reviewer": "code_reviewer", END: END},
    )
    graph.add_edge("code_reviewer", "docs_writer")
    graph.add_edge("docs_writer", END)

    # Optional human-in-the-loop pause before bootstrapping (set
    # ENABLE_ARCHITECT_INTERRUPT=true in .env to allow reviewing the plan before
    # pnpm runs).
    interrupt_before = ["stack_bootstrapper"] if settings.enable_architect_interrupt else []
    return graph.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)
