"""Consistency Fixer — makes the Builder's output compile and lint cleanly.

Deterministic outer loop (MAX_FIXER_PASSES). Each pass:
  1. Run typecheck + lint; if both clean, short-circuit.
  2. Otherwise spawn a ReAct subagent scoped to "fix these errors with minimum edits"
     and re-verify.

Every pass is captured in state.fixer_passes for inspection and for the Reviewer.
"""
from __future__ import annotations

import json
import time
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.prebuilt import create_react_agent

from app.core.llm import get_builder_chat_model
from app.core.logger import log_node_end, log_node_start, logger
from app.graph.prompts import load_prompt
from app.graph.state import ElloryState
from app.tools.fs import fs_tools_for
from app.tools.mcp import get_context7_tools
from app.tools.shell import run_shell, shell_tool_for
from app.tools.workspace import Workspace

NODE = "consistency_fixer"
MAX_FIXER_PASSES = 3
PER_PASS_RECURSION_LIMIT = 100

_MAX_SUMMARY = 2000
_MAX_TOOL_OUT = 400
_MAX_DIAGNOSTIC_CHARS = 8000  # cap tsc/lint output fed to the agent


_TYPECHECK_CMD = ["npx", "tsc", "--noEmit"]
_LINT_CMD = ["pnpm", "lint"]
_TEST_CMD = ["pnpm", "test"]


def _truncate(s: str, n: int = _MAX_DIAGNOSTIC_CHARS) -> str:
    if len(s) <= n:
        return s
    return s[:n] + f"\n\n…[truncated {len(s) - n} chars]"


