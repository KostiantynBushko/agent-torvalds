"""
Tests that assert the layout, packaging and import contract of the toolkit.

The toolkit directory **is** the package.  These tests are the permanent guard
for that rule, for the LlamaIndex-free half of the toolkit, and for the two
states the adapter can be in — off, where it hands the agent no tool at all,
and on, where it hands it two.

They live inside the hyphenated package directory, so they use **relative**
imports.  The suite runs under ``--import-mode=importlib``, which
``pytest.ini`` sets through ``addopts``.
"""

from __future__ import annotations

import ast
import importlib
import os
import subprocess
import sys
from pathlib import Path

from .. import __name__ as PACKAGE_NAME

#: The repository root - three levels up from this file:
#: <root>/toolkits/project-rag-toolkit/tests/test_package_layout.py
REPO_ROOT = Path(__file__).resolve().parents[3]

#: The package directory.
PKG_DIR = REPO_ROOT / "toolkits" / "project-rag-toolkit"

#: The package-local test directory.
PKG_TESTS = PKG_DIR / "tests"

#: The modules the package is made of.
PACKAGE_MODULES = (
    "__init__.py",
    "settings.py",
    "tools.py",
    "agent_project_rag_toolkit.py",
)

#: The agent adapter - the one module of the package that knows about
#: LlamaIndex.  It lives inside the package, next to the code it adapts.
ADAPTER_FILE = "agent_project_rag_toolkit.py"

#: The environment of a subprocess that imports the toolkit without the
#: variables of the machine it runs on.
CLEAN_ENV = {
    key: value
    for key, value in os.environ.items()
    if not key.startswith(("TORVALDS_", "OLLAMA_"))
}


def _module_imports(path: Path) -> list[tuple[int, str]]:
    """Return the (line, module) of every import statement in a file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[tuple[int, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            found.append((node.lineno, node.module or ""))

    return found


def _run(code: str, cwd: Path | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    """Run *code* in a subprocess from the repository root."""
    environment = dict(CLEAN_ENV if env is None else env)
    environment["PYTHONPATH"] = str(REPO_ROOT)
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(cwd or REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=120,
        env=environment,
    )


# ---------------------------------------------------------------------------
# The flat layout
# ---------------------------------------------------------------------------


def test_the_package_directory_has_the_exact_name():
    """The directory name is case-sensitive and must match exactly."""
    assert PKG_DIR.name == "project-rag-toolkit"
    assert PKG_DIR.is_dir()


def test_every_module_of_the_package_sits_in_the_package_root():
    """The source files live directly in the toolkit directory."""
    for name in PACKAGE_MODULES:
        assert (PKG_DIR / name).is_file(), f"missing {name}"


def test_the_package_is_not_buried_one_level_deeper():
    """There is no nested package directory and no ``src/`` level."""
    assert not (PKG_DIR / "project_rag_toolkit").exists()
    assert not (PKG_DIR / "src").exists()


def test_the_package_has_no_stray_modules():
    """Only the modules of the package may live in the package root."""
    found = {path.name for path in PKG_DIR.glob("*.py")} - set(PACKAGE_MODULES)

    assert found == set(), f"unexpected modules in the package root: {sorted(found)}"


def test_the_package_local_test_directory_has_no_init_py():
    """An __init__.py here breaks the relative imports and aborts collection."""
    assert not (PKG_TESTS / "__init__.py").exists()


def test_the_package_local_tests_are_collected_by_a_bare_pytest_run():
    """A bare pytest run must pick the package-local tests up."""
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "--no-header"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=600,
    )

    assert "test_package_layout.py" in result.stdout


# ---------------------------------------------------------------------------
# The import rules
# ---------------------------------------------------------------------------


def test_the_package_uses_relative_imports():
    """No module of the package may import it by its absolute name."""
    offenders = [
        f"{path.name}:{line} -> {module}"
        for path in sorted(PKG_DIR.glob("*.py"))
        for line, module in _module_imports(path)
        if module.split(".")[0] in ("toolkits", "project_rag_toolkit")
    ]

    assert offenders == [], f"absolute package imports found: {offenders}"


def test_the_package_declares_the_canonical_alias():
    """The package carries a code-level reference to its import name."""
    from .. import __toolkit_alias__

    assert __toolkit_alias__ == "project_rag_toolkit"


def test_the_alias_resolves_to_this_package():
    """The alias registered by ``toolkits/__init__.py`` is this package."""
    package = importlib.import_module("toolkits.project-rag-toolkit")
    alias = importlib.import_module("toolkits.project_rag_toolkit")

    assert alias is package
    assert sys.modules["toolkits.project_rag_toolkit"] is package
    assert PACKAGE_NAME == "toolkits.project-rag-toolkit"


def test_the_package_declares_a_version():
    """The package version is exposed as __version__."""
    from .. import __version__

    assert __version__ == "0.1.0"


def _reads_the_environment(path: Path) -> bool:
    """Whether a file *reads* ``os.environ`` - prose about it is not a read."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Attribute)
            and node.attr == "environ"
            and isinstance(node.value, ast.Name)
            and node.value.id == "os"
        ):
            return True
    return False


