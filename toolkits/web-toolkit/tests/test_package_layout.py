"""
Tests that assert the layout, packaging and import contract of the toolkit.

The toolkit directory **is** the package.  These tests are the permanent guard
for that rule, for the LlamaIndex-free half of the toolkit, and for the two
switches the adapter answers to.

They live inside the hyphenated package directory, so they use **relative**
imports.  The suite runs under ``--import-mode=importlib``, which
``pytest.ini`` sets through ``addopts``.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .. import __name__ as PACKAGE_NAME

#: The repository root - three levels up from this file:
#: <root>/toolkits/web-toolkit/tests/test_package_layout.py
REPO_ROOT = Path(__file__).resolve().parents[3]

#: The package directory.
PKG_DIR = REPO_ROOT / "toolkits" / "web-toolkit"

#: The files the layout promises, and the one place each is described.
EXPECTED_FILES = (
    "__init__.py",
    "settings.py",
    "tools.py",
    "brave_provider.py",
    "agent_web_toolkit.py",
    "README.md",
    "py.typed",
    "pyproject.toml",
)

#: The modules of the library half, which may not import the framework.
LIBRARY_HALF = (
    "__init__.py",
    "settings.py",
    "tools.py",
    "brave_provider.py",
)


class TestTheLayout:
    """The shape of the package, which is the shape of every toolkit here."""

    def test_the_package_directory_is_the_package(self):
        assert PACKAGE_NAME.endswith("web_toolkit") or "web" in PACKAGE_NAME

    def test_every_file_of_the_layout_exists(self):
        for name in EXPECTED_FILES:
            assert (PKG_DIR / name).is_file(), name

    def test_the_tests_directory_carries_no_init(self):
        """With an ``__init__.py`` pytest resolves the module against the root
        ``tests`` package and the relative imports fail."""
        assert (PKG_DIR / "tests").is_dir()
        assert not (PKG_DIR / "tests" / "__init__.py").exists()

    def test_the_four_suites_of_the_toolkit_exist(self):
        for name in (
            "test_package_layout.py",
            "test_settings.py",
            "test_tools.py",
            "test_session_wiring.py",
        ):
            assert (PKG_DIR / "tests" / name).is_file(), name

    def test_the_alias_is_declared_as_a_literal(self):
        """A computed alias is invisible to every static reader."""
        source = (PKG_DIR / "__init__.py").read_text(encoding="utf-8")
        assert '__toolkit_alias__ = "web_toolkit"' in source


class TestTheBoundary:
    """The library half knows no framework, and the adapter is the only one."""

    def test_no_module_of_the_library_half_imports_the_framework(self):
        for name in LIBRARY_HALF:
            source = (PKG_DIR / name).read_text(encoding="utf-8")
            assert "llama_index" not in source, name

    def test_the_adapter_is_the_module_that_imports_the_framework(self):
        source = (PKG_DIR / "agent_web_toolkit.py").read_text(encoding="utf-8")
        assert "from llama_index.core.tools import FunctionTool" in source

    def test_importing_the_package_imports_no_framework(self):
        code = (
            "import sys;"
            "import toolkits.web_toolkit;"
            "assert 'llama_index' not in sys.modules, 'the framework was imported'"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr

    def test_importing_the_package_opens_no_socket(self):
        """The library half pulls in the two core modules, which open nothing."""
        code = (
            "import socket\n"
            "class NoSocket(socket.socket):\n"
            "    def __init__(self, *a, **k):\n"
            "        raise AssertionError('a socket was opened at import')\n"
            "socket.socket = NoSocket\n"
            "import toolkits.web_toolkit\n"
            "print('ok')\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "ok"


class TestThePackaging:
    """The four obligations of a toolkit of this repository."""

    def test_the_pyproject_maps_the_hyphenated_directory_to_a_package(self):
        text = (PKG_DIR / "pyproject.toml").read_text(encoding="utf-8")
        assert 'packages = ["web_toolkit"]' in text
        assert 'web_toolkit = ["py.typed"]' in text

    def test_the_package_carries_its_typed_marker(self):
        assert (PKG_DIR / "py.typed").read_text(encoding="utf-8") == ""

    def test_the_readme_names_the_five_tools(self):
        text = (PKG_DIR / "README.md").read_text(encoding="utf-8")
        for tool in (
            "web_search",
            "web_open_page",
            "web_follow",
            "web_back",
            "web_close",
        ):
            assert tool in text, tool

    def test_the_readme_says_which_part_is_a_control(self):
        """A pause and a control are two different things, and the README says so."""
        text = (PKG_DIR / "README.md").read_text(encoding="utf-8")
        assert "not a security boundary" in text
        assert "egress policy" in text