def _maybe_parse_json(raw: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s or s[0] not in "{[":
        return None
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return None


def _summarize(msgs) -> dict[str, Any]:
    files_written: list[str] = []
    tool_counts: dict[str, int] = {}
    shell_runs: list[dict] = []
    final_summary = ""

    msg_list = list(msgs)
    for msg in msg_list:
        if not isinstance(msg, ToolMessage):
            continue
        name = msg.name or "?"
        tool_counts[name] = tool_counts.get(name, 0) + 1
        parsed = _maybe_parse_json(msg.content)
        if (
            name == "write_file"
            and isinstance(parsed, dict)
            and parsed.get("ok")
            and "path" in parsed
        ):
            files_written.append(str(parsed["path"]))
        elif name == "run_shell" and isinstance(parsed, dict):
            shell_runs.append(
                {
                    "cmd": parsed.get("cmd"),
                    "exit_code": parsed.get("exit_code"),
                    "stdout_preview": (parsed.get("stdout") or "")[:_MAX_TOOL_OUT],
                    "stderr_preview": (parsed.get("stderr") or "")[:_MAX_TOOL_OUT],
                }
            )

    for msg in reversed(msg_list):
        if isinstance(msg, AIMessage) and msg.content:
            content = msg.content if isinstance(msg.content, str) else json.dumps(msg.content)
            final_summary = content[:_MAX_SUMMARY]
            break

    return {
        "message_count": len(msg_list),
        "tool_counts": tool_counts,
        "files_written": list(dict.fromkeys(files_written)),
        "shell_runs": shell_runs[-6:],
        "final_summary": final_summary,
    }


async def _diagnose(workspace: Workspace) -> dict[str, Any]:
    typecheck = await run_shell(_TYPECHECK_CMD, workspace, timeout_s=180)
    lint = await run_shell(_LINT_CMD, workspace, timeout_s=120)
    tests = await run_shell(_TEST_CMD, workspace, timeout_s=120)
    return {
        "typecheck": typecheck,
        "lint": lint,
        "tests": tests,
        "typecheck_passing": typecheck["exit_code"] == 0,
        "lint_passing": lint["exit_code"] == 0,
        "tests_passing": tests["exit_code"] == 0,
    }


def _format_task(pass_num: int, diag: dict[str, Any]) -> str:
    parts = [f"# Fixer pass {pass_num}/{MAX_FIXER_PASSES}"]

    parts.append("")
    parts.append("## `npx tsc --noEmit` output")
    parts.append(f"exit={diag['typecheck']['exit_code']}")
    combined = (
        (diag["typecheck"].get("stdout") or "")
        + (("\n" + diag["typecheck"]["stderr"]) if diag["typecheck"].get("stderr") else "")
    )
    parts.append("```")
    parts.append(_truncate(combined.strip() or "(no output)"))
    parts.append("```")

    parts.append("")
    parts.append("## `pnpm lint` output")
    parts.append(f"exit={diag['lint']['exit_code']}")
    combined_l = (
        (diag["lint"].get("stdout") or "")
        + (("\n" + diag["lint"]["stderr"]) if diag["lint"].get("stderr") else "")
    )
    parts.append("```")
    parts.append(_truncate(combined_l.strip() or "(no output)"))
    parts.append("```")

    parts.append("")
    parts.append("## `pnpm test` output")
    parts.append(f"exit={diag['tests']['exit_code']}")
    combined_t = (
        (diag["tests"].get("stdout") or "")
        + (("\n" + diag["tests"]["stderr"]) if diag["tests"].get("stderr") else "")
    )
    parts.append("```")
    parts.append(_truncate(combined_t.strip() or "(no output)"))
    parts.append("```")

    parts.append("")
    parts.append(
        "Fix only the errors above. Minimum edits. No suppression. "
        "IMPORTANT: NEVER modify test files (`*.test.ts` / `__tests__/` files). "
        "Tests are the specification — fix the implementation to satisfy them. "
        "Run `npx tsc --noEmit` and `pnpm test` once at the end to self-check, then stop."
    )
    return "\n".join(parts)


async def consistency_fixer_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    workspace = Workspace(thread_id)
    workspace.ensure_exists()

    tools = [
        *fs_tools_for(workspace),
        shell_tool_for(workspace),
        *get_context7_tools(),
    ]
    system_prompt = load_prompt("fixer.md")
    llm = get_builder_chat_model()
    # Compile the ReAct agent once — reused across all fixer passes.
    agent = create_react_agent(model=llm, tools=tools, prompt=system_prompt)

    passes: list[dict] = []

    for pass_num in range(1, MAX_FIXER_PASSES + 1):
        diag_start = time.monotonic()
        try:
            diag = await _diagnose(workspace)
        except Exception as exc:
            logger.exception(f"{NODE}: pass {pass_num} diagnose failed: {exc}")
            passes.append(
                {
                    "pass": pass_num,
                    "status": "diagnose_error",
                    "duration_s": round(time.monotonic() - diag_start, 2),
                    "typecheck_passing": False,
                    "lint_passing": False,
                    "tests_passing": False,
                    "typecheck_exit": -1,
                    "lint_exit": -1,
                    "tests_exit": -1,
                    "error": f"{type(exc).__name__}: {exc}",
                    "message_count": 0,
                    "tool_counts": {},
                    "files_written": [],
                    "shell_runs": [],
                    "final_summary": "",
                }
            )
            break

        typecheck_passing = diag["typecheck_passing"]
        lint_passing = diag["lint_passing"]
        tests_passing = diag["tests_passing"]

        if typecheck_passing and lint_passing and tests_passing:
            passes.append(
                {
                    "pass": pass_num,
                    "status": "clean",
                    "duration_s": round(time.monotonic() - diag_start, 2),
                    "typecheck_passing": True,
                    "lint_passing": True,
                    "tests_passing": True,
                    "typecheck_exit": 0,
                    "lint_exit": 0,
                    "tests_exit": 0,
                    "message_count": 0,
                    "tool_counts": {},
                    "files_written": [],
                    "shell_runs": [],
                    "final_summary": "Typecheck + lint + tests clean; no fixes needed.",
                }
            )
            logger.info(f"{NODE}: pass {pass_num} clean — exiting")
            break

        logger.info(
            f"{NODE}: pass {pass_num} — typecheck exit={diag['typecheck']['exit_code']}, "
            f"lint exit={diag['lint']['exit_code']}, "
            f"tests exit={diag['tests']['exit_code']} — spawning subagent"
        )

        task = _format_task(pass_num, diag)
        pass_started = time.monotonic()

        try:
            result = await agent.ainvoke(
                {"messages": [HumanMessage(content=task)]},
                config={"recursion_limit": PER_PASS_RECURSION_LIMIT},
            )
        except Exception as exc:
            logger.exception(f"{NODE}: pass {pass_num} agent crashed: {exc}")
            passes.append(
                {
                    "pass": pass_num,
                    "status": "agent_error",
                    "duration_s": round(time.monotonic() - pass_started, 2),
                    "typecheck_passing": typecheck_passing,
                    "lint_passing": lint_passing,
                    "tests_passing": tests_passing,
                    "typecheck_exit": diag["typecheck"]["exit_code"],
                    "lint_exit": diag["lint"]["exit_code"],
                    "tests_exit": diag["tests"]["exit_code"],
                    "error": f"{type(exc).__name__}: {exc}",
                    "message_count": 0,
                    "tool_counts": {},
                    "files_written": [],
                    "shell_runs": [],
                    "final_summary": "",
                }
            )
            break

        summary = _summarize(result.get("messages", []))
        passes.append(
            {
                "pass": pass_num,
                "status": "fixed",
                "duration_s": round(time.monotonic() - pass_started, 2),
                "typecheck_passing": typecheck_passing,
                "lint_passing": lint_passing,
                "tests_passing": tests_passing,
                "typecheck_exit": diag["typecheck"]["exit_code"],
                "lint_exit": diag["lint"]["exit_code"],
                "tests_exit": diag["tests"]["exit_code"],
                **summary,
            }
        )
        logger.info(
            f"{NODE}: pass {pass_num} agent done — "
            f"{len(summary['files_written'])} files touched, "
            f"{summary['message_count']} msgs"
        )

    # Final diagnostic sweep so the last `pass` status reflects post-fix state.
    if passes and passes[-1]["status"] == "fixed":
        try:
            final_diag = await _diagnose(workspace)
            all_passing = (
                final_diag["typecheck_passing"]
                and final_diag["lint_passing"]
                and final_diag["tests_passing"]
            )
            passes.append(
                {
                    "pass": len(passes) + 1,
                    "status": "clean" if all_passing else "remaining",
                    "duration_s": 0.0,
                    "typecheck_passing": final_diag["typecheck_passing"],
                    "lint_passing": final_diag["lint_passing"],
                    "tests_passing": final_diag["tests_passing"],
                    "typecheck_exit": final_diag["typecheck"]["exit_code"],
                    "lint_exit": final_diag["lint"]["exit_code"],
                    "tests_exit": final_diag["tests"]["exit_code"],
                    "message_count": 0,
                    "tool_counts": {},
                    "files_written": [],
                    "shell_runs": [
                        {
                            "cmd": _TYPECHECK_CMD,
                            "exit_code": final_diag["typecheck"]["exit_code"],
                            "stdout_preview": (final_diag["typecheck"].get("stdout") or "")[:_MAX_TOOL_OUT],
                            "stderr_preview": (final_diag["typecheck"].get("stderr") or "")[:_MAX_TOOL_OUT],
                        },
                        {
                            "cmd": _LINT_CMD,
                            "exit_code": final_diag["lint"]["exit_code"],
                            "stdout_preview": (final_diag["lint"].get("stdout") or "")[:_MAX_TOOL_OUT],
                            "stderr_preview": (final_diag["lint"].get("stderr") or "")[:_MAX_TOOL_OUT],
                        },
                        {
                            "cmd": _TEST_CMD,
                            "exit_code": final_diag["tests"]["exit_code"],
                            "stdout_preview": (final_diag["tests"].get("stdout") or "")[:_MAX_TOOL_OUT],
                            "stderr_preview": (final_diag["tests"].get("stderr") or "")[:_MAX_TOOL_OUT],
                        },
                    ],
                    "final_summary": (
                        "All checks passing (typecheck + lint + tests)."
                        if all_passing
                        else f"Errors remain after {MAX_FIXER_PASSES} passes — hand off to Code Reviewer."
                    ),
                }
            )
        except Exception as exc:
            logger.warning(f"{NODE}: final diagnose failed: {exc}")

    log_node_end(
        NODE,
        thread_id,
        duration=time.monotonic() - started,
        passes=len(passes),
        final_status=passes[-1]["status"] if passes else "no_passes",
    )
    return {"fixer_passes": passes}
