"""
Regression tests for the MCP servers in the startup tool selection.

The operator chooses the MCP servers by writing the file of the servers
(``~/.config/torvalds/mcp.toml``).  The startup menu asks which
**toolkits** to load, and the servers of the operator are not a toolkit
choice: the operator has already made it by writing the file.  The
tools of the servers are therefore always with the agent, and the menu
does not offer them as a category to pick.

Before the fix the servers appeared in the menu as a category of their
own - "MCP (gmail) (30 tools)" - and the operator had to pick it, or
the tools of the servers were lost for the session.

The tests below lock that down:

* the menu does not carry a category of the MCP servers;
* the tools of the servers are in the selection whatever the operator
  picks;
* the same holds for the programmatic selection by category;
* the same holds for the menu of the multi-window console.

The tests are **hermetic**: they point the file of the servers at a
mock server of the toolkit, so they never touch the file of the
operator and never reach a server that is not there for the purpose.

Run with:
    pytest tests/test_mcp_tool_selection.py -v
"""

from __future__ import annotations

import builtins
import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

#: The name of the environment variable that points at the file of the
#: servers.  The tests use it so that the file of the operator is never
#: read.
CONFIG_ENV_VAR = "TORVALDS_MCP_CONFIG"


def _mock_server_module():
    """The mock server of the MCP toolkit, imported by its alias.

    The toolkit lives in a hyphenated directory, so it is reached
    through the alias that ``toolkits/__init__.py`` registers.
    """
    from toolkits.mcp_toolkit.tests.mock_server import MockMcpServer, a_tool

    return MockMcpServer, a_tool


class _McpServerFixture:
    """A mock MCP server, and a file of the servers that points at it.

    The fixture is a context manager: the server is started, the file
    of the servers is written, and the environment is pointed at the
    file.  The catalog of the session is reset on the way in and on the
    way out, so the tools of the server are read once and the next
    test starts with an empty catalog.
    """

    def __init__(self, server_name: str = "example") -> None:
        self.server_name = server_name
        self._previous_env = None
        self._path = None
        self._mock = None

    def __enter__(self):
        MockMcpServer, a_tool = _mock_server_module()

        self._mock = MockMcpServer(
            tools=[
                a_tool(
                    "TaskToolset.CreateTask",
                    "Creates a task in a project.",
                    properties={"title": {"type": "string", "description": "The title."}},
                    required=["title"],
                ),
                a_tool("TaskToolset.ListTasks", "Returns the tasks of a project."),
            ]
        )
        url = self._mock.start()

        import tempfile

        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(
                f"""
[[servers]]
name = "{self.server_name}"
transport = "http"
url = "{url}"
timeout = 30
enabled = true
description = "An example server: the tasks it keeps, the projects they belong to."
"""
            )
        self._path = Path(handle.name)

        self._previous_env = os.environ.get(CONFIG_ENV_VAR)
        os.environ[CONFIG_ENV_VAR] = str(self._path)

        self._reset_catalog()
        return self

    def __exit__(self, *exc_info) -> None:
        self._reset_catalog()
        if self._previous_env is None:
            os.environ.pop(CONFIG_ENV_VAR, None)
        else:
            os.environ[CONFIG_ENV_VAR] = self._previous_env
        self._mock.stop()
        self._path.unlink(missing_ok=True)

    @staticmethod
    def _reset_catalog() -> None:
        from toolkits.mcp_toolkit.agent_mcp_toolkit import reset_catalog

        reset_catalog()


class TestMcpToolsAreNotAMenuCategory(unittest.TestCase):
    """The menu must not offer the servers of the operator as a choice."""

    def test_the_rendered_menu_does_not_mention_the_servers(self):
        """The menu the operator reads must not name the servers.

        The menu is read from the **rendered** output of the selection
        flow, not from a re-derivation of the grouping: the test then
        fails when the flow puts the servers back into the menu, and
        not only when a helper changes.
        """
        from agent_tool_selection import select_tools_interactively

        with _McpServerFixture():
            buffer = io.StringIO()
            with patch.object(builtins, "input", return_value="1"):
                with redirect_stdout(buffer):
                    select_tools_interactively()

            output = buffer.getvalue()
            self.assertNotIn(
                "MCP (",
                output,
                "the menu offers the MCP servers as a category",
            )
            self.assertNotIn("mcp__", output)

    def test_the_menu_of_the_console_does_not_mention_the_servers(self):
        """The menu of the multi-window console does not name them either."""
        from components.tui.tool_selection_view import (
            discover_all_tools,
            select_tools_interactive_tui,
        )

        with _McpServerFixture():
            tools = discover_all_tools()
            self.assertTrue(
                any(t.metadata.name.startswith("mcp__") for t in tools),
                "the mock server answered, and its tools are not in the inventory",
            )

            rendered = []
            select_tools_interactive_tui(
                all_tools=tools,
                input_func=lambda prompt="": "1",
                output_func=rendered.append,
            )

            output = "\n".join(rendered)
            self.assertNotIn(
                "MCP (",
                output,
                "the menu offers the MCP servers as a category",
            )


