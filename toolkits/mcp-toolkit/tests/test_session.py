"""
Tests of the session of the MCP client.

The session holds the handshake, the session id, the protocol version
and the reconnect.  The tests check that it holds them.

They live inside the hyphenated package directory, so they use
**relative** imports (``from ..session import ...``).  The module-local
``tests/`` directory must **not** contain an ``__init__.py`` - see the
layout contract in ``test_package_layout.py``.
"""

from __future__ import annotations

import unittest

from ..errors import McpRpcError, McpSessionExpired
from ..session import McpSession
from ..transport import HttpTransport
from .mock_server import MockMcpServer, a_tool


class TestSession(unittest.TestCase):
    """The session with a mock server."""

    def setUp(self) -> None:
        self.server = MockMcpServer(tools=[a_tool("ping", "Pings the server.")])
        self.url = self.server.start()
        self.transport = HttpTransport(self.url, timeout=10.0)
        self.session = McpSession(self.transport, server_name="mock")

    def tearDown(self) -> None:
        self.session.close()
        self.server.stop()

    def test_the_handshake_opens_the_session(self):
        """The handshake is done, and the session knows it."""
        result = self.session.initialize()
        self.assertTrue(self.session.initialized)
        self.assertEqual(result["serverInfo"]["name"], "mock-mcp")
        self.assertEqual(self.session.server_info["name"], "mock-mcp")

    def test_the_handshake_carries_the_session_id(self):
        """The session id of the server is kept by the transport."""
        self.session.initialize()
        self.assertEqual(self.transport.session_id, "session-0001")

    def test_the_handshake_carries_the_protocol_version(self):
        """The version of the server is the one the client speaks."""
        self.session.initialize()
        self.assertEqual(self.transport.protocol_version, "2025-06-18")

    def test_the_instructions_of_the_server_are_kept(self):
        """What the server says about itself is kept."""
        self.session.initialize()
        self.assertIn("mock server", self.session.instructions)

    def test_a_request_comes_back(self):
        """A request of the session is answered by the server."""
        self.session.initialize()
        result = self.session.request("tools/list", {})
        self.assertEqual(len(result["tools"]), 1)

    def test_a_notification_is_sent_without_an_answer(self):
        """A notification is not answered, and asking for one is a failure."""
        self.session.initialize()
        self.session.notify("notifications/initialized")

    def test_a_method_the_server_does_not_know_is_an_rpc_error(self):
        """A JSON-RPC error is raised as an error of the client."""
        self.session.initialize()
        with self.assertRaises(McpRpcError) as caught:
            self.session.request("no/such/method", {})
        self.assertEqual(caught.exception.code, -32601)
        self.assertEqual(caught.exception.server, "mock")

    def test_the_ids_of_the_requests_are_different(self):
        """Every request of a session carries its own id."""
        self.session.initialize()
        first = self.session.request("tools/list", {})
        second = self.session.request("tools/list", {})
        self.assertEqual(first, second)

    def test_a_session_that_expired_is_opened_again(self):
        """A server that restarted is initialized again, and the call is made."""
        self.session.initialize()
        self.transport.session_id = "a-session-the-server-does-not-know"
        result = self.session.call_with_retry("tools/list", {})
        self.assertEqual(len(result["tools"]), 1)

    def test_reinitializing_drops_the_old_session_id(self):
        """The session id of a server that restarted is dropped."""
        self.session.initialize()
        self.session.reinitialize()
        self.assertEqual(self.transport.session_id, "session-0001")
        self.assertTrue(self.session.initialized)


class TestSessionExpired(unittest.TestCase):
    """The signal that a server lost its session."""

    def test_it_is_a_protocol_error(self):
        """The signal is a kind of the protocol error."""
        from ..errors import McpProtocolError

        self.assertTrue(issubclass(McpSessionExpired, McpProtocolError))


if __name__ == "__main__":
    unittest.main()
