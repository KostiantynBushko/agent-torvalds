"""Rule R1 — importing the package imports nothing of the agent.

The test is a **subprocess**, because ``sys.modules`` of the test process is
already polluted by everything pytest has collected: an in-process assertion
would pass for the wrong reason and keep passing after the first careless
``from components.ollama_config import get_ollama_base_url``.

Why this is a rule and not a nicety: the first such import gives every test of
this module the agent's package tree, its ``conftest.py`` and its
``db_toolkit_config.yaml``, and the package stops being testable alone.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

#: The repository, two directories above this file.
REPO_ROOT = Path(__file__).resolve().parents[2]

#: What the package must not put in ``sys.modules`` when it is imported.
FORBIDDEN = (
    "llama_index",
    "components",
    "toolkits",
    "agent_tool_retriever",
    "project_manager",
    "chat_manager",
)


def _loaded_modules(code: str) -> set[str]:
    """Run *code* in a fresh interpreter and return the modules it left loaded."""
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return set(completed.stdout.split())


def test_importing_the_package_imports_nothing_of_the_agent() -> None:
    """``import RAG`` leaves the agent's packages out of ``sys.modules``."""
    loaded = _loaded_modules("import sys, RAG; print('\\n'.join(sorted(sys.modules)))")
    assert loaded, "the subprocess printed nothing"
    leaked = sorted(set(FORBIDDEN) & loaded)
    assert leaked == [], f"importing RAG imported {leaked}"


def test_the_public_names_are_importable_without_the_agent() -> None:
    """Every name of ``__all__`` resolves, and still pulls in nothing."""
    code = (
        "import sys, RAG;"
        "missing = [n for n in RAG.__all__ if not hasattr(RAG, n)];"
        "print('missing', missing);"
        "print('\\n'.join(sorted(sys.modules)))"
    )
    loaded = _loaded_modules(code)
    assert "missing" in loaded
    assert not set(FORBIDDEN) & loaded


def test_the_command_line_runs_without_the_agent() -> None:
    """``python -m RAG --help`` works from a clean interpreter."""
    completed = subprocess.run(
        [sys.executable, "-m", "RAG", "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "build" in completed.stdout
