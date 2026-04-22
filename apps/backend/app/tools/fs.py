from __future__ import annotations

from pathlib import Path

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from app.tools.workspace import Workspace, WorkspacePathError

_MAX_READ_BYTES = 512 * 1024  # 512 KiB
_MAX_WRITE_BYTES = 1 * 1024 * 1024  # 1 MiB

# Extensions where `\"` is essentially always a JSON-escape leak from the LLM
# rather than a legitimate escaped quote in source code.
_JSX_LIKE_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".css")


_XAI_LEAK_MARKERS = (
    "<xai:function_call",
    "</xai:function_call",
    "<xai:parameter",
    "</xai:parameter",
    "<function_call name=",
)


def _strip_xai_tool_leak(content: str) -> tuple[str, bool]:
    """Strip trailing xAI tool-call markup that leaks into tool arguments.

    Non-reasoning Grok sometimes writes its own tool-call XML directly into the
    `content` argument of `write_file` instead of emitting it as a structured
    tool call. The markup shows up as literal `<xai:function_call ...>` at the
    end of the file. Cut the content at the first such marker.
    """
    earliest = -1
    for marker in _XAI_LEAK_MARKERS:
        idx = content.find(marker)
        if idx != -1 and (earliest == -1 or idx < earliest):
            earliest = idx
    if earliest == -1:
        return content, False
    return content[:earliest].rstrip(), True


