"""
A mock MCP server, for the tests of the toolkit.

The tests need a server that speaks the protocol: they have to open a
session, read a catalog, call a tool and see a failure.  A real server
would make the tests depend on a program that is not there, so this
module is one that is.

It speaks the **Streamable HTTP** transport, over the loopback
interface, on a port the operating system picks.  It is a model of a
server, not a server: it answers the methods the tests need and
nothing else.

The mock is **read-only** with respect to the machine: it writes no
file, it changes no configuration, and it talks to no service that is
not there for the purpose.

Category: Infrastructure / MCP
Retriever Keywords: mcp, mock, server, test, fixture, http, transport
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

#: The revision of the specification the mock speaks.
PROTOCOL_VERSION = "2025-06-18"

#: The session the mock hands out.
SESSION_ID = "session-0001"


def a_tool(
    name: str,
    description: str = "",
    properties: Optional[Dict[str, Any]] = None,
    required: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """One tool, in the shape of the protocol.

    Args:
        name: The name of the tool.
        description: The description of the tool.
        properties: The properties of the arguments of the tool.
        required: The names of the arguments that are required.

    Returns:
        The tool.
    """
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties or {},
            "required": required or [],
        },
    }


class MockMcpServer:
    """A mock MCP server on the loopback interface.

    Attributes:
        url: The endpoint of the server, once it is started.
        tools: The tools the server offers.
        calls: The tool calls the server received, in order.
        require_token: The bearer token the server insists on, when it
            insists on one.  The **handshake and the catalog stay open**
            and only ``tools/call`` is refused, which is the shape of
            the Gmail MCP server: a client that checks its credential
            while it connects learns nothing about it there.
    """

    def __init__(
        self,
        tools: Optional[List[Dict[str, Any]]] = None,
        server_name: str = "mock-mcp",
        fail_on: Optional[str] = None,
        require_token: Optional[str] = None,
    ) -> None:
        self.tools = list(tools or [])
        self.server_name = server_name
        self.fail_on = fail_on
        self.require_token = require_token
        self.calls: List[Tuple[str, Dict[str, Any]]] = []
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def _authorized(self, header: Optional[str]) -> bool:
        """Whether the credential a request carried is good enough.

        A server with no ``require_token`` accepts anything, which is
        what the tests that are not about credentials want.

        Args:
            header: The ``Authorization`` header of the request.

        Returns:
            Whether the call may go ahead.
        """
        if self.require_token is None:
            return True
        return header == f"Bearer {self.require_token}"

    def start(self) -> str:
        """Start the server and return its endpoint.

        Returns:
            The endpoint of the server.
        """
        mock = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
                """Keep the output of the tests clean."""

            def _send(
                self,
                code: int,
                payload: Optional[Dict[str, Any]],
                headers: Optional[Dict[str, str]] = None,
            ) -> None:
                body = b"" if payload is None else json.dumps(payload).encode("utf-8")
                self.send_response(code)
                if payload is not None:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_POST(self) -> None:  # noqa: N802
                """One JSON-RPC message per POST, as the spec says."""
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                try:
                    message = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    self._send(400, {"error": "the body is not JSON"})
                    return

                if "id" not in message:
                    # A notification is answered with 202 and no body.
                    self._send(202, None)
                    return

                request_id = message.get("id")
                method = message.get("method")
                params = message.get("params") or {}

                if method == "initialize":
                    self._send(
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": request_id,
                            "result": {
                                "protocolVersion": PROTOCOL_VERSION,
                                "capabilities": {"tools": {"listChanged": True}},
                                "serverInfo": {
                                    "name": mock.server_name,
                                    "version": "1.0.0",
                                },
                                "instructions": "The tools of the mock server.",
                            },
                        },
                        {"Mcp-Session-Id": SESSION_ID},
                    )
                    return

                if method == "tools/list":
                    self._send(
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": request_id,
                            "result": {"tools": mock.tools},
                        },
                    )
                    return

                if method == "tools/call":
                    name = params.get("name")
                    arguments = params.get("arguments") or {}
                    if not mock._authorized(self.headers.get("Authorization")):
                        # The shape of the answer of a Google endpoint: a
                        # 401 whose body is a JSON-RPC **result** carrying
                        # ``isError``.  It is not a JSON-RPC error, and a
                        # client that parses the body before it reads the
                        # status reports a broken tool instead of a broken
                        # sign-in - so the shape matters to the test.
                        self._send(
                            401,
                            {
                                "jsonrpc": "2.0",
                                "id": request_id,
                                "result": {
                                    "content": [
                                        {
                                            "type": "text",
                                            "text": "the request carries no good credential",
                                        }
                                    ],
                                    "isError": True,
                                },
                            },
                            {
                                "WWW-Authenticate": (
                                    'Bearer resource_metadata="https://example.test/'
                                    '.well-known/oauth-protected-resource/mcp"'
                                )
                            },
                        )
                        return
                    mock.calls.append((name, arguments))
                    if mock.fail_on and name == mock.fail_on:
                        self._send(
                            200,
                            {
                                "jsonrpc": "2.0",
                                "id": request_id,
                                "result": {
                                    "content": [
                                        {"type": "text", "text": "the tool failed"}
                                    ],
                                    "isError": True,
                                },
                            },
                        )
                        return
                    self._send(
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": request_id,
                            "result": {
                                "content": [
                                    {
                                        "type": "text",
                                        "text": f"{name} ran with {json.dumps(arguments)}",
                                    }
                                ],
                                "isError": False,
                            },
                        },
                    )
                    return

                self._send(
                    200,
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {"code": -32601, "message": f"Method not found: {method}"},
                    },
                )

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="mock-mcp-server",
            daemon=True,
        )
        self._thread.start()
        host, port = self._server.server_address[0], self._server.server_address[1]
        self.url = f"http://{host}:{port}/mcp"
        return self.url

    def stop(self) -> None:
        """Stop the server."""
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