def test_the_environment_is_read_in_one_module_only():
    """``settings.py`` owns the variables of this toolkit; nothing else reads them.

    The engine has the same rule for its own package (R3 of the proposal).
    A variable read in two files is a variable an operator cannot reason about.
    The check is AST-based: a docstring that mentions ``os.environ`` is prose,
    and prose is allowed.
    """
    offenders = [
        path.name
        for path in sorted(PKG_DIR.glob("*.py"))
        if path.name != "settings.py" and _reads_the_environment(path)
    ]

    assert offenders == [], f"the environment is read outside settings.py: {offenders}"


def test_the_settings_module_is_where_the_variables_are_read():
    """The other half of the rule: the one module that owns them, reads them."""
    assert _reads_the_environment(PKG_DIR / "settings.py")


# ---------------------------------------------------------------------------
# The LlamaIndex boundary
# ---------------------------------------------------------------------------


def _llamaindex_imports_under_the_package() -> list[str]:
    """Return every LlamaIndex import under the package, adapter included."""
    return [
        f"{path}:{line} -> {module}"
        for path in sorted(PKG_DIR.rglob("*.py"))
        for line, module in _module_imports(path)
        if module.split(".")[0] == "llama_index"
    ]


def test_r1_no_llamaindex_import_in_the_library_half():
    """The adapter is the single, named exception to the rule."""
    adapter_prefix = str(PKG_DIR / ADAPTER_FILE)
    offenders = [
        entry for entry in _llamaindex_imports_under_the_package()
        if not entry.startswith(adapter_prefix)
    ]

    assert offenders == [], f"LlamaIndex imports found: {offenders}"


def test_r1b_the_adapter_is_the_only_llamaindex_dependent_module():
    """The adapter must exist, and it must be the one that imports it."""
    assert (PKG_DIR / ADAPTER_FILE).is_file()

    adapter_prefix = str(PKG_DIR / ADAPTER_FILE)
    adapter_imports = [
        entry for entry in _llamaindex_imports_under_the_package()
        if entry.startswith(adapter_prefix)
    ]

    assert adapter_imports, "the adapter does not import LlamaIndex any more"


def test_r1c_importing_the_library_does_not_import_llamaindex():
    """The behavioural guarantee behind the rule, in a clean subprocess."""
    for statement in (
        "import toolkits",
        "import importlib, toolkits; importlib.import_module('toolkits.project-rag-toolkit')",
        "from toolkits.project_rag_toolkit import search_project",
    ):
        result = _run(
            f"import sys; {statement}; "
            "print('LEAK' if 'llama_index' in sys.modules else 'CLEAN')"
        )

        assert result.returncode == 0, result.stderr
        assert "CLEAN" in result.stdout, f"{statement} pulled in LlamaIndex: {result.stdout}"


def test_the_library_half_imports_the_engine_and_nothing_of_the_agent():
    """The toolkit calls ``RAG``; it never reaches into the agent's packages."""
    forbidden = ("components", "project_manager", "toolkits", "agent_tool_retriever")
    for name in ("settings.py", "tools.py"):
        modules = [module.split(".")[0] for _, module in _module_imports(PKG_DIR / name)]
        assert not set(modules) & set(forbidden), f"{name} imports the agent: {modules}"
        assert "RAG" in modules, f"{name} does not import the engine at all"


# ---------------------------------------------------------------------------
# The two states of the adapter
# ---------------------------------------------------------------------------


def test_the_adapter_is_reachable_through_the_alias():
    """The adapter is a submodule of the package, reached through the alias."""
    result = _run(
        "from toolkits.project_rag_toolkit.agent_project_rag_toolkit import get_all_tools; "
        "print('OK' if callable(get_all_tools) else 'BROKEN')"
    )

    assert result.returncode == 0, result.stderr
    assert "OK" in result.stdout


def test_the_adapter_hands_the_agent_nothing_when_the_index_is_off(tmp_path):
    """The default: the agent is exactly the agent it was before this toolkit."""
    env = dict(CLEAN_ENV)
    env["PYTHONPATH"] = str(REPO_ROOT)

    result = _run(
        "from toolkits.project_rag_toolkit.agent_project_rag_toolkit import get_all_tools; "
        "print(len(get_all_tools()))",
        cwd=tmp_path,
        env=env,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "0"


def test_the_adapter_hands_the_agent_two_tools_when_the_index_is_on(tmp_path):
    """On means the two tools of section 5, and no build at start-up."""
    env = dict(CLEAN_ENV)
    env["PYTHONPATH"] = str(REPO_ROOT)
    env["TORVALDS_PROJECT_INDEX"] = "true"

    result = _run(
        "from toolkits.project_rag_toolkit.agent_project_rag_toolkit import get_all_tools; "
        "tools = get_all_tools(); "
        "print(len(tools)); "
        "print(' '.join(sorted(tool.metadata.name for tool in tools)))",
        cwd=tmp_path,
        env=env,
    )

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0] == "2"
    assert lines[1].split() == ["project_index_status", "search_project"]
    assert not (tmp_path / ".torvalds").exists(), "the first index was built at start-up"


def test_a_missing_toolkit_does_not_break_import_toolkits():
    """R5 of the toolkit convention: the shim degrades, it does not raise."""
    result = _run("import toolkits; print('OK')")

    assert result.returncode == 0, result.stderr
    assert "OK" in result.stdout
