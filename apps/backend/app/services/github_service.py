"""GitHub API client — REST v3 + GraphQL (Projects v2).

All methods are non-fatal: exceptions are caught, logged, and return None so
a GitHub outage or misconfigured token never aborts the Ellory pipeline.
"""
from __future__ import annotations

import re

import httpx

from app.core.logger import logger

_REST_BASE = "https://api.github.com"
_GRAPHQL_URL = "https://api.github.com/graphql"


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:40] or "project"


class GitHubService:
    def __init__(self, token: str, owner: str) -> None:
        self.owner = owner
        self._client = httpx.AsyncClient(
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=30.0,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------
    # REST helpers
    # ------------------------------------------------------------------

    async def _rest_post(self, path: str, json: dict) -> dict | None:
        try:
            r = await self._client.post(f"{_REST_BASE}{path}", json=json)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            logger.warning(f"GitHub REST POST {path} failed: {exc}")
            return None

    async def _rest_patch(self, path: str, json: dict) -> dict | None:
        try:
            r = await self._client.patch(f"{_REST_BASE}{path}", json=json)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            logger.warning(f"GitHub REST PATCH {path} failed: {exc}")
            return None

    async def _rest_get(self, path: str) -> dict | None:
        try:
            r = await self._client.get(f"{_REST_BASE}{path}")
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            logger.warning(f"GitHub REST GET {path} failed: {exc}")
            return None

    # ------------------------------------------------------------------
    # GraphQL helper
    # ------------------------------------------------------------------

    async def _graphql(self, query: str, variables: dict | None = None) -> dict | None:
        try:
            r = await self._client.post(
                _GRAPHQL_URL,
                json={"query": query, "variables": variables or {}},
            )
            r.raise_for_status()
            body = r.json()
            if "errors" in body:
                logger.warning(f"GitHub GraphQL errors: {body['errors']}")
                return None
            return body.get("data")
        except Exception as exc:
            logger.warning(f"GitHub GraphQL failed: {exc}")
            return None

    # ------------------------------------------------------------------
    # Repo
    # ------------------------------------------------------------------

    async def create_repo(
        self, name: str, description: str, private: bool = True
    ) -> dict | None:
        """Create repo under owner (tries org first, falls back to user)."""
        payload = {
            "name": name,
            "description": description[:255] if description else "",
            "private": private,
            "auto_init": False,
            "has_issues": True,
            "has_projects": True,
        }
        # Try as org first
        try:
            r = await self._client.post(f"{_REST_BASE}/orgs/{self.owner}/repos", json=payload)
            if r.status_code not in (404, 422):
                r.raise_for_status()
                logger.info(f"Created org repo {self.owner}/{name}")
                return r.json()
        except Exception:
            pass

        # Fall back to user repo
        result = await self._rest_post("/user/repos", payload)
        if result:
            logger.info(f"Created user repo {result.get('full_name')}")
        return result

    # ------------------------------------------------------------------
    # Labels
    # ------------------------------------------------------------------

    async def ensure_label(
        self, repo: str, name: str, color: str, description: str
    ) -> None:
        await self._rest_post(
            f"/repos/{repo}/labels",
            {"name": name, "color": color, "description": description},
        )
        # 422 = already exists — silently ignored by _rest_post error handling

    # ------------------------------------------------------------------
    # Issues
    # ------------------------------------------------------------------

    async def create_issue(
        self, repo: str, title: str, body: str, labels: list[str] | None = None
    ) -> dict | None:
        payload: dict = {"title": title[:255], "body": body}
        if labels:
            payload["labels"] = labels
        result = await self._rest_post(f"/repos/{repo}/issues", payload)
        if result:
            logger.info(f"Created issue #{result.get('number')}: {title[:60]}")
        return result

    async def close_issue(
        self, repo: str, issue_number: int, comment: str | None = None
    ) -> None:
        if comment:
            await self._rest_post(
                f"/repos/{repo}/issues/{issue_number}/comments",
                {"body": comment},
            )
        await self._rest_patch(
            f"/repos/{repo}/issues/{issue_number}",
            {"state": "closed"},
        )

    # ------------------------------------------------------------------
    # Projects v2 (GraphQL)
    # ------------------------------------------------------------------

    async def get_owner_node_id(self) -> str | None:
        """Return the node_id for self.owner (user or org)."""
        # Try as user first
        data = await self._graphql(
            "query($login: String!) { user(login: $login) { id } }",
            {"login": self.owner},
        )
        if data and data.get("user"):
            return data["user"]["id"]

        data = await self._graphql(
            "query($login: String!) { organization(login: $login) { id } }",
            {"login": self.owner},
        )
        if data and data.get("organization"):
            return data["organization"]["id"]

        return None

    async def create_project_v2(self, owner_node_id: str, title: str) -> dict | None:
        mutation = """
        mutation($ownerId: ID!, $title: String!) {
          createProjectV2(input: {ownerId: $ownerId, title: $title}) {
            projectV2 { id url }
          }
        }
        """
        data = await self._graphql(mutation, {"ownerId": owner_node_id, "title": title})
        if data and data.get("createProjectV2", {}).get("projectV2"):
            proj = data["createProjectV2"]["projectV2"]
            logger.info(f"Created GitHub Project v2: {proj.get('url')}")
            return proj
        return None

    async def add_issue_to_project(self, project_id: str, issue_node_id: str) -> None:
        mutation = """
        mutation($projectId: ID!, $contentId: ID!) {
          addProjectV2ItemById(input: {projectId: $projectId, contentId: $contentId}) {
            item { id }
          }
        }
        """
        await self._graphql(mutation, {"projectId": project_id, "contentId": issue_node_id})
