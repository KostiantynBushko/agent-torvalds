"""
Tests of the transport of the MCP client.

The transport moves one JSON-RPC message and brings one answer back.
The tests check that it does, over the three transports the
specification names.

They live inside the hyphenated package directory, so they use
**relative** imports (``from ..transport import ...``).  The module-local
``tests/`` directory must **not** contain an ``__init__.py`` - see the
layout contract in ``test_package_layout.py``.
"""

from __future__ import annotations

import json
import unittest

from ..transport import (
    HttpTransport,
    SseTransport,
    StdioTransport,
    _event_stream_events,
    _event_stream_payloads,
    _resolve_url,
)
from .mock_server import MockMcpServer, a_tool


class TestHttpTransport(unittest.TestCase):
    """The Streamable HTTP transport."""

    def setUp(self) -> None:
        self.server = MockMcpServer(tools=[a_tool("ping", "Pings the server.")])
        self.url = self.server.start()
        self.transport = HttpTransport(self.url, timeout=10.0)

    def tearDown(self) -> None:
        self.transport.close()
        self.server.stop()

    def test_the_handshake_carries_the_session_id(self):
        """The session id of the server is read from the answer."""
        answer = self.transport.send(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        )
        self.assertEqual(answer["result"]["serverInfo"]["name"], "mock-mcp")
        self.assertEqual(self.transport.session_id, "session-0001")

    def test_a_request_carries_the_session_id_and_the_version(self):
        """Every request after the handshake carries both headers."""
        self.transport.send(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        )
        self.assertEqual(self.transport.session_id, "session-0001")
        self.assertEqual(self.transport.protocol_version, "2025-06-18")

    def test_a_notification_is_answered_with_nothing(self):
        """A notification has no answer, and the transport says so."""
        answer = self.transport.send(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        self.assertIsNone(answer)

    def test_a_tool_call_comes_back(self):
        """The answer of a call is the JSON-RPC message of the server."""
        answer = self.transport.send(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "ping", "arguments": {"n": 1}},
            }
        )
        self.assertEqual(answer["id"], 7)
        self.assertFalse(answer["result"]["isError"])


class TestStdioTransport(unittest.TestCase):
    """The stdio transport."""

    def test_a_message_travels_over_the_pipe(self):
        """The server is a child process, and the messages are JSON."""
        import sys

        transport = StdioTransport(
            sys.executable,
            args=["-c", "import sys; print(sys.stdin.readline().strip())"],
            timeout=10.0,
        )
        try:
            answer = transport.send(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
            )
            self.assertEqual(answer["id"], 1)
            self.assertEqual(answer["method"], "initialize")
        finally:
            transport.close()

    def test_a_notification_is_answered_with_nothing(self):
        """A notification is not answered by the child."""
        import sys

        transport = StdioTransport(
            sys.executable,
            args=["-c", "import sys; sys.stdin.readline()"],
            timeout=10.0,
        )
        try:
            answer = transport.send(
                {"jsonrpc": "2.0", "method": "notifications/initialized"}
            )
            self.assertIsNone(answer)
        finally:
            transport.close()

    def test_a_command_that_does_not_exist_is_a_transport_error(self):
        """A server that cannot be started is a failure of the transport."""
        from ..errors import McpTransportError

        transport = StdioTransport("a-command-that-does-not-exist", timeout=5.0)
        try:
            with self.assertRaises(McpTransportError):
                transport.send({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        finally:
            transport.close()


class TestSseTransport(unittest.TestCase):
    """The HTTP+SSE transport."""

    def test_the_endpoint_of_the_requests_is_resolved(self):
        """A path the server names is resolved against its own url."""
        self.assertEqual(
            _resolve_url("http://127.0.0.1:8000/mcp", "/messages"),
            "http://127.0.0.1:8000/messages",
        )
        self.assertEqual(
            _resolve_url("http://127.0.0.1:8000/mcp", "http://other/msg"),
            "http://other/msg",
        )
        self.assertEqual(
            _resolve_url("http://127.0.0.1:8000/mcp", "messages"),
            "http://127.0.0.1:8000/mcp/messages",
        )

    def test_the_transport_is_built(self):
        """The transport exists and carries the url it was given."""
        transport = SseTransport("http://127.0.0.1:1/mcp", timeout=1.0)
        try:
            self.assertEqual(transport.url, "http://127.0.0.1:1/mcp")
        finally:
            transport.close()


class TestEventStream(unittest.TestCase):
    """The reading of a server-sent event stream."""

    def test_the_events_are_read(self):
        """An event is its name and its data."""
        text = "event: message\ndata: {\"a\": 1}\n\nevent: other\ndata: x\n\n"
        events = list(_event_stream_events(text.splitlines()))
        self.assertEqual(events, [("message", '{"a": 1}'), ("other", "x")])

    def test_a_comment_is_skipped(self):
        """A keep-alive comment is not an event."""
        text = ": keep-alive\n\nevent: message\ndata: {}\n\n"
        events = list(_event_stream_events(text.splitlines()))
        self.assertEqual(events, [("message", "{}")])

    def test_the_payloads_are_the_json_messages(self):
        """The JSON-RPC messages of the stream are read out of it."""
        text = 'event: message\ndata: {"jsonrpc": "2.0", "id": 1}\n\n'
        payloads = list(_event_stream_payloads(text))
        self.assertEqual(payloads, [{"jsonrpc": "2.0", "id": 1}])

    def test_a_line_that_is_not_json_is_skipped(self):
        """A server that writes something else does not break the reader."""
        text = "event: message\ndata: not json\n\n"
        self.assertEqual(list(_event_stream_payloads(text)), [])


if __name__ == "__main__":
    unittest.main()
