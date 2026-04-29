"""GitHub Setup — creates the GitHub repo, project board, and issues.

Runs after planner (so implementation_plan is available). Completely no-ops
when GITHUB_TOKEN is not configured, so the pipeline works without GitHub.
"""
from __future__ import annotations

import time

from app.core.logger import log_node_end, log_node_start, logger
from app.core.settings import get_settings
from app.graph.state import ElloryState
from app.services.github_service import GitHubService, slugify

NODE = "github_setup"


async def github_setup_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    settings = get_settings()
    if not settings.github_token or not settings.github_owner:
        logger.info(f"{NODE}: GITHUB_TOKEN/GITHUB_OWNER not set — skipping")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, skipped=True)
        return {}

    plan = state.get("implementation_plan") or {}
    phases = plan.get("phases") or []
    roadmap = plan.get("upgrade_roadmap") or []
    ri = state.get("refined_idea") or {}
    title = ri.get("title", "project")
    description = ri.get("core_problem", "")

    repo_name = f"{slugify(title)}-{thread_id[:8]}"

    github = GitHubService(settings.github_token, settings.github_owner)
    try:
        # --- Create repo ---
        repo = await github.create_repo(repo_name, description)
        if not repo:
            logger.warning(f"{NODE}: repo creation failed — continuing without GitHub")
            log_node_end(NODE, thread_id, duration=time.monotonic() - started, status="no_repo")
            return {}

        full_name: str = repo["full_name"]
        repo_url: str = repo["html_url"]
        repo_node_id: str = repo["node_id"]
        logger.info(f"{NODE}: repo created — {full_name}")

        # --- Create labels ---
        await github.ensure_label(full_name, "phase", "0075ca", "MVP build phase")
        await github.ensure_label(full_name, "feature", "e4e669", "Upgrade roadmap feature")
        await github.ensure_label(full_name, "code-review", "d73a4a", "Code review finding")

        # --- Create GitHub Project v2 board ---
        project_url: str = ""
        project_id: str = ""
        owner_node_id = await github.get_owner_node_id()
        if owner_node_id:
            proj = await github.create_project_v2(owner_node_id, title)
            if proj:
                project_id = proj["id"]
                project_url = proj["url"]

        # --- Create issues for MVP phases ---
        issue_map: dict = {}
        for i, phase in enumerate(phases):
            phase_name = phase.get("name") or f"Phase {i + 1}"
            files = phase.get("files") or []
            body_lines = [f"**Goal:** {phase.get('goal', '')}"]
            if files:
                body_lines.append("\n**Files:**")
                for f in files[:20]:
                    body_lines.append(f"- `{f.get('path', f)}`")
            issue = await github.create_issue(
                full_name,
                f"Phase {i + 1}: {phase_name}",
                "\n".join(body_lines),
                labels=["phase"],
            )
            if issue:
                issue_map[f"phase:{phase_name}"] = issue["number"]
                if project_id and issue.get("node_id"):
                    await github.add_issue_to_project(project_id, issue["node_id"])

        # --- Create issues for upgrade roadmap features ---
        for feature in roadmap:
            feature_name = feature.get("feature_name", "")
            if not feature_name:
                continue
            issue = await github.create_issue(
                full_name,
                feature_name,
                feature.get("description", ""),
                labels=["feature"],
            )
            if issue:
                issue_map[f"feature:{feature_name}"] = issue["number"]
                if project_id and issue.get("node_id"):
                    await github.add_issue_to_project(project_id, issue["node_id"])

        log_node_end(
            NODE,
            thread_id,
            duration=time.monotonic() - started,
            repo=full_name,
            issues=len(issue_map),
        )
        return {
            "github_repo": full_name,
            "github_repo_url": repo_url,
            "github_project_url": project_url,
            "github_issue_map": issue_map,
        }

    except Exception as exc:
        logger.exception(f"{NODE}: unexpected error: {exc}")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started, status="error")
        return {}

    finally:
        await github.aclose()
