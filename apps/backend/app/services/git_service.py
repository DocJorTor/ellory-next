"""Git helpers for deterministic commit + push operations in node code.

Uses run_shell (same execution path as other node shell calls) so it respects
the workspace sandbox and the _SHELL_SEMAPHORE concurrency limit.
"""
from __future__ import annotations

import time

from app.core.logger import logger
from app.tools.shell import run_shell
from app.tools.workspace import Workspace


async def git_commit_push(
    workspace: Workspace,
    message: str,
    node: str,
    github_repo: str | None,
) -> dict | None:
    """Stage all changes, commit, push. Returns a commit record dict or None on failure."""
    try:
        await run_shell(["git", "add", "-A"], workspace, timeout_s=30)
        commit_result = await run_shell(
            ["git", "commit", "-m", message, "--allow-empty"],
            workspace,
            timeout_s=30,
        )
        if commit_result["exit_code"] != 0:
            logger.warning(
                f"git commit failed in {node}: {commit_result['stderr'][:200]}"
            )
            return None

        sha_result = await run_shell(["git", "rev-parse", "HEAD"], workspace, timeout_s=10)
        sha = sha_result["stdout"].strip()[:40] if sha_result["exit_code"] == 0 else ""

        if github_repo:
            push_result = await run_shell(
                ["git", "push", "origin", "main"], workspace, timeout_s=120
            )
            if push_result["exit_code"] != 0:
                logger.warning(
                    f"git push failed in {node}: {push_result['stderr'][:200]}"
                )

        url = f"https://github.com/{github_repo}/commit/{sha}" if github_repo and sha else ""
        record = {
            "sha": sha[:7] if sha else "",
            "message": message,
            "url": url,
            "node": node,
            "ts": int(time.time()),
        }
        logger.info(f"git commit in {node}: {sha[:7] if sha else '?'!r} — {message!r}")
        return record

    except Exception as exc:
        logger.warning(f"git_commit_push failed in {node}: {exc}")
        return None
