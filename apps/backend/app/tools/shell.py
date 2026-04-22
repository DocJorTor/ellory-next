from __future__ import annotations

import asyncio
import os
import signal
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from app.core.logger import logger
from app.tools.workspace import Workspace

# Binaries the Agentic Builder + Stack Bootstrapper legitimately need.
# Keep this list tight. Override with ELLORY_SHELL_UNRESTRICTED=true for dev only.
_ALLOWED_BINARIES: frozenset[str] = frozenset(
    {
        "pnpm",
        "npx",
        "node",
        "git",
        "ls",
        "cat",
        "mkdir",
        "echo",
        "uv",
    }
)

_DEFAULT_TIMEOUT_S = 300
_MAX_OUTPUT_BYTES = 64 * 1024  # truncate stdout/stderr beyond this

# Cap concurrent shell subprocesses to avoid pnpm-store thrash across parallel projects.
_SHELL_SEMAPHORE = asyncio.Semaphore(2)


class ShellToolError(RuntimeError):
    pass


class _RunShellInput(BaseModel):
    cmd: list[str] = Field(
        description=(
            "Command as an argv LIST (never a shell string). First element must be an allowed "
            "binary name; args follow. Example: ['pnpm', 'install']."
        ),
        min_length=1,
    )
    timeout_s: int = Field(
        default=_DEFAULT_TIMEOUT_S,
        ge=1,
        le=1800,
        description="Hard timeout in seconds.",
    )


def _scrubbed_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Keep only what subprocesses actually need."""
    parent = os.environ
    env: dict[str, str] = {
        "PATH": parent.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "NODE_ENV": parent.get("NODE_ENV", "development"),
        "CI": "1",
        "NO_COLOR": "1",
        "npm_config_yes": "true",
    }
    # HOME is required by pnpm to locate its global content-addressable store.
    if "HOME" in parent:
        env["HOME"] = parent["HOME"]
    # PNPM_HOME overrides the default store path; preserve it if set.
    if "PNPM_HOME" in parent:
        env["PNPM_HOME"] = parent["PNPM_HOME"]
    # Preserve language + locale so tools don't misbehave on unicode.
    for k in ("LANG", "LC_ALL"):
        if k in parent:
            env[k] = parent[k]
    if extra:
        env.update(extra)
    return env


def _is_unrestricted() -> bool:
    return os.environ.get("ELLORY_SHELL_UNRESTRICTED", "").lower() in {"1", "true", "yes"}


def _reject_disallowed(cmd: list[str]) -> None:
    if not cmd:
        raise ShellToolError("empty command")
    binary = cmd[0]
    if "/" in binary or binary.startswith(".."):
        raise ShellToolError(
            f"binary path must be bare name (no slashes): {binary!r}"
        )
    if not _is_unrestricted() and binary not in _ALLOWED_BINARIES:
        raise ShellToolError(
            f"binary {binary!r} not in allowlist {sorted(_ALLOWED_BINARIES)}. "
            "Set ELLORY_SHELL_UNRESTRICTED=true only in dev to override."
        )


async def _run_one(
    cmd: list[str], *, cwd: str, timeout_s: int, env_extra: dict[str, str] | None
) -> dict[str, Any]:
    _reject_disallowed(cmd)
    env = _scrubbed_env(env_extra)

    logger.info(
        "shell exec", cmd=cmd, cwd=cwd, timeout_s=timeout_s
    )

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=cwd,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,  # own process group so we can kill descendants on timeout
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except asyncio.TimeoutError:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        await proc.wait()
        raise ShellToolError(f"timeout after {timeout_s}s: {cmd}") from None

    stdout_s = _truncate(stdout_b.decode("utf-8", errors="replace"))
    stderr_s = _truncate(stderr_b.decode("utf-8", errors="replace"))

    return {
        "cmd": cmd,
        "exit_code": proc.returncode,
        "stdout": stdout_s,
        "stderr": stderr_s,
    }


def _truncate(s: str) -> str:
    b = s.encode("utf-8")
    if len(b) <= _MAX_OUTPUT_BYTES:
        return s
    return b[:_MAX_OUTPUT_BYTES].decode("utf-8", errors="replace") + f"\n…[truncated {len(b) - _MAX_OUTPUT_BYTES} bytes]"


async def run_shell(
    cmd: list[str],
    workspace: Workspace,
    *,
    timeout_s: int = _DEFAULT_TIMEOUT_S,
    env_extra: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run an argv command inside the project workspace.

    - Argv list only; shell=True is never used.
    - Binary must be in _ALLOWED_BINARIES (unless ELLORY_SHELL_UNRESTRICTED=true).
    - cwd is always the workspace root. Hard timeout kills the whole process group.
    """
    workspace.ensure_exists()
    async with _SHELL_SEMAPHORE:
        return await _run_one(
            cmd,
            cwd=str(workspace.root),
            timeout_s=timeout_s,
            env_extra=env_extra,
        )


def shell_tool_for(workspace: Workspace) -> BaseTool:
    """Return a LangChain tool that invokes run_shell bound to this workspace.

    The wrapper catches ShellToolError (disallowed binary, timeout, etc.) and
    returns a structured error dict so the ReAct agent can see the failure and
    adjust, instead of the exception aborting the whole inner graph.
    """

    async def _tool(cmd: list[str], timeout_s: int = _DEFAULT_TIMEOUT_S) -> dict[str, Any]:
        try:
            result = await run_shell(cmd, workspace, timeout_s=timeout_s)
            result["ok"] = result.get("exit_code") == 0
            return result
        except ShellToolError as exc:
            return {
                "ok": False,
                "error": "shell_error",
                "message": str(exc),
                "cmd": cmd,
                "exit_code": -1,
                "stdout": "",
                "stderr": str(exc),
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": "shell_unexpected",
                "message": f"{type(exc).__name__}: {exc}",
                "cmd": cmd,
                "exit_code": -1,
                "stdout": "",
                "stderr": f"{type(exc).__name__}: {exc}",
            }

    return StructuredTool.from_function(
        coroutine=_tool,
        name="run_shell",
        description=(
            "Run a shell command as an argv list inside the project workspace. "
            f"Allowed binaries: {sorted(_ALLOWED_BINARIES)}. Arg 'cmd' is a list "
            "of strings (never a single shell string). Default timeout 300s, "
            "bump via timeout_s for installs. Do NOT run long-running "
            "processes like 'pnpm dev' / 'pnpm start' — they will time out."
        ),
        args_schema=_RunShellInput,
    )


__all__ = ["run_shell", "shell_tool_for", "ShellToolError"]
