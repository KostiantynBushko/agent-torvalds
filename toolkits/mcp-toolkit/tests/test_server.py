"""
Tests of the server of the MCP client.

A server is a place the agent can reach.  The tests check that it is
reached, that it offers what it says it offers, and that a server that
is not there is a failure of the transport and not of the agent.

They live inside the hyphenated package directory, so they use
**relative** imports (``from ..server import ...``).  The module-local
``tests/`` directory must **not** contain an ``__init__.py`` - see the
layout contract in ``test_package_layout.py``.
"""

from __future__ import annotations

import unittest

from ..errors import McpTransportError
from ..server import McpServer, ServerConfig
from .mock_server import MockMcpServer, a_tool


class TestServerConfig(unittest.TestCase):
    """How a server is reached."""

    def test_the_http_transport_needs_a_url(self):
        """A server with no url cannot be reached over http."""
        config = ServerConfig(name="example", transport="http")
        with self.assertRaises(McpTransportError):
            config.build_transport()

    def test_the_stdio_transport_needs_a_command(self):
        """A server with no command cannot be reached over stdio."""
        config = ServerConfig(name="files", transport="stdio")
        with self.assertRaises(McpTransportError):
            config.build_transport()

    def test_a_transport_the_client_does_not_speak_is_refused(self):
        """A transport that is not one of the three is a failure."""
        config = ServerConfig(name="example", transport="carrier-pigeon")
        with self.assertRaises(McpTransportError):
            config.build_transport()

    def test_the_http_transport_is_built(self):
        """A server with a url is reached over http."""
        config = ServerConfig(name="example", transport="http", url="http://127.0.0.1:1/mcp")
        transport = config.build_transport()
        self.assertEqual(transport.url, "http://127.0.0.1:1/mcp")
        transport.close()

    def test_the_stdio_transport_is_built(self):
        """A server with a command is reached over stdio."""
        config = ServerConfig(name="files", transport="stdio", command="npx")
        transport = config.build_transport()
        self.assertEqual(transport.command, "npx")
        transport.close()


class TestServer(unittest.TestCase):
    """A server that answers."""

    def setUp(self) -> None:
        self.mock = MockMcpServer(tools=[a_tool("ping", "Pings the server.")])
        self.url = self.mock.start()
        self.server = McpServer(
            ServerConfig(name="mock", transport="http", url=self.url)
        )

    def tearDown(self) -> None:
        self.server.close()
        self.mock.stop()

    def test_connecting_opens_the_session(self):
        """The handshake is done when the server is connected."""
        session = self.server.connect()
        self.assertTrue(session.initialized)
        self.assertEqual(session.server_info["name"], "mock-mcp")

    def test_the_tools_of_the_server_are_listed(self):
        """The catalog of the server is read."""
        self.server.connect()
        tools = self.server.list_tools()
        self.assertEqual([tool["name"] for tool in tools], ["ping"])

    def test_a_tool_is_called(self):
        """A call reaches the server."""
        self.server.connect()
        result = self.server.call_tool("ping", {"n": 1})
        self.assertFalse(result["isError"])
        self.assertEqual(self.mock.calls, [("ping", {"n": 1})])

    def test_a_server_that_is_not_there_is_a_transport_error(self):
        """A server that does not answer is a failure of the transport."""
        server = McpServer(
            ServerConfig(
                name="gone",
                transport="http",
                url="http://127.0.0.1:1/mcp",
                timeout=2.0,
            )
        )
        with self.assertRaises(McpTransportError):
            server.connect()

    def test_closing_the_server_closes_the_session(self):
        """The session is released when the server is closed."""
        self.server.connect()
        self.server.close()
        self.assertIsNone(self.server.session)


if __name__ == "__main__":
    unittest.main()
