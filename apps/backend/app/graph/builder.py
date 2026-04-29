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
from app.graph.nodes.feature_builder import feature_builder_node
from app.graph.nodes.feature_test_writer import feature_test_writer_node
from app.graph.nodes.github_setup import github_setup_node
from app.graph.nodes.planner import planner_node
from app.graph.nodes.product_manager import product_manager_node
from app.graph.nodes.researcher import researcher_node
from app.graph.nodes.stack_bootstrapper import stack_bootstrapper_node
from app.graph.nodes.stack_researcher import stack_researcher_node
from app.graph.nodes.test_writer import test_writer_node
from app.graph.state import ElloryState

MAX_ARCH_REVISIONS = 3
MAX_FIXER_PASSES = 3
MAX_CODE_REVIEWS = 3  # max fix-and-re-review cycles before shipping regardless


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
    return "test_writer"


def _route_after_test_writer(state: ElloryState) -> str:
    if state.get("errors"):
        return END
    return "agentic_builder"


def _route_after_builder(state: ElloryState) -> str:
    if state.get("errors"):
        return END
    # Code review fix pass just finished — go straight to fixer for re-check
    code_reviews = state.get("code_reviews") or []
    if code_reviews:
        return "consistency_fixer"
    # Phase-by-phase build: check if more phases remain
    plan = state.get("implementation_plan") or {}
    phases = plan.get("phases") or []
    build_phase_index = state.get("build_phase_index") or 0
    if build_phase_index < len(phases):
        return "agentic_builder"
    return "consistency_fixer"


def _route_after_fixer(state: ElloryState) -> str:
    if state.get("errors"):
        return END
    dest = "product_manager" if state.get("mvp_complete") else "code_reviewer"
    passes = state.get("fixer_passes") or []
    if not passes:
        return dest
    last = passes[-1]
    fixer_pass_index = state.get("fixer_pass_index") or 0
    # Terminal statuses — stop looping
    if last["status"] in ("clean", "build_remaining", "diagnose_error", "agent_error"):
        return dest
    # Max passes reached
    if fixer_pass_index >= MAX_FIXER_PASSES:
        return dest
    # Still has errors and budget remains — run another pass
    return "consistency_fixer"


def _route_after_code_review(state: ElloryState) -> str:
    if state.get("errors"):
        return END
    reviews = state.get("code_reviews") or []
    if not reviews:
        return "docs_writer"
    latest = reviews[-1]
    if latest.get("approved"):
        return "docs_writer"
    # Not approved — send back for fixes unless we've hit the hard cap
    if len(reviews) >= MAX_CODE_REVIEWS:
        return "docs_writer"
    return "agentic_builder"


def _route_after_pm(state: ElloryState) -> str:
    if state.get("errors"):
        return END
    if state.get("current_feature"):
        return "feature_test_writer"
    return END


def build_graph(checkpointer=None):
    settings = get_settings()
    graph = StateGraph(ElloryState)

    # --- Planning nodes (unchanged) ---
    graph.add_node("ceo", ceo_node)
    graph.add_node("decision_engine", decision_engine_node)
    graph.add_node("researcher", researcher_node)
    graph.add_node("architect", architect_node)
    graph.add_node("critic", critic_node)
    graph.add_node("planner", planner_node)
    graph.add_node("design_director", design_director_node)
    graph.add_node("github_setup", github_setup_node)
    graph.add_node("stack_bootstrapper", stack_bootstrapper_node)
    graph.add_node("stack_researcher", stack_researcher_node)

    # --- TDD nodes ---
    graph.add_node("test_writer", test_writer_node)
    graph.add_node("feature_test_writer", feature_test_writer_node)

    # --- Build nodes ---
    graph.add_node("agentic_builder", agentic_builder_node)
    graph.add_node("consistency_fixer", consistency_fixer_node)
    graph.add_node("code_reviewer", code_reviewer_node)
    graph.add_node("docs_writer", docs_writer_node)

    # --- Progressive upgrade nodes ---
    graph.add_node("product_manager", product_manager_node)
    graph.add_node("feature_builder", feature_builder_node)

    # --- Edges: planning pipeline ---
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
    graph.add_edge("planner", "github_setup")
    graph.add_edge("github_setup", "stack_researcher")
    graph.add_edge("stack_researcher", "design_director")
    graph.add_edge("design_director", "stack_bootstrapper")

    # --- Edges: MVP build pipeline ---
    graph.add_conditional_edges(
        "stack_bootstrapper",
        _route_after_bootstrap,
        {"test_writer": "test_writer", END: END},
    )
    # test_writer → agentic_builder (tests written, now implement to make them pass)
    graph.add_conditional_edges(
        "test_writer",
        _route_after_test_writer,
        {"agentic_builder": "agentic_builder", END: END},
    )
    graph.add_conditional_edges(
        "agentic_builder",
        _route_after_builder,
        {"agentic_builder": "agentic_builder", "consistency_fixer": "consistency_fixer", END: END},
    )
    # consistency_fixer routes to code_reviewer (MVP) or product_manager (post-feature),
    # or loops back to itself for another pass when errors remain and budget allows.
    graph.add_conditional_edges(
        "consistency_fixer",
        _route_after_fixer,
        {"code_reviewer": "code_reviewer", "product_manager": "product_manager", "consistency_fixer": "consistency_fixer", END: END},
    )
    graph.add_conditional_edges(
        "code_reviewer",
        _route_after_code_review,
        {"agentic_builder": "agentic_builder", "docs_writer": "docs_writer", END: END},
    )
    # docs_writer → product_manager (starts upgrade loop)
    graph.add_edge("docs_writer", "product_manager")

    # --- Edges: progressive upgrade loop ---
    graph.add_conditional_edges(
        "product_manager",
        _route_after_pm,
        {"feature_test_writer": "feature_test_writer", END: END},
    )
    # feature_test_writer → feature_builder (tests written, now implement)
    graph.add_edge("feature_test_writer", "feature_builder")
    # feature_builder → consistency_fixer → (mvp_complete=True) → product_manager
    graph.add_edge("feature_builder", "consistency_fixer")

    # Optional human-in-the-loop pause before bootstrapping (set
    # ENABLE_ARCHITECT_INTERRUPT=true in .env to allow reviewing the plan before
    # pnpm runs).
    interrupt_before = ["stack_bootstrapper"] if settings.enable_architect_interrupt else []
    return graph.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)
