"""Diagnostic endpoints for the Phase 4 tooling layer.

These are dev-only smoke tests — not part of the public frontend surface.
They let us verify MCP / workspace / shell wiring without having to run
the full LangGraph pipeline.
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.tools.shell import ShellToolError, run_shell
from app.tools.workspace import Workspace, WorkspacePathError
from app.tools.fs import fs_tools_for

router = APIRouter(prefix="/tools", tags=["tools"])


def _find_tool(tools: list, *names: str):
    for t in tools:
        if t.name in names:
            return t
    return None


def _validate_project_id(project_id: str) -> str:
    """Raise 400 if project_id is not a valid UUID string."""
    try:
        uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(400, f"Invalid project_id: {project_id!r} — must be a UUID")
    return project_id


@router.get("/context7/status")
async def context7_status(request: Request) -> dict:
    from app.tools.mcp import cache_stats
    mcp = request.app.state.mcp
    return {
        "available": bool(mcp.context7),
        "tools": [t.name for t in mcp.context7],
        "cache": cache_stats(),
    }


@router.get("/context7/resolve")
async def context7_resolve(
    request: Request,
    library: str = Query(..., description="Library name, e.g. 'Next.js', 'Drizzle', 'Tailwind CSS'."),
    query: str = Query(
        "current docs and best practices",
        description="Intent query used to rank library matches by relevance.",
    ),
) -> Any:
    mcp = request.app.state.mcp
    tool = _find_tool(mcp.context7, "resolve-library-id", "resolve_library_id")
    if tool is None:
        raise HTTPException(503, "context7 resolve tool unavailable")
    try:
        result = await tool.ainvoke({"libraryName": library, "query": query})
    except Exception as exc:
        raise HTTPException(502, f"context7 resolve failed: {exc}") from exc
    return {"input": {"library": library, "query": query}, "result": result}


@router.get("/context7/docs")
async def context7_docs(
    request: Request,
    id: str = Query(..., description="Context7-compatible library id, e.g. '/vercel/next.js'"),
    query: str = Query(..., description="Specific question or task to query docs for."),
) -> Any:
    mcp = request.app.state.mcp
    tool = _find_tool(mcp.context7, "query-docs", "query_docs")
    if tool is None:
        raise HTTPException(503, "context7 docs tool unavailable")
    try:
        result = await tool.ainvoke({"libraryId": id, "query": query})
    except Exception as exc:
        raise HTTPException(502, f"context7 docs failed: {exc}") from exc
    text = result if isinstance(result, str) else str(result)
    return {"id": id, "query": query, "length": len(text), "preview": text[:4000]}


@router.post("/workspace/{project_id}/shell")
async def workspace_shell(project_id: str, body: dict) -> dict:
    _validate_project_id(project_id)
    cmd = body.get("cmd")
    if not isinstance(cmd, list) or not all(isinstance(c, str) for c in cmd):
        raise HTTPException(400, "body must be {cmd: list[str], timeout_s?: int}")
    timeout_s = int(body.get("timeout_s", 60))
    ws = Workspace(project_id)
    try:
        return await run_shell(cmd, ws, timeout_s=timeout_s)
    except ShellToolError as exc:
        raise HTTPException(400, str(exc)) from exc
    except WorkspacePathError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/workspace/{project_id}/ls")
async def workspace_ls(project_id: str, path: str = Query(".")) -> dict:
    _validate_project_id(project_id)
    ws = Workspace(project_id)
    ws.ensure_exists()
    tools = fs_tools_for(ws)
    list_tool = _find_tool(tools, "list_dir")
    if list_tool is None:
        raise HTTPException(503, "list_dir tool unavailable")
    try:
        entries = await list_tool.ainvoke({"path": path})
    except WorkspacePathError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"project_id": project_id, "path": path, "entries": entries}
