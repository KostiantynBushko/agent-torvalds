"""
Tests for ``\\mcp`` - the catalog of the MCP servers, shown to the operator.

The command answers one question - *what does each enabled server of the
file actually offer?* - with a live ``tools/list`` request per server.
The tests below hold three things down:

* **the rendering**: what the pane shows for a server that answered, for
  one that did not, for one with no tools, and for a machine with no
  enabled server at all;
* **the isolation of the failures**: one dead server does not hide the
  tools of the healthy one;
* **the absence of the tool selection**: the command reads the file of
  the servers and the protocol, and it imports nothing of the selection
  and calls no tool.

The probe tests are **hermetic**: the file of the servers is a temporary
file that points at the mock server of the toolkit and at a port that
nothing listens on, so they never touch the file of the operator and
never reach a server that is not there for the purpose.

Run with:
    pytest tests/test_mcp_view.py -v
"""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.tui.mcp_view import (  # noqa: E402
    ServerTools,
    collect_servers,
    handle_mcp_command_markdown,
    render_servers_markdown,
)

#: The variable that points at the file of the servers.  The tests use
#: it so that the file of the operator is never read.
CONFIG_ENV_VAR = "TORVALDS_MCP_CONFIG"


def _a_tool(name: str, description: str = "") -> dict:
    """One tool in the shape of the protocol."""
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": {}},
    }


def _a_closed_port() -> int:
    """
    A port of the loopback interface that nothing listens on.

    Returns:
        The port.  A connection to it is refused at once, which is the
        cheapest way to have a server that does not answer.
    """
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


class _TheFileOfTheServers:
    """
    A file of the servers, and the environment pointed at it.

    The fixture is a context manager: the file is written, the variable
    that the toolkit reads is set, and both are put back on the way out.
    """

    def __init__(self, body: str) -> None:
        self.body = body
        self._path = None
        self._previous_env = None

    def __enter__(self) -> Path:
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(self.body)
        self._path = Path(handle.name)

        self._previous_env = os.environ.get(CONFIG_ENV_VAR)
        os.environ[CONFIG_ENV_VAR] = str(self._path)
        return self._path

    def __exit__(self, *exc_info) -> None:
        if self._previous_env is None:
            os.environ.pop(CONFIG_ENV_VAR, None)
        else:
            os.environ[CONFIG_ENV_VAR] = self._previous_env
        if self._path is not None:
            self._path.unlink(missing_ok=True)


class _AMockServer:
    """A mock MCP server of the toolkit, started and stopped."""

    def __init__(self, tools) -> None:
        self._tools = tools
        self._mock = None
        self.url = ""

    def __enter__(self) -> "_AMockServer":
        from toolkits.mcp_toolkit.tests.mock_server import MockMcpServer

        self._mock = MockMcpServer(tools=self._tools)
        self.url = self._mock.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self._mock.stop()


class TestTheRendering(unittest.TestCase):
    """What the document pane shows, without a server anywhere near."""

    def test_a_server_that_answered_lists_its_tools(self):
        """The name, the count and one row per tool."""
        markdown = render_servers_markdown(
            [
                ServerTools(
                    name="example",
                    transport="http",
                    description="The tasks and the projects they belong to.",
                    tools=[
                        _a_tool("TaskToolset.CreateTask", "Creates a task."),
                        _a_tool("TaskToolset.ListTasks", "Returns the tasks."),
                    ],
                )
            ]
        )

        self.assertIn("# 🔌 MCP Servers", markdown)
        self.assertIn("## 🔌 example · http", markdown)
        self.assertIn("_The tasks and the projects they belong to._", markdown)
        self.assertIn("**2 tools.**", markdown)
        self.assertIn("| 1 | `TaskToolset.CreateTask` | Creates a task. |", markdown)
        self.assertIn("| 2 | `TaskToolset.ListTasks` | Returns the tasks. |", markdown)

    def test_the_summary_line_counts_the_servers(self):
        """The header says how many were asked and how many answered."""
        markdown = render_servers_markdown(
            [
                ServerTools(name="one", tools=[_a_tool("a"), _a_tool("b")]),
                ServerTools(name="two", tools=[_a_tool("c")]),
            ]
        )

        self.assertIn(
            "**2 servers enabled · 2 answered · 3 tools in total.**", markdown
        )
        self.assertNotIn("did not answer;", markdown)

    def test_no_enabled_server_is_not_a_failure(self):
        """The off state is explained, and it does not read as "0 tools"."""
        markdown = render_servers_markdown([], config_path=Path.home() / ".config/torvalds/mcp.toml")

        self.assertIn("**No MCP server is enabled.**", markdown)
        self.assertIn("`~/.config/torvalds/mcp.toml`", markdown)
        self.assertNotIn("| # | Tool |", markdown)

    def test_a_server_that_did_not_answer_is_one_line_of_text(self):
        """A dead server is reported, and it does not abort the document."""
        markdown = render_servers_markdown(
            [
                ServerTools(
                    name="gmail",
                    transport="stdio",
                    error="The connection was refused.",
                ),
                ServerTools(name="files", tools=[_a_tool("read_file", "Reads.")]),
            ]
        )

        self.assertIn("## ❌ gmail · stdio", markdown)
        self.assertIn("**The server did not answer.** The connection was refused.", markdown)
        self.assertIn("1 of them did not answer;", markdown)
        # The healthy one is still shown in full.
        self.assertIn("## 🔌 files · http", markdown)
        self.assertIn("| 1 | `read_file` | Reads. |", markdown)

    def test_a_server_with_no_tools_says_so(self):
        """An empty catalog is a sentence, not an empty table."""
        markdown = render_servers_markdown([ServerTools(name="empty")])

        self.assertIn("_The server answered, and offers no tools._", markdown)
        self.assertNotIn("| # | Tool |", markdown)

    def test_a_description_cannot_break_the_table(self):
        """A pipe or a newline from a server stays inside its cell."""
        markdown = render_servers_markdown(
            [
                ServerTools(
                    name="odd",
                    tools=[_a_tool("t", "one | two\nthree")],
                )
            ]
        )

        row = [line for line in markdown.splitlines() if line.startswith("| 1 |")]
        self.assertEqual(len(row), 1)
        self.assertIn("one \\| two three", row[0])

    def test_the_command_never_calls_a_tool(self):
        """The document says so, and it is the whole point of ``tools/list``."""
        markdown = render_servers_markdown([ServerTools(name="one", tools=[_a_tool("a")])])

        self.assertIn("No tool was called and nothing was changed.", markdown)


