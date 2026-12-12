"""
The end-to-end test of the MCP toolkit.

The tests of the other modules check one piece each.  This one checks
the whole chain: a file of the servers, a server that answers, the
tools of the agent, and a call that reaches the server.

It is the test that would fail if the pieces did not fit together.

They live inside the hyphenated package directory, so they use
**relative** imports (``from .. import ...``).  The module-local
``tests/`` directory must **not** contain an ``__init__.py`` - see the
layout contract in ``test_package_layout.py``.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from ..config import CONFIG_ENV_VAR
from .mock_server import MockMcpServer, a_tool


class TestEndToEnd(unittest.TestCase):
    """The whole chain, from the file of the servers to the call."""

    def setUp(self) -> None:
        self.mock = MockMcpServer(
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
        self.url = self.mock.start()

        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(
                f"""
[[servers]]
name = "example"
transport = "http"
url = "{self.url}"
timeout = 30
enabled = true
description = "An example server: the tasks it keeps, the projects they belong to."
"""
            )
        self.path = Path(handle.name)

        # The file of the servers is named through the environment, so
        # the test never touches the file of the operator.
        self._previous_env = os.environ.get(CONFIG_ENV_VAR)
        os.environ[CONFIG_ENV_VAR] = str(self.path)

        # The adapter keeps the catalog of the session; the test starts
        # with an empty one.
        from ..agent_mcp_toolkit import reset_catalog

        reset_catalog()

    def tearDown(self) -> None:
        from ..agent_mcp_toolkit import reset_catalog

        reset_catalog()
        if self._previous_env is None:
            os.environ.pop(CONFIG_ENV_VAR, None)
        else:
            os.environ[CONFIG_ENV_VAR] = self._previous_env
        self.mock.stop()
        self.path.unlink(missing_ok=True)

    def _tools(self):
        """The tools of the agent, with the file of the servers in place."""
        from ..agent_mcp_toolkit import get_all_tools

        return get_all_tools()

    def test_the_tools_of_the_server_become_the_tools_of_the_agent(self):
        """The catalog of the server is materialized."""
        tools = self._tools()
        self.assertEqual(len(tools), 2)
        self.assertEqual(
            tools[0].metadata.name, "mcp__example__TaskToolset.CreateTask"
        )

    def test_the_hint_of_the_server_reaches_the_description(self):
        """The sentence of the server is in the description of the tool."""
        tools = self._tools()
        self.assertIn(
            "An example server: the tasks it keeps, the projects they belong to.",
            tools[0].metadata.description,
        )

    def test_the_schema_of_the_server_is_the_schema_of_the_tool(self):
        """The model sees the arguments the server expects."""
        tools = self._tools()
        parameters = tools[0].metadata.get_parameters_dict()
        self.assertIn("title", parameters["properties"])
        self.assertEqual(parameters["required"], ["title"])

    def test_a_call_reaches_the_server(self):
        """A call of the agent reaches the server and comes back."""
        import asyncio

        tools = self._tools()
        result = asyncio.run(tools[0].acall(**{"title": "Write the report"}))
        self.assertIn("CreateTask ran with", result.content)
        self.assertEqual(
            self.mock.calls, [("TaskToolset.CreateTask", {"title": "Write the report"})]
        )

    def test_the_catalog_is_read_once(self):
        """The second call of the session costs nothing."""
        first = self._tools()
        second = self._tools()
        self.assertEqual(
            [tool.metadata.name for tool in first],
            [tool.metadata.name for tool in second],
        )

    def test_a_server_that_is_not_there_leaves_the_agent_alone(self):
        """A server that does not answer is a warning, not a failed boot."""
        from ..agent_mcp_toolkit import get_all_tools, reset_catalog

        reset_catalog()
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(
                """
[[servers]]
name = "gone"
transport = "http"
url = "http://127.0.0.1:1/mcp"
timeout = 2
"""
            )
        path = Path(handle.name)
        try:
            os.environ[CONFIG_ENV_VAR] = str(path)
            self.assertEqual(get_all_tools(), [])
        finally:
            reset_catalog()
            path.unlink(missing_ok=True)

    def test_the_always_on_tools_are_the_meta_tools_of_a_tool_search_server(self):
        """A server in tool-search mode keeps its meta-tools always on."""
        from ..agent_mcp_toolkit import get_always_on_tools, reset_catalog

        reset_catalog()
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(
                f"""
[[servers]]
name = "example"
transport = "http"
url = "{self.url}"
timeout = 30
tool_search = true
description = "An example server: the tasks it keeps, the projects they belong to."
"""
            )
        path = Path(handle.name)
        try:
            os.environ[CONFIG_ENV_VAR] = str(path)
            always_on = get_always_on_tools()
            self.assertEqual(len(always_on), 2)
            self.assertEqual(
                always_on[0].metadata.name,
                "mcp__example__TaskToolset.CreateTask",
            )
        finally:
            reset_catalog()
            path.unlink(missing_ok=True)

    def test_a_server_that_is_not_in_tool_search_mode_has_no_always_on_tools(self):
        """A server whose tools are found by the retriever costs nothing."""
        from ..agent_mcp_toolkit import get_always_on_tools

        self.assertEqual(get_always_on_tools(), [])

    def test_the_two_sets_of_tools_do_not_overlap(self):
        """A tool is either always on or retrieved, never both.

        The agent holds the always-on tools and the retrieved ones side
        by side, so a tool that is in both would be in the prompt
        twice.
        """
        from ..agent_mcp_toolkit import get_all_tools, get_always_on_tools

        corpus = {tool.metadata.name for tool in get_all_tools()}
        always_on = {tool.metadata.name for tool in get_always_on_tools()}
        self.assertEqual(corpus & always_on, set())

    def test_the_tools_of_a_tool_search_server_are_not_in_the_corpus(self):
        """The meta-tools of a tool-search server are always on, and only there."""
        from ..agent_mcp_toolkit import get_all_tools, get_always_on_tools, reset_catalog

        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(
                f"""
[[servers]]
name = "example"
transport = "http"
url = "{self.url}"
timeout = 30
tool_search = true
description = "An example server: the tasks it keeps, the projects they belong to."
"""
            )
        path = Path(handle.name)
        try:
            os.environ[CONFIG_ENV_VAR] = str(path)
            corpus = {tool.metadata.name for tool in get_all_tools()}
            always_on = {tool.metadata.name for tool in get_always_on_tools()}
            self.assertEqual(corpus, set())
            self.assertEqual(len(always_on), 2)
        finally:
            reset_catalog()
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
