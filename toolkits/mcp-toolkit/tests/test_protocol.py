"""
Tests of the protocol of the MCP client.

The protocol is a small set of JSON-RPC methods.  The tests check the
two rules that are easy to miss: the pagination of ``tools/list`` and
the shape of the answer of ``tools/call``.

They live inside the hyphenated package directory, so they use
**relative** imports (``from ..protocol import ...``).  The module-local
``tests/`` directory must **not** contain an ``__init__.py`` - see the
layout contract in ``test_package_layout.py``.
"""

from __future__ import annotations

import json
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from typing import Any, Dict, List, Optional

from ..protocol import call_tool, list_prompts, list_resources, list_tools
from ..session import McpSession
from ..transport import HttpTransport
from .mock_server import MockMcpServer, a_tool


class PagingServer:
    """A mock server that answers ``tools/list`` with pages."""

    def __init__(self, pages: List[List[Dict[str, Any]]]) -> None:
        self.pages = pages
        self.requests: List[Dict[str, Any]] = []
        self._server: Optional[ThreadingHTTPServer] = None

    def start(self) -> str:
        """Start the server and return its endpoint."""
        paging = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
                """Keep the output of the tests clean."""

            def do_POST(self) -> None:  # noqa: N802
                """One JSON-RPC message per POST."""
                length = int(self.headers.get("Content-Length") or 0)
                message = json.loads(self.rfile.read(length).decode("utf-8"))
                request_id = message.get("id")
                method = message.get("method")
                params = message.get("params") or {}

                if method == "initialize":
                    result = {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "serverInfo": {"name": "paging", "version": "1.0.0"},
                    }
                elif method == "tools/list":
                    paging.requests.append(params)
                    index = len(paging.requests) - 1
                    page = paging.pages[index] if index < len(paging.pages) else []
                    result = {"tools": page}
                    if index + 1 < len(paging.pages):
                        result["nextCursor"] = f"cursor-{index + 1}"
                else:
                    result = {}

                body = json.dumps(
                    {"jsonrpc": "2.0", "id": request_id, "result": result}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(
            target=self._server.serve_forever, daemon=True
        ).start()
        host, port = self._server.server_address[0], self._server.server_address[1]
        self.url = f"http://{host}:{port}/mcp"
        return self.url

    def stop(self) -> None:
        """Stop the server."""
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


class TestListTools(unittest.TestCase):
    """The reading of the catalog of a server."""

    def setUp(self) -> None:
        self.server = MockMcpServer(
            tools=[a_tool("one"), a_tool("two"), a_tool("three")]
        )
        self.url = self.server.start()
        self.transport = HttpTransport(self.url, timeout=10.0)
        self.session = McpSession(self.transport, server_name="mock")
        self.session.initialize()

    def tearDown(self) -> None:
        self.session.close()
        self.server.stop()

    def test_every_tool_of_the_server_is_returned(self):
        """The catalog of the server is returned whole."""
        tools = list_tools(self.session)
        self.assertEqual([tool["name"] for tool in tools], ["one", "two", "three"])

    def test_the_cursor_is_followed(self):
        """A server that paginates is read to the end."""
        paging = PagingServer(
            pages=[[a_tool("one")], [a_tool("two")], [a_tool("three")]]
        )
        url = paging.start()
        transport = HttpTransport(url, timeout=10.0)
        session = McpSession(transport, server_name="paging")
        try:
            session.initialize()
            tools = list_tools(session)
            self.assertEqual(
                [tool["name"] for tool in tools], ["one", "two", "three"]
            )
            self.assertEqual(len(paging.requests), 3)
            self.assertEqual(paging.requests[1].get("cursor"), "cursor-1")
        finally:
            session.close()
            paging.stop()

    def test_a_server_that_answers_nothing_is_a_protocol_error(self):
        """A server that answers the request with no tools is a failure."""
        from ..errors import McpProtocolError

        class Empty:
            """A server that answers the request with nothing."""

            server_name = "empty"

            def call_with_retry(self, method, params=None):
                return {}

        with self.assertRaises(McpProtocolError):
            list_tools(Empty())


class TestCallTool(unittest.TestCase):
    """The calling of a tool of a server."""

    def setUp(self) -> None:
        self.server = MockMcpServer(tools=[a_tool("ping")])
        self.url = self.server.start()
        self.transport = HttpTransport(self.url, timeout=10.0)
        self.session = McpSession(self.transport, server_name="mock")
        self.session.initialize()

    def tearDown(self) -> None:
        self.session.close()
        self.server.stop()

    def test_the_call_reaches_the_server(self):
        """The arguments of the model are passed on to the server."""
        call_tool(self.session, "ping", {"n": 3})
        self.assertEqual(self.server.calls, [("ping", {"n": 3})])

    def test_the_answer_comes_back(self):
        """The answer of the server is returned as it is."""
        result = call_tool(self.session, "ping", {"n": 3})
        self.assertFalse(result["isError"])
        self.assertIn("ping ran with", result["content"][0]["text"])

    def test_a_tool_that_fails_is_not_an_exception(self):
        """The ``isError`` flag of the answer is not an exception."""
        failing = MockMcpServer(tools=[a_tool("boom")], fail_on="boom")
        url = failing.start()
        transport = HttpTransport(url, timeout=10.0)
        session = McpSession(transport, server_name="mock")
        try:
            session.initialize()
            result = call_tool(session, "boom", {})
            self.assertTrue(result["isError"])
        finally:
            session.close()
            failing.stop()


class TestResourcesAndPrompts(unittest.TestCase):
    """The resources and the prompts of a server."""

    def setUp(self) -> None:
        self.server = MockMcpServer()
        self.url = self.server.start()
        self.transport = HttpTransport(self.url, timeout=10.0)
        self.session = McpSession(self.transport, server_name="mock")
        self.session.initialize()

    def tearDown(self) -> None:
        self.session.close()
        self.server.stop()

    def test_a_server_without_resources_has_none(self):
        """A server that offers no resources answers with an empty list."""
        self.assertEqual(list_resources(self.session), [])

    def test_a_server_without_prompts_has_none(self):
        """A server that offers no prompts answers with an empty list."""
        self.assertEqual(list_prompts(self.session), [])


if __name__ == "__main__":
    unittest.main()
