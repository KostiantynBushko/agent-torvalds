"""
The context of the project the agent runs in, ready for the TUI state.

The TUI shows a project in its sidebar, and the artifact of ``Ctrl+A`` is
written **under that project** -- the artifact is about that code, and it
stays with it.  The state carries the place in ``project_path``, and this
module is the one decision that fills it.

The place is **the root the agent runs in** -- ``--project-path`` when the
operator gave one, the current directory otherwise -- and not the first
project of the registry.  There are two reasons, and both were found the
hard way:

1. ``list_projects()`` does not carry a ``path`` in its payload at all, so
   the registry cannot be asked where a project is;
2. the first entry of a registry is not the project the operator is in.
   A workspace with five registered projects has five paths, and the one
   that matters is the one the agent was started in.

The names of the project come from the registry, and a registry that
fails leaves them empty -- but the path is set whatever the registry did,
because a place that depends on a lookup that may fail is a place that
sometimes falls back to the home directory without saying so.

Usage:
    from components.tui.project_context import project_context

    context = project_context(project_root, payload)
    state.update_project_context(**context)

Retriever Keywords: project, context, path, root, registry, artifact,
active project, workspace
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


def project_context(
    project_root: Any,
    payload: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """The context of the active project, as ``update_project_context`` wants it.

    Args:
        project_root: The absolute root the agent runs in.  It becomes
            ``project_path``, and it is used even when the registry is
            silent: the artifact of ``Ctrl+A`` is written under it.
        payload: The answer of ``list_projects``, parsed.  ``None`` -- or
            anything that is not a mapping -- means the registry could
            not be read.

    Returns:
        The keyword arguments of
        :meth:`components.tui.state_bridge.TuiState.update_project_context`:
        ``project_name``, ``project_type``, ``project_path`` and
        ``registered_projects``.
    """
    entries: List[Dict[str, Any]] = []
    if isinstance(payload, dict):
        found = payload.get("projects")
        if isinstance(found, list):
            entries = [entry for entry in found if isinstance(entry, dict)]

    first = entries[0] if entries else {}

    return {
        "project_name": first.get("name", "") or "",
        "project_type": first.get("type", "") or "",
        # The root the agent runs in, never the registry's first entry.
        "project_path": str(project_root) if project_root else "",
        "registered_projects": [
            entry.get("name", "") for entry in entries if entry.get("name")
        ],
    }