class TestTheProbe(unittest.TestCase):
    """The request itself, against the mock server of the toolkit."""

    def _mock_tools(self):
        from toolkits.mcp_toolkit.tests.mock_server import a_tool

        return [
            a_tool("TaskToolset.CreateTask", "Creates a task in a project."),
            a_tool("TaskToolset.ListTasks", "Returns the tasks of a project."),
        ]

    def test_the_tools_of_the_server_reach_the_document(self):
        """One live tools/list request, and its answer in the pane."""
        with _AMockServer(self._mock_tools()) as mock:
            with _TheFileOfTheServers(
                f"""
[[servers]]
name = "example"
transport = "http"
url = "{mock.url}"
timeout = 10
enabled = true
description = "An example server: the tasks it keeps."
"""
            ):
                markdown = handle_mcp_command_markdown()

        self.assertIn("## 🔌 example · http", markdown)
        self.assertIn("**2 tools.**", markdown)
        self.assertIn("`TaskToolset.CreateTask`", markdown)
        self.assertIn("`TaskToolset.ListTasks`", markdown)
        self.assertIn("**1 server enabled · 1 answered · 2 tools in total.**", markdown)

    def test_a_server_that_is_switched_off_is_never_asked(self):
        """``enabled = false`` means the server is not in the document."""
        with _AMockServer(self._mock_tools()) as mock:
            with _TheFileOfTheServers(
                f"""
[[servers]]
name = "example"
transport = "http"
url = "{mock.url}"
timeout = 10
enabled = true

[[servers]]
name = "switched-off"
transport = "http"
url = "http://127.0.0.1:{_a_closed_port()}/mcp"
timeout = 5
enabled = false
"""
            ):
                markdown = handle_mcp_command_markdown()

        self.assertIn("## 🔌 example · http", markdown)
        self.assertNotIn("switched-off", markdown)
        self.assertIn("**1 server enabled ·", markdown)

    def test_a_dead_server_does_not_hide_a_healthy_one(self):
        """The failures are isolated: the healthy catalog is shown in full."""
        with _AMockServer(self._mock_tools()) as mock:
            with _TheFileOfTheServers(
                f"""
[[servers]]
name = "example"
transport = "http"
url = "{mock.url}"
timeout = 10
enabled = true

[[servers]]
name = "gone"
transport = "http"
url = "http://127.0.0.1:{_a_closed_port()}/mcp"
timeout = 5
enabled = true
"""
            ):
                servers = collect_servers()
                markdown = render_servers_markdown(servers)

        by_name = {server.name: server for server in servers}
        self.assertTrue(by_name["example"].answered)
        self.assertEqual(by_name["example"].count, 2)
        self.assertFalse(by_name["gone"].answered)
        self.assertTrue(by_name["gone"].error)

        self.assertIn("## ❌ gone · http", markdown)
        self.assertIn("`TaskToolset.CreateTask`", markdown)
        self.assertIn("**2 servers enabled · 1 answered · 2 tools in total.**", markdown)

    def test_the_command_touches_nothing_of_the_tool_selection(self):
        """No selection module is imported by asking the servers."""
        with _AMockServer(self._mock_tools()) as mock:
            with _TheFileOfTheServers(
                f"""
[[servers]]
name = "example"
transport = "http"
url = "{mock.url}"
timeout = 10
enabled = true
"""
            ):
                before = set(sys.modules)
                handle_mcp_command_markdown()
                imported = set(sys.modules) - before

        self.assertEqual(
            [name for name in imported if "agent_tool_selection" in name],
            [],
            "the command imported the tool selection",
        )
        self.assertEqual(
            [name for name in imported if "agent_mcp_toolkit" in name],
            [],
            "the command imported the framework half of the toolkit",
        )

    def test_the_mock_server_received_no_tool_call(self):
        """``tools/list`` is read-only - the server was asked, not used."""
        with _AMockServer(self._mock_tools()) as mock:
            with _TheFileOfTheServers(
                f"""
[[servers]]
name = "example"
transport = "http"
url = "{mock.url}"
timeout = 10
enabled = true
"""
            ):
                handle_mcp_command_markdown()
            calls = list(mock._mock.calls)

        self.assertEqual(calls, [])


class TestTheEmptyFile(unittest.TestCase):
    """The off state of a machine with no server at all."""

    def test_no_servers_at_all(self):
        """An absent file is the off state, and the pane names the file it read."""
        with _TheFileOfTheServers("") as path:
            markdown = handle_mcp_command_markdown()

        self.assertIn("**No MCP server is enabled.**", markdown)
        # The file it *read*, not the default: a second installation or a
        # TORVALDS_MCP_CONFIG of the operator must not be misreported.
        self.assertIn(str(path), markdown)
        self.assertNotIn("## ", markdown)


if __name__ == "__main__":
    unittest.main()
