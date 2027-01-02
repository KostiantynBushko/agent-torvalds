"""
The boundary of the shell - it is a library of the core and not a view.

The shell was written for the console, and it is not the console's: the
two interfaces of the agent - the multi-window TUI and the classic CLI -
can both carry it, and the second one has no panes at all.  The tests here
hold the direction of the dependency, which is the whole point of the
move: **the console imports the shell, and the shell imports nothing of
the console.**

A boundary that is only written down in a docstring is a boundary that the
next change crosses, so it is checked here: the module is imported in a
process of its own, and the modules it brought with it are read.
"""

import ast
import subprocess
import sys
from pathlib import Path

#: The root of the repository, from the file of this test.
ROOT = Path(__file__).resolve().parents[3]


def test_the_shell_imports_nothing_of_the_console():
    """No ``components``, no ``rich``, no TUI: the core is a library."""
    program = (
        "import sys, core.shell;"
        "print(sorted(m for m in sys.modules"
        " if m.startswith(('components', 'rich'))))"
    )

    finished = subprocess.run(
        [sys.executable, "-c", program],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )

    assert finished.returncode == 0, finished.stderr
    assert finished.stdout.strip() == "[]", (
        "the shell brought the console with it: "
        f"{finished.stdout.strip()}"
    )


def _imported_modules(path: Path) -> set:
    """The modules a file imports, as the names are written."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
        elif isinstance(node, ast.ImportFrom) and node.level:
            names.add("." * node.level)
    return names


def test_the_views_of_the_console_are_built_on_the_shell():
    """The two views of the TUI draw the shell, and they import it from the core."""
    views = ROOT / "components" / "tui"

    for name in ("shell_transcript.py", "shell_input.py"):
        modules = _imported_modules(views / name)
        assert "core.shell" in modules or "core.shell.state" in modules, (
            f"{name} does not import the shell from the core: the views are "
            "built on the library, and not the other way round"
        )
        moved = {
            "components.tui.shell_state",
            "components.tui.shell_mode",
            "components.tui.shell_runner",
        }
        assert not (moved & modules), (
            f"{name} still reaches a shell module that lives in the console: "
            f"{sorted(moved & modules)}"
        )
