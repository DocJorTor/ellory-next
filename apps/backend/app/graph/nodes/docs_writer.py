"""Docs Writer — generates README.md and docker-compose.yml for the project.

Reads the generated workspace's env files and package.json, then uses the LLM
to produce:
  - README.md: full setup guide (env vars explained, external services, run steps)
  - docker-compose.yml: only when self-hostable services are detected (Postgres,
    Redis, etc.). SaaS services (Clerk, Stripe, Resend…) are documented in the
    README instead.
"""
from __future__ import annotations

import time
from typing import Optional

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.core.llm import get_chat_model, retry_on_transient
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.prompts import load_prompt
from app.graph.state import ElloryState
from app.services.git_service import git_commit_push
from app.tools.workspace import Workspace

NODE = "docs_writer"

_MAX_FILE_CHARS = 8000  # cap individual files sent to the LLM


class SetupDocs(BaseModel):
    readme: str = Field(
        description="Full content of README.md, in Markdown. Must cover prerequisites, "
        "env var explanations, external service signup links, local development instructions, "
        "and how to run the app."
    )
    docker_compose: Optional[str] = Field(
        default=None,
        description=(
            "Full content of docker-compose.yml if one or more self-hostable services are "
            "required (e.g. PostgreSQL, Redis, MySQL). Return null if the project only relies "
            "on external SaaS APIs (Clerk, Stripe, Resend, Uploadthing, etc.)."
        ),
    )


def _read_workspace_file(workspace: Workspace, *candidates: str) -> tuple[str, str]:
    """Return (path, content) for the first candidate that exists, or ('', '')."""
    for candidate in candidates:
        p = workspace.root / candidate
        if p.exists() and p.is_file():
            try:
                content = p.read_text(encoding="utf-8", errors="replace")
                if len(content) > _MAX_FILE_CHARS:
                    content = content[:_MAX_FILE_CHARS] + f"\n…[truncated]"
                return candidate, content
            except Exception:
                pass
    return "", ""


def _build_context(state: ElloryState, workspace: Workspace) -> str:
    ri = state.get("refined_idea") or {}

    parts: list[str] = [
        "# Project",
        f"**Title:** {ri.get('title', '(unknown)')}",
        f"**Problem:** {ri.get('core_problem', '(unknown)')}",
        f"**Scope:** {ri.get('scope', '(unknown)')}",
        "",
        "> **Important:** Document ONLY what is actually installed in this workspace.",
        "> Derive everything from the package.json and env files below.",
        "> Do NOT mention technologies, services, or libraries that are not in package.json.",
    ]

    # Environment variables — the most important input for docs generation.
    for label, *candidates in [
        ("`.env.local` (primary)", ".env.local"),
        ("`.env.example` (fallback)", ".env.example"),
    ]:
        path, content = _read_workspace_file(workspace, *candidates)
        if content:
            parts.append("")
            parts.append(f"## {label}")
            parts.append(f"**File:** `{path}`")
            parts.append("```")
            parts.append(content)
            parts.append("```")
            break  # stop at first found

    # package.json — reveals which external services/packages are used.
    _, pkg_content = _read_workspace_file(workspace, "package.json")
    if pkg_content:
        parts.append("")
        parts.append("## `package.json`")
        parts.append("```json")
        parts.append(pkg_content)
        parts.append("```")

    # docker-compose.yml — if one already exists, include it so we can extend/replace.
    _, dc_content = _read_workspace_file(workspace, "docker-compose.yml", "docker-compose.yaml")
    if dc_content:
        parts.append("")
        parts.append("## Existing `docker-compose.yml`")
        parts.append("```yaml")
        parts.append(dc_content)
        parts.append("```")

    parts.append("")
    parts.append("---")
    parts.append(
        "Produce the README.md and, if any self-hostable service (Postgres, Redis, MySQL, etc.) "
        "is needed, a docker-compose.yml. For SaaS services (Clerk, Stripe, Uploadthing, Resend, "
        "Supabase, PlanetScale, etc.) document sign-up steps and where to get credentials in the "
        "README instead."
    )
    return "\n".join(parts)


async def docs_writer_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    workspace = Workspace(thread_id)
    workspace.ensure_exists()

    context = _build_context(state, workspace)

    try:
        model = get_chat_model(temperature=0.3).with_structured_output(SetupDocs)
        docs: SetupDocs = await retry_on_transient(model.ainvoke)(
            [
                SystemMessage(content=load_prompt("docs_writer.md", include_stack_context=False)),
                HumanMessage(content=context),
            ]
        )
    except Exception as exc:
        logger.exception(f"{NODE} failed: {exc}")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started)
        return {"errors": [f"{NODE}: {exc}"]}

    # Write files to workspace.
    files_written: list[str] = []
    try:
        readme_path = workspace.root / "README.md"
        readme_path.write_text(docs.readme, encoding="utf-8")
        files_written.append("README.md")

        if docs.docker_compose:
            dc_path = workspace.root / "docker-compose.yml"
            dc_path.write_text(docs.docker_compose, encoding="utf-8")
            files_written.append("docker-compose.yml")
    except Exception as exc:
        logger.exception(f"{NODE}: failed to write files: {exc}")
        log_node_end(NODE, thread_id, duration=time.monotonic() - started)
        return {"errors": [f"{NODE}: write failed: {exc}"]}

    logger.info(f"{NODE}: wrote {files_written}")
    log_node_end(
        NODE,
        thread_id,
        duration=time.monotonic() - started,
        files_written=files_written,
    )

    out: dict = {
        "setup_docs": {
            "readme": docs.readme,
            "docker_compose": docs.docker_compose,
            "files_written": files_written,
        },
        # Signal that the MVP is complete so the consistency_fixer routes to
        # product_manager instead of code_reviewer on subsequent feature passes.
        "mvp_complete": True,
    }

    github_repo: str | None = state.get("github_repo")
    record = await git_commit_push(workspace, "docs: README and docker-compose", NODE, github_repo)
    if record:
        out["git_commits"] = [record]

    return out
