from __future__ import annotations

import uuid
from pathlib import Path

from app.core.settings import get_settings


class WorkspacePathError(ValueError):
    """Raised when a provided path would escape the workspace."""


class Workspace:
    """A per-project, path-traversal-safe filesystem sandbox.

    All file/shell tools operate through a Workspace to guarantee:
    - every path resolves *inside* $WORKSPACE_ROOT/<project_id>/
    - relative paths like `../..` are rejected before any I/O
    """

    def __init__(self, project_id: str | uuid.UUID):
        self._project_id = str(project_id)
        settings = get_settings()
        root = Path(settings.workspace_root).expanduser().resolve()
        self._root = (root / self._project_id).resolve()

    @property
    def project_id(self) -> str:
        return self._project_id

    @property
    def root(self) -> Path:
        return self._root

    def ensure_exists(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)

    def resolve(self, rel_path: str | Path) -> Path:
        """Resolve a workspace-relative path, rejecting any escape attempt.

        Accepts strings or Path objects. Empty string / "." → the workspace root.
        Absolute paths are rejected outright.
        """
        p = Path(rel_path) if not isinstance(rel_path, Path) else rel_path
        if p.is_absolute():
            raise WorkspacePathError(
                f"absolute paths are not allowed: {rel_path!r}"
            )

        candidate = (self._root / p).resolve()
        if not _is_relative_to(candidate, self._root) and candidate != self._root:
            raise WorkspacePathError(
                f"path escapes workspace: {rel_path!r} → {candidate}"
            )
        return candidate

    def __repr__(self) -> str:
        return f"Workspace(project_id={self._project_id!r}, root={self._root})"


def _is_relative_to(path: Path, other: Path) -> bool:
    # Python 3.9+ has Path.is_relative_to; guard defensively for clarity.
    try:
        path.relative_to(other)
        return True
    except ValueError:
        return False
