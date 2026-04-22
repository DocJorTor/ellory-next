from __future__ import annotations

import asyncio
import hashlib
import json
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.core.logger import logger
from app.core.settings import get_settings


# -----------------------------------------------------------------------------
# Simple process-lifetime LRU cache for Context7 tool responses.
# Every npx subprocess spawn costs ~1-2s; repeated queries across one pipeline
# run (and across runs for the same libraries) hit this and skip the spawn.
# -----------------------------------------------------------------------------
_CACHE_MAX = 512


class _LRU:
    __slots__ = ("_data", "_max")

    def __init__(self, maxsize: int) -> None:
        self._data: OrderedDict[str, Any] = OrderedDict()
        self._max = maxsize

    def get(self, key: str) -> Any:
        if key in self._data:
            self._data.move_to_end(key)
            return self._data[key]
        return _MISS

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        if len(self._data) > self._max:
            self._data.popitem(last=False)

    def stats(self) -> dict[str, int]:
        return {"size": len(self._data), "max": self._max}


_MISS = object()
_TOOL_CACHE = _LRU(_CACHE_MAX)

# In-flight deduplication: if two coroutines request the same cache key
# simultaneously, only one makes the expensive tool call; the other awaits
# the same Future. This prevents thundering-herd on cache misses.
_IN_FLIGHT: dict[str, asyncio.Future[Any]] = {}


def _cache_key(tool_name: str, args: Any) -> str:
    try:
        payload = json.dumps({"t": tool_name, "a": args}, sort_keys=True, default=str)
    except (TypeError, ValueError):
        payload = f"{tool_name}:{args!r}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _wrap_with_cache(tool: BaseTool) -> BaseTool:
    """Return a new StructuredTool that caches the original's responses.

    Pydantic blocks attribute assignment on BaseTool instances, so we build a
    fresh tool whose coroutine calls the original's `ainvoke` and memoizes
    the result keyed on the tool name + input args.

    Concurrent callers with the same key share a single in-flight Future —
    only the first actually invokes the underlying tool.
    """

    async def cached_call(**kwargs: Any) -> Any:
        key = _cache_key(tool.name, kwargs)
        hit = _TOOL_CACHE.get(key)
        if hit is not _MISS:
            return hit

        if key in _IN_FLIGHT:
            return await asyncio.shield(_IN_FLIGHT[key])

        loop = asyncio.get_event_loop()
        future: asyncio.Future[Any] = loop.create_future()
        _IN_FLIGHT[key] = future
        try:
            result = await tool.ainvoke(kwargs)
            _TOOL_CACHE.set(key, result)
            future.set_result(result)
            return result
        except Exception as exc:
            future.set_exception(exc)
            raise
        finally:
            _IN_FLIGHT.pop(key, None)

    return StructuredTool.from_function(
        coroutine=cached_call,
        name=tool.name,
        description=tool.description or "",
        args_schema=tool.args_schema,
    )


def cache_stats() -> dict[str, int]:
    return _TOOL_CACHE.stats()


@dataclass(slots=True)
class MCPToolset:
    """What a graph node or ReAct agent needs to look up live ecosystem facts."""

    context7: list[BaseTool]

    @property
    def all_tools(self) -> list[BaseTool]:
        return list(self.context7)


# Module-level holder so LangGraph nodes can reach tools without threading them
# through `config.configurable` (BaseTool instances don't serialize cleanly
# through the checkpointer). Lifespan sets this; nodes read it.
_CURRENT_TOOLSET: MCPToolset | None = None


def set_current_toolset(toolset: MCPToolset | None) -> None:
    global _CURRENT_TOOLSET
    _CURRENT_TOOLSET = toolset


def get_current_toolset() -> MCPToolset | None:
    return _CURRENT_TOOLSET


def get_context7_tools() -> list[BaseTool]:
    ts = _CURRENT_TOOLSET
    return list(ts.context7) if ts else []


def _context7_connection(api_key: str) -> dict:
    # Use the stdio transport — launches @upstash/context7-mcp via npx, which Node 22+ caches after
    # first install. Passing the API key as an env var is the documented pattern.
    return {
        "command": "npx",
        "args": ["-y", "@upstash/context7-mcp"],
        "transport": "stdio",
        "env": {"CONTEXT7_API_KEY": api_key},
    }


@asynccontextmanager
async def lifespan_mcp() -> AsyncIterator[MCPToolset]:
    """Spin up MCP clients for the duration of the app lifespan.

    Today: Context7 only. The shadcn/ui MCP and Next.js dev MCP slot in here later
    (the latter only after `create-next-app` has run, so it's not lifespan-global).
    """
    settings = get_settings()
    connections: dict[str, dict] = {}

    if settings.context7_api_key:
        connections["context7"] = _context7_connection(settings.context7_api_key)
    else:
        logger.warning(
            "CONTEXT7_API_KEY not set — Context7 MCP tools unavailable. "
            "Set it in apps/backend/.env to enable live library docs."
        )

    if not connections:
        yield MCPToolset(context7=[])
        return

    client = MultiServerMCPClient(connections, tool_name_prefix=False)
    try:
        raw_tools = await client.get_tools(server_name="context7")
        tools = [_wrap_with_cache(t) for t in raw_tools]
        logger.info(
            f"Context7 MCP connected — {len(tools)} tools "
            f"(cached, LRU={_CACHE_MAX}): {[t.name for t in tools]}"
        )
        toolset = MCPToolset(context7=tools)
        set_current_toolset(toolset)
        try:
            yield toolset
        finally:
            set_current_toolset(None)
    except Exception as exc:
        logger.exception(f"Context7 MCP connection failed: {exc}")
        yield MCPToolset(context7=[])


__all__ = ["MCPToolset", "lifespan_mcp"]
