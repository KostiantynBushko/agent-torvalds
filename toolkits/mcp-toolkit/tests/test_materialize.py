"""
Tests of the materialization of the tools of a server.

The materialization is the bridge between the two vocabularies: the
server describes its tools in the language of the protocol, and the
model asks in the language of the task.  The tests check that the
bridge holds - the name is prefixed and not rewritten, the hint of the
server reaches the description, the schema of the server is the schema
of the tool, and the answer of the server is flattened.

They live inside the hyphenated package directory, so they use
**relative** imports (``from ..materialize import ...``).  The
module-local ``tests/`` directory must **not** contain an ``__init__.py``
- see the layout contract in ``test_package_layout.py``.
"""

from __future__ import annotations

import unittest

from ..materialize import materialize_tools, sanitize_name, tool_name
from ..server import McpServer, ServerConfig
from .mock_server import a_tool


def _server(description: str = "", name: str = "example") -> McpServer:
    """A server that is not connected, for the materialization."""
    return McpServer(
        ServerConfig(
            name=name,
            transport="http",
            url="http://127.0.0.1:1/mcp",
            description=description,
        )
    )


class TestNames(unittest.TestCase):
    """The names of the tools of a server."""

    def test_the_name_of_the_server_is_put_in_front(self):
        """The name of the tool is kept, and the server is put in front."""
        self.assertEqual(
            tool_name("example", "TaskToolset.CreateTask"),
            "mcp__example__TaskToolset.CreateTask",
        )

    def test_the_words_of_the_tool_survive_the_prefix(self):
        """The retriever looks for the words of the name, and they are there."""
        name = tool_name("example", "TaskToolset.CreateTask")
        self.assertIn("TaskToolset", name)
        self.assertIn("CreateTask", name)

    def test_the_sanitizing_is_the_one_of_the_model(self):
        """Every character the model does not allow becomes an underscore."""
        self.assertEqual(sanitize_name("TaskToolset.CreateTask"), "TaskToolset_CreateTask")
        self.assertEqual(sanitize_name("github/create_issue"), "github_create_issue")


class TestMaterialize(unittest.TestCase):
    """The tools of a server, as the tools of the agent."""

    def test_the_tools_are_materialized(self):
        """Every tool of the server becomes a tool of the agent."""
        server = _server()
        tools = materialize_tools(
            server,
            [a_tool("TaskToolset.CreateTask"), a_tool("TaskToolset.ListTasks")],
        )
        self.assertEqual(len(tools), 2)
        self.assertEqual(tools[0].name, "mcp__example__TaskToolset.CreateTask")

    def test_the_hint_of_the_server_reaches_the_description(self):
        """The sentence of the server is prepended to the description."""
        server = _server(description="An example server: the tasks it keeps.")
        tools = materialize_tools(server, [a_tool("CreateTask", "Creates a task.")])
        description = tools[0].description
        self.assertIn("An example server: the tasks it keeps.", description)
        self.assertIn("Creates a task.", description)

    def test_the_description_carries_the_category(self):
        """The category is what the selection menu groups the tools by."""
        server = _server()
        tools = materialize_tools(server, [a_tool("CreateTask", "Creates a task.")])
        self.assertIn("Category: MCP (example)", tools[0].description)

    def test_the_schema_of_the_server_is_the_schema_of_the_tool(self):
        """The model sees the arguments the server expects."""
        server = _server()
        tools = materialize_tools(
            server,
            [
                a_tool(
                    "CreateTask",
                    "Creates a task.",
                    properties={
                        "title": {"type": "string", "description": "The title."},
                        "labels": {"type": "array", "description": "The labels."},
                    },
                    required=["title"],
                )
            ],
        )
        parameters = tools[0].model.model_json_schema()
        self.assertIn("title", parameters["properties"])
        self.assertIn("labels", parameters["properties"])
        self.assertEqual(parameters["required"], ["title"])

    def test_a_collision_is_resolved_after_the_sanitizing(self):
        """Two names that become one name of the model are both reachable."""
        server = _server()
        tools = materialize_tools(
            server,
            [a_tool("TaskToolset.CreateTask"), a_tool("TaskToolset_CreateTask")],
        )
        names = [tool.name for tool in tools]
        self.assertEqual(len(set(names)), 2)
        self.assertEqual(
            sanitize_name(names[0]), "mcp__example__TaskToolset_CreateTask"
        )

    def test_a_tool_without_a_name_is_left_out(self):
        """A tool the server does not name is not a tool."""
        server = _server()
        tools = materialize_tools(server, [{"description": "No name."}])
        self.assertEqual(tools, [])

    def test_the_answer_of_the_server_is_flattened(self):
        """The answer of the protocol is a list of blocks; the model reads text."""
        from ..materialize import _flatten

        self.assertEqual(
            _flatten({"content": [{"type": "text", "text": "hello"}]}), "hello"
        )
        self.assertEqual(
            _flatten(
                {
                    "content": [
                        {"type": "text", "text": "one"},
                        {"type": "text", "text": "two"},
                    ]
                }
            ),
            "one\ntwo",
        )

    def test_a_tool_that_failed_is_reported_and_not_raised(self):
        """The ``isError`` flag of the answer is not an exception."""
        from ..materialize import _flatten

        result = _flatten(
            {"content": [{"type": "text", "text": "it broke"}], "isError": True}
        )
        self.assertIn("it broke", result)
        self.assertTrue(result.startswith("Error:"))

    def test_an_image_is_named_and_not_dropped(self):
        """A block the model cannot read is still reported."""
        from ..materialize import _flatten

        result = _flatten({"content": [{"type": "image", "data": "..."}]})
        self.assertIn("image", result)


if __name__ == "__main__":
    unittest.main()
