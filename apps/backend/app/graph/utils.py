"""Shared helpers used across multiple graph nodes."""

from __future__ import annotations


def format_refined_idea(ri: dict) -> list[str]:
    """Return prompt lines describing the refined idea.

    Used by architect, critic, decision_engine, design_director, and planner
    so the formatting stays consistent and only needs updating in one place.
    """
    lines = [
        f"**Title:** {ri.get('title', '(unknown)')}",
        f"**Target audience:** {ri.get('target_audience', '(unknown)')}",
        f"**Core problem:** {ri.get('core_problem', '(unknown)')}",
        f"**Scope:** {ri.get('scope', '(unknown)')}",
    ]
    constraints = ri.get("explicit_user_constraints") or []
    if constraints:
        lines.append("")
        lines.append("**⚠ USER-SPECIFIED CONSTRAINTS (BINDING — must not be overridden):**")
        for c in constraints:
            lines.append(f"  - {c}")
    return lines
