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
PER_PASS_RECURSION_LIMIT = 60

_MAX_SUMMARY = 2000
_MAX_TOOL_OUT = 400
_MAX_DIAGNOSTIC_CHARS = 8000  # cap tsc/lint output fed to the agent


_TYPECHECK_CMD = ["npx", "tsc", "--noEmit"]
_LINT_CMD = ["pnpm", "lint"]
_TEST_CMD = ["pnpm", "test"]
_BUILD_CMD = ["pnpm", "build"]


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

    tsc_ok = typecheck["exit_code"] == 0
    lint_ok = lint["exit_code"] == 0
    tests_ok = tests["exit_code"] == 0

    # Only run pnpm build when tsc+lint+tests all pass — it will fail anyway if they
    # fail, so running it is just wasted time. The fixer task shows "(skipped)" so the
    # agent knows to fix the basics first.
    if tsc_ok and lint_ok and tests_ok:
        build = await run_shell(_BUILD_CMD, workspace, timeout_s=300)
    else:
        build = {
            "exit_code": -1,
            "stdout": "(skipped — fix tsc/lint/tests errors first)",
            "stderr": "",
        }

    return {
        "typecheck": typecheck,
        "lint": lint,
        "tests": tests,
        "build": build,
        "typecheck_passing": tsc_ok,
        "lint_passing": lint_ok,
        "tests_passing": tests_ok,
        "build_passing": build["exit_code"] == 0,
    }


def _format_task(
    pass_num: int,
    diag: dict[str, Any],
    review_required_fixes: list[str] | None = None,
    mvp_complete: bool = False,
) -> str:
    parts = [f"# Fixer pass {pass_num}"]

    # Inject the build mode so the fixer knows whether to preserve or remove server infrastructure.
    if mvp_complete:
        parts.append("")
        parts.append(
            "## BUILD MODE: Production / Feature Upgrade\n"
            "The MVP is complete and a production feature has just been added. "
            "Files like `lib/db/index.ts`, `lib/db/schema.ts`, `app/actions.ts`, auth config, "
            "and any Drizzle/Neon/Clerk imports are **intentional and must be preserved**. "
            "Fix errors IN those files — do NOT remove them or replace them with localStorage."
        )
    else:
        parts.append("")
        parts.append(
            "## BUILD MODE: MVP (browser-only)\n"
            "This is a browser-only MVP. If errors reference `lib/db/index.ts`, `lib/db/schema.ts`, "
            "`app/actions.ts`, or imports from `drizzle-orm`, `@neondatabase/serverless`, or any auth "
            "library, do NOT create those files. Remove the import and replace data access with the "
            "`useLocalStorage` hook. Never install server-only packages to resolve these errors."
        )

    # When running after a code-review fix pass, guard the changes the builder just made.
    # The fixer must NOT remove "use client" directives or revert any structural changes that
    # were applied specifically to satisfy the reviewer — even if a lint rule seems to flag them.
    if review_required_fixes:
        parts.append("")
        parts.append(
            "## ⚠ Code-review guard — preserve these changes\n"
            "The Agentic Builder has just applied fixes required by the staff engineer code reviewer.\n"
            "These MUST be preserved while you fix the errors below. Do NOT remove `\"use client\"` "
            "directives, revert component imports, or undo structural changes that were made to "
            "satisfy the reviewer. Fix lint/tsc/build errors IN ADDITION TO keeping these intact:"
        )
        for fix in review_required_fixes:
            parts.append(f"- {fix}")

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
    parts.append("## `pnpm build` output")
    parts.append(f"exit={diag['build']['exit_code']}")
    combined_b = (
        (diag["build"].get("stdout") or "")
        + (("\n" + diag["build"]["stderr"]) if diag["build"].get("stderr") else "")
    )
    parts.append("```")
    parts.append(_truncate(combined_b.strip() or "(no output)"))
    parts.append("```")

    parts.append("")
    parts.append(
        "Fix only the errors above. Minimum edits. No suppression. "
        "IMPORTANT: NEVER modify test files (`*.test.ts` / `__tests__/` files). "
        "Tests are the specification — fix the implementation to satisfy them. "
        "Run `npx tsc --noEmit`, `pnpm test`, and `pnpm build` once at the end to self-check, then stop."
    )
    return "\n".join(parts)