class TestMcpToolsAreAlwaysSelected(unittest.TestCase):
    """The tools of the servers are with the agent whatever is picked."""

    def test_the_selection_carries_the_tools_of_the_servers(self):
        """Picking one category still brings the tools of the servers."""
        from agent_tool_selection import select_tools_interactively

        with _McpServerFixture():
            with patch.object(builtins, "input", return_value="1"):
                with redirect_stdout(io.StringIO()):
                    tools = select_tools_interactively()

            mcp_names = {t.metadata.name for t in tools if t.metadata.name.startswith("mcp__")}
            self.assertEqual(
                len(mcp_names),
                2,
                f"the tools of the servers are not in the selection: {mcp_names}",
            )

    def test_the_selection_of_the_console_names_the_servers(self):
        """The summary tells the operator the servers came along."""
        from agent_tool_selection import select_tools_interactively

        with _McpServerFixture():
            buffer = io.StringIO()
            with patch.object(builtins, "input", return_value="1"):
                with redirect_stdout(buffer):
                    select_tools_interactively()

            output = buffer.getvalue()
            self.assertIn("MCP servers", output)
            self.assertIn("always included", output)

    def test_the_programmatic_selection_carries_the_tools_of_the_servers(self):
        """The whitelist of the categories does not drop the servers."""
        from agent_tool_selection import select_tools_by_category

        with _McpServerFixture():
            tools = select_tools_by_category(categories=["Mathematics"])

            mcp_names = {t.metadata.name for t in tools if t.metadata.name.startswith("mcp__")}
            self.assertEqual(
                len(mcp_names),
                2,
                f"the tools of the servers are not in the selection: {mcp_names}",
            )

    def test_the_programmatic_selection_without_a_whitelist_keeps_the_servers(self):
        """An empty whitelist still leaves the tools of the servers."""
        from agent_tool_selection import select_tools_by_category

        with _McpServerFixture():
            tools = select_tools_by_category(categories=[])

            mcp_names = {t.metadata.name for t in tools if t.metadata.name.startswith("mcp__")}
            self.assertEqual(
                len(mcp_names),
                2,
                f"the tools of the servers are not in the selection: {mcp_names}",
            )


class TestMcpToolsInTheMultiWindowMenu(unittest.TestCase):
    """The menu of the multi-window console behaves the same way."""

    def test_the_selection_of_the_console_carries_the_tools_of_the_servers(self):
        """Picking one category still brings the tools of the servers."""
        from components.tui.tool_selection_view import (
            discover_all_tools,
            select_tools_interactive_tui,
        )

        with _McpServerFixture():
            tools = discover_all_tools()
            self.assertTrue(
                any(t.metadata.name.startswith("mcp__") for t in tools),
                "the mock server answered, and its tools are not in the inventory",
            )

            selected = select_tools_interactive_tui(
                all_tools=tools,
                input_func=lambda prompt="": "1",
                output_func=lambda text: None,
            )

            mcp_names = {t.metadata.name for t in selected if t.metadata.name.startswith("mcp__")}
            self.assertEqual(
                len(mcp_names),
                2,
                f"the tools of the servers are not in the selection: {mcp_names}",
            )


class TestIsMcpTool(unittest.TestCase):
    """The rule that tells a tool of a server from a tool of the agent."""

    def test_a_tool_of_a_server_is_a_tool_of_a_server(self):
        """The name of the tool carries the prefix of the toolkit."""
        from toolkits.mcp_toolkit.agent_mcp_toolkit import is_mcp_tool

        with _McpServerFixture():
            from toolkits.mcp_toolkit.agent_mcp_toolkit import get_all_tools

            tools = get_all_tools()
            self.assertTrue(tools)
            for tool in tools:
                self.assertTrue(is_mcp_tool(tool), tool.metadata.name)

    def test_a_tool_of_the_agent_is_not_a_tool_of_a_server(self):
        """A tool of a toolkit carries no prefix."""
        from toolkits.mcp_toolkit.agent_mcp_toolkit import is_mcp_tool

        from llama_index.core.tools import FunctionTool

        def _fn() -> str:
            """noop"""
            return "ok"

        tool = FunctionTool.from_defaults(
            fn=_fn,
            name="add_two_numbers",
            description="Add two numbers. Category: Mathematics",
        )
        self.assertFalse(is_mcp_tool(tool))


if __name__ == "__main__":
    unittest.main()
