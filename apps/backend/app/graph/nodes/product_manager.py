"""Product Manager — presents all eligible upgrades and waits for user to pick one.

Runs after docs_writer (first time) and after each feature build. Collects all
eligible features from the upgrade_roadmap (not yet done, prerequisites met),
then interrupts with the full list so the user can choose any one — not just
the "next" one in order.

On resume:
  {"feature_name": "Database Persistence"} → sets current_feature, routes to feature_builder
  {"feature_name": null} or {} → routes to END (user is done)
"""
from __future__ import annotations

from langgraph.types import interrupt

from app.core.logger import log_node_end, log_node_start, logger
from app.graph.state import ElloryState

NODE = "product_manager"


def product_manager_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)

    plan = state.get("implementation_plan") or {}
    upgrade_roadmap: list[dict] = plan.get("upgrade_roadmap") or []
    history: list[dict] = list(state.get("upgrade_history") or [])

    if not upgrade_roadmap:
        logger.info(f"{NODE}: no upgrade_roadmap — routing to END")
        log_node_end(NODE, thread_id, reason="no_roadmap")
        return {}

    done_names = {h["feature_name"] for h in history}
    eligible = [
        f for f in upgrade_roadmap
        if f["feature_name"] not in done_names
        and all(req in done_names for req in (f.get("requires") or []))
    ]

    if not eligible:
        logger.info(f"{NODE}: roadmap exhausted — routing to END")
        log_node_end(NODE, thread_id, reason="exhausted")
        return {}

    completed = [h for h in history if h.get("status") == "completed"]
    logger.info(
        f"{NODE}: presenting {len(eligible)} eligible features "
        f"({len(completed)}/{len(upgrade_roadmap)} done)"
    )

    response = interrupt({
        "eligible_features": eligible,
        "completed": completed,
        "total": len(upgrade_roadmap),
    })

    feature_name = (
        response.get("feature_name")
        if isinstance(response, dict)
        else None
    )
    description = (
        response.get("description")
        if isinstance(response, dict)
        else None
    )

    if not feature_name:
        logger.info(f"{NODE}: user stopped upgrades")
        log_node_end(NODE, thread_id, reason="stopped")
        return {"current_feature": None}

    # Try roadmap first; fall back to a user-proposed custom feature
    feature = next(
        (f for f in eligible if f["feature_name"] == feature_name), None
    )
    if not feature:
        if description:
            feature = {
                "feature_name": feature_name,
                "description": description,
                "rationale": "User-proposed feature",
                "affected_files": [],
                "complexity": "medium",
                "requires": [],
            }
            logger.info(f"{NODE}: user proposed custom feature {feature_name!r}")
        else:
            logger.warning(f"{NODE}: unknown feature_name {feature_name!r} — stopping")
            log_node_end(NODE, thread_id, reason="unknown_feature")
            return {"current_feature": None}

    logger.info(f"{NODE}: building {feature_name!r}")
    log_node_end(NODE, thread_id, reason="approved", feature=feature_name)
    return {"current_feature": feature}