async def consistency_fixer_node(state: ElloryState) -> dict:
    thread_id = state["thread_id"]
    log_node_start(NODE, thread_id)
    started = time.monotonic()

    workspace = Workspace(thread_id)
    workspace.ensure_exists()

    fixer_pass_index = state.get("fixer_pass_index") or 0
    pass_num = fixer_pass_index + 1  # 1-based for display/logging

    # Propagate code-review required fixes so the fixer doesn't undo what the builder just applied.
    code_reviews = state.get("code_reviews") or []
    review_required_fixes: list[str] | None = None
    if code_reviews:
        latest_review = code_reviews[-1]
        fixes = latest_review.get("required_fixes") or []
        if fixes:
            review_required_fixes = fixes

    mvp_complete: bool = bool(state.get("mvp_complete"))

    diag_start = time.monotonic()
    try:
        diag = await _diagnose(workspace)
    except Exception as exc:
        logger.exception(f"{NODE}: pass {pass_num} diagnose failed: {exc}")
        duration = round(time.monotonic() - diag_start, 2)
        log_node_end(NODE, thread_id, duration=duration, pass_num=pass_num, status="diagnose_error")
        return {
            "fixer_passes": [{
                "pass": pass_num,
                "status": "diagnose_error",
                "duration_s": duration,
                "typecheck_passing": False,
                "lint_passing": False,
                "tests_passing": False,
                "build_passing": False,
                "typecheck_exit": -1,
                "lint_exit": -1,
                "tests_exit": -1,
                "build_exit": -1,
                "error": f"{type(exc).__name__}: {exc}",
                "message_count": 0,
                "tool_counts": {},
                "files_written": [],
                "shell_runs": [],
                "final_summary": "",
            }],
            "fixer_pass_index": fixer_pass_index + 1,
        }

    typecheck_passing = diag["typecheck_passing"]
    lint_passing = diag["lint_passing"]
    tests_passing = diag["tests_passing"]
    build_passing = diag["build_passing"]

    # All clean — no fix needed
    if typecheck_passing and lint_passing and tests_passing and build_passing:
        duration = round(time.monotonic() - diag_start, 2)
        logger.info(f"{NODE}: pass {pass_num} clean — all checks passing")
        log_node_end(NODE, thread_id, duration=duration, pass_num=pass_num, status="clean")
        return {
            "fixer_passes": [{
                "pass": pass_num,
                "status": "clean",
                "duration_s": duration,
                "typecheck_passing": True,
                "lint_passing": True,
                "tests_passing": True,
                "build_passing": True,
                "typecheck_exit": 0,
                "lint_exit": 0,
                "tests_exit": 0,
                "build_exit": 0,
                "message_count": 0,
                "tool_counts": {},
                "files_written": [],
                "shell_runs": [],
                "final_summary": "Typecheck + lint + tests + build clean; no fixes needed.",
            }],
            "fixer_pass_index": fixer_pass_index + 1,
        }

    # If only build is failing (tsc+lint+tests pass), give up after 2 attempts.
    # Using >= 2 (not >= 1) ensures the fixer gets at least one agent attempt at the build
    # error even when the previous pass was spent fixing lint (during which build is skipped).
    build_only_failing = typecheck_passing and lint_passing and tests_passing and not build_passing
    if build_only_failing and fixer_pass_index >= 2:
        duration = round(time.monotonic() - diag_start, 2)
        logger.warning(f"{NODE}: pass {pass_num} build still failing after {fixer_pass_index} attempt(s) — giving up on build")
        log_node_end(NODE, thread_id, duration=duration, pass_num=pass_num, status="build_remaining")
        return {
            "fixer_passes": [{
                "pass": pass_num,
                "status": "build_remaining",
                "duration_s": duration,
                "typecheck_passing": typecheck_passing,
                "lint_passing": lint_passing,
                "tests_passing": tests_passing,
                "build_passing": False,
                "typecheck_exit": diag["typecheck"]["exit_code"],
                "lint_exit": diag["lint"]["exit_code"],
                "tests_exit": diag["tests"]["exit_code"],
                "build_exit": diag["build"]["exit_code"],
                "message_count": 0,
                "tool_counts": {},
                "files_written": [],
                "shell_runs": [],
                "final_summary": f"Build errors remain after {fixer_pass_index} fix attempt(s) — forwarding to code reviewer.",
            }],
            "fixer_pass_index": fixer_pass_index + 1,
        }

    logger.info(
        f"{NODE}: pass {pass_num} — typecheck exit={diag['typecheck']['exit_code']}, "
        f"lint exit={diag['lint']['exit_code']}, "
        f"tests exit={diag['tests']['exit_code']}, "
        f"build exit={diag['build']['exit_code']} — spawning subagent"
    )

    tools = [*fs_tools_for(workspace), shell_tool_for(workspace), *get_context7_tools()]
    system_prompt = load_prompt("fixer.md")
    llm = get_builder_chat_model()
    agent = create_react_agent(model=llm, tools=tools, prompt=system_prompt)

    task = _format_task(pass_num, diag, review_required_fixes=review_required_fixes, mvp_complete=mvp_complete)
    pass_started = time.monotonic()

    try:
        result = await agent.ainvoke(
            {"messages": [HumanMessage(content=task)]},
            config={"recursion_limit": PER_PASS_RECURSION_LIMIT},
        )
    except Exception as exc:
        logger.exception(f"{NODE}: pass {pass_num} agent crashed: {exc}")
        duration = round(time.monotonic() - pass_started, 2)
        log_node_end(NODE, thread_id, duration=duration, pass_num=pass_num, status="agent_error")
        return {
            "fixer_passes": [{
                "pass": pass_num,
                "status": "agent_error",
                "duration_s": duration,
                "typecheck_passing": typecheck_passing,
                "lint_passing": lint_passing,
                "tests_passing": tests_passing,
                "build_passing": build_passing,
                "typecheck_exit": diag["typecheck"]["exit_code"],
                "lint_exit": diag["lint"]["exit_code"],
                "tests_exit": diag["tests"]["exit_code"],
                "build_exit": diag["build"]["exit_code"],
                "error": f"{type(exc).__name__}: {exc}",
                "message_count": 0,
                "tool_counts": {},
                "files_written": [],
                "shell_runs": [],
                "final_summary": "",
            }],
            "fixer_pass_index": fixer_pass_index + 1,
        }

    summary = _summarize(result.get("messages", []))
    duration = round(time.monotonic() - pass_started, 2)
    logger.info(
        f"{NODE}: pass {pass_num} agent done — "
        f"{len(summary['files_written'])} files touched, "
        f"{summary['message_count']} msgs"
    )
    log_node_end(NODE, thread_id, duration=duration, pass_num=pass_num, status="fixed")

    return {
        "fixer_passes": [{
            "pass": pass_num,
            "status": "fixed",
            "duration_s": duration,
            "typecheck_passing": typecheck_passing,
            "lint_passing": lint_passing,
            "tests_passing": tests_passing,
            "build_passing": build_passing,
            "typecheck_exit": diag["typecheck"]["exit_code"],
            "lint_exit": diag["lint"]["exit_code"],
            "tests_exit": diag["tests"]["exit_code"],
            "build_exit": diag["build"]["exit_code"],
            **summary,
        }],
        "fixer_pass_index": fixer_pass_index + 1,
    }