def _unescape_linewise(content: str) -> tuple[str, bool]:
    """Unescape a file that was written as a single line with literal `\\n`.

    Some LLMs emit tool arguments where `\\n` is passed as the two literal
    characters backslash + `n` instead of being decoded to a newline. On disk
    that becomes gibberish like `const x = 1;\\nconst y = 2;`. Detect this by
    looking for files with many `\\n` tokens but very few actual newlines,
    then unescape the common escape sequences.
    """
    escaped_n = content.count("\\n")
    actual_newlines = content.count("\n")
    # Fire only on clearly-escaped single-line content.
    if escaped_n < 4 or actual_newlines > (escaped_n // 4):
        return content, False
    # Order matters: unescape \\ last so we don't double-process.
    out = (
        content.replace("\\r\\n", "\n")
        .replace("\\n", "\n")
        .replace("\\t", "\t")
        .replace('\\"', '"')
        .replace("\\'", "'")
    )
    return out, True


def _sanitize_overescaped(path: str, content: str) -> tuple[str, dict | None]:
    """Clean up common LLM tool-call output bugs before writing to disk.

    Runs three independent passes in order:
      1. Strip trailing xAI tool-call markup (`<xai:function_call ...>`).
      2. If the file is clearly one line with literal `\\n` tokens, unescape.
      3. If the file has `\\"` throughout and no real `"`, unescape quotes.

    All three are conservative — they only fire when the content is clearly
    broken, so legitimate escapes inside string literals aren't corrupted.
    """
    if not path.endswith(_JSX_LIKE_EXTS):
        return content, None

    info: dict = {}
    working = content

    stripped, xai_hit = _strip_xai_tool_leak(working)
    if xai_hit:
        info["xai_markup_stripped"] = len(working) - len(stripped)
        working = stripped

    relined, newline_hit = _unescape_linewise(working)
    if newline_hit:
        info["newline_escapes_unescaped"] = working.count("\\n")
        working = relined

    escaped = working.count('\\"')
    has_real = ('="' in working) or (': "' in working) or ('("' in working)
    if escaped >= 2 and not has_real:
        info["quote_escapes_removed"] = escaped
        working = working.replace('\\"', '"')

    if not info:
        return content, None

    info["bytes_before"] = len(content.encode("utf-8"))
    info["bytes_after"] = len(working.encode("utf-8"))
    return working, info


class _ReadInput(BaseModel):
    path: str = Field(description="Workspace-relative path to read.")


class _WriteInput(BaseModel):
    path: str = Field(description="Workspace-relative path to write. Parent dirs are created.")
    content: str = Field(description="Full file content as UTF-8 text.")


class _ListInput(BaseModel):
    path: str = Field(default=".", description="Workspace-relative directory to list. '.' = root.")


class _EnsureDirInput(BaseModel):
    path: str = Field(description="Workspace-relative directory to create (mkdir -p).")


class _DeleteInput(BaseModel):
    path: str = Field(description="Workspace-relative file to delete. Directories are rejected.")


def _err(kind: str, message: str) -> dict:
    return {"ok": False, "error": kind, "message": message}


def fs_tools_for(workspace: Workspace) -> list[BaseTool]:
    """Return LangChain tools bound to this workspace.

    Every tool returns a JSON-serializable dict. Errors (path traversal, file
    missing, size caps, etc.) are returned as `{"ok": False, "error": ..., "message": ...}`
    — the agent reads them in the ToolMessage and recovers. Tools deliberately
    do NOT raise, so the ReAct loop never dies on a correctable mistake.
    """
    workspace.ensure_exists()

    def _safe(fn):
        def wrapped(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except WorkspacePathError as exc:
                return _err("path_escape", str(exc))
            except FileNotFoundError as exc:
                return _err("not_found", str(exc))
            except NotADirectoryError as exc:
                return _err("not_a_directory", str(exc))
            except IsADirectoryError as exc:
                return _err("is_a_directory", str(exc))
            except ValueError as exc:
                return _err("invalid", str(exc))
            except OSError as exc:
                return _err("io_error", f"{type(exc).__name__}: {exc}")
        return wrapped

    @_safe
    def read_file(path: str) -> dict:
        p = workspace.resolve(path)
        if not p.is_file():
            return _err("not_found", f"not a file: {path}")
        if p.stat().st_size > _MAX_READ_BYTES:
            return _err("too_large", f"file exceeds {_MAX_READ_BYTES} bytes: {path}")
        return {"ok": True, "path": path, "content": p.read_text(encoding="utf-8")}

    @_safe
    def write_file(path: str, content: str) -> dict:
        cleaned, sanitize_info = _sanitize_overescaped(path, content)
        data = cleaned.encode("utf-8")
        if len(data) > _MAX_WRITE_BYTES:
            return _err("too_large", f"content exceeds {_MAX_WRITE_BYTES} bytes")
        p = workspace.resolve(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        response: dict = {
            "ok": True,
            "path": str(p.relative_to(workspace.root)),
            "bytes_written": len(data),
        }
        if sanitize_info is not None:
            response["sanitized"] = sanitize_info
        return response

    @_safe
    def list_dir(path: str = ".") -> dict:
        p = workspace.resolve(path)
        if not p.exists():
            return {"ok": True, "path": path, "entries": [], "note": "directory does not exist"}
        if not p.is_dir():
            return _err("not_a_directory", f"not a directory: {path}")
        entries: list[dict] = []
        for child in sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name)):
            entries.append(
                {
                    "name": child.name,
                    "type": "dir" if child.is_dir() else "file",
                    "size": child.stat().st_size if child.is_file() else None,
                }
            )
        return {"ok": True, "path": path, "entries": entries}

    @_safe
    def ensure_dir(path: str) -> dict:
        p = workspace.resolve(path)
        p.mkdir(parents=True, exist_ok=True)
        return {
            "ok": True,
            "path": str(p.relative_to(workspace.root)) or ".",
            "created": True,
        }

    @_safe
    def delete_file(path: str) -> dict:
        p = workspace.resolve(path)
        if p.is_dir():
            return _err("is_a_directory", f"refuse to delete directory: {path}")
        if p.exists():
            p.unlink()
            return {"ok": True, "path": path, "deleted": True}
        return {"ok": True, "path": path, "deleted": False}

    return [
        StructuredTool.from_function(
            read_file,
            name="read_file",
            description=(
                "Read a UTF-8 text file from the project workspace. "
                "Returns {ok, path, content} on success; {ok: false, error, message} if missing."
            ),
            args_schema=_ReadInput,
        ),
        StructuredTool.from_function(
            write_file,
            name="write_file",
            description=(
                "Write a UTF-8 text file to the project workspace (creating parent dirs). "
                "This is the authoritative write path — the workspace on disk is source of truth."
            ),
            args_schema=_WriteInput,
        ),
        StructuredTool.from_function(
            list_dir,
            name="list_dir",
            description=(
                "List files and subdirectories at a workspace-relative path. "
                "Returns {ok, path, entries: [{name,type,size}...]}. Non-existent dirs return empty entries."
            ),
            args_schema=_ListInput,
        ),
        StructuredTool.from_function(
            ensure_dir,
            name="ensure_dir",
            description="Create a directory (and any missing parents) inside the workspace.",
            args_schema=_EnsureDirInput,
        ),
        StructuredTool.from_function(
            delete_file,
            name="delete_file",
            description="Delete a file inside the workspace. Refuses to delete directories.",
            args_schema=_DeleteInput,
        ),
    ]


__all__ = ["fs_tools_for", "WorkspacePathError", "Path"]
