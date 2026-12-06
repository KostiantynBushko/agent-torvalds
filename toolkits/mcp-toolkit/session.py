"""
The session of an MCP server.

A session is the conversation the client has with one server: the
handshake that opens it, the session id that identifies it, the
protocol version that travels with every request after it, and the
re-initialization that repairs it when the server restarts.

The rules the session holds, and where they come from:

| the rule | what the session does |
|---|---|
| the handshake | ``initialize`` and then the notification that follows it |
| the session id | the header on every request after the handshake |
| the protocol version | the header on every request after the handshake |
| the server can restart | the session dies with it; the client re-initializes |
| one call at a time | a lock around every call; the second call waits |

The last rule is not a rule of the specification but a rule of the
servers: the Unreal Engine Editor runs its tool calls on the game
thread and refuses a second one while the first is running.  A client
that fires calls in parallel loses the race, so the session serializes
them.

Category: Infrastructure / MCP
Retriever Keywords: mcp, session, handshake, initialize, session id,
                    protocol version, reconnect, lock
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Any, Dict, Optional

from .errors import McpProtocolError, McpRpcError, McpSessionExpired
from .transport import PROTOCOL_VERSION, Transport

logger = logging.getLogger(__name__)

__all__ = ["McpSession"]

#: The name the client gives itself in the handshake.
CLIENT_NAME = "agent-torvalds"

#: The version the client gives itself in the handshake.
CLIENT_VERSION = "0.1.0"


class McpSession:
    """The conversation with one MCP server.

    Attributes:
        transport: The transport the messages travel over.
        server_name: The name of the server, for the messages.
        server_info: What the server said about itself in the
            handshake.
        capabilities: The capabilities the server announced.
        instructions: The instructions the server gave, if it gave any.
        initialized: Whether the handshake is done.
    """

    def __init__(
        self,
        transport: Transport,
        server_name: str = "",
        client_name: str = CLIENT_NAME,
        client_version: str = CLIENT_VERSION,
    ) -> None:
        self.transport = transport
        self.server_name = server_name
        self.client_name = client_name
        self.client_version = client_version
        self.server_info: Dict[str, Any] = {}
        self.capabilities: Dict[str, Any] = {}
        self.instructions: str = ""
        self.initialized = False
        self._next_id = 0
        self._lock = threading.Lock()

    # -- the handshake ----------------------------------------------------

    def initialize(self) -> Dict[str, Any]:
        """Open the session.

        The handshake is two round trips: the ``initialize`` request
        and the notification that follows it.  The answer of the first
        carries the session id and the protocol version, and the
        transport keeps both.

        Returns:
            The result of the handshake.
        """
        result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {
                    "name": self.client_name,
                    "version": self.client_version,
                },
            },
        )
        self.server_info = result.get("serverInfo") or {}
        self.capabilities = result.get("capabilities") or {}
        self.instructions = result.get("instructions") or ""

        # The server may answer with a version of its own; the client
        # speaks that one from now on.
        negotiated = result.get("protocolVersion")
        if negotiated:
            self.transport.protocol_version = negotiated

        # The notification that closes the handshake.
        self.notify("notifications/initialized")
        self.initialized = True
        return result

    def reinitialize(self) -> Dict[str, Any]:
        """Open the session again, after the server restarted.

        The session id of a server that restarted is unknown to it, so
        the old one is dropped and the handshake is done from the
        beginning.
        """
        logger.info(
            "The MCP server %s lost its session; it is being initialized again.",
            self.server_name or "(unnamed)",
        )
        self.transport.session_id = None
        self.initialized = False
        return self.initialize()

    # -- the calls --------------------------------------------------------

    def request(
        self,
        method: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Send a request and bring the result back.

        A JSON-RPC error is raised as :class:`McpRpcError`; the
        result of a successful call is returned.

        Args:
            method: The name of the method.
            params: The parameters of the method.

        Returns:
            The result of the call.
        """
        with self._lock:
            request_id = self._next_id
            self._next_id += 1
            message: Dict[str, Any] = {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
            }
            if params is not None:
                message["params"] = params

            response = self.transport.send(message)

        if response is None:
            raise McpProtocolError(
                f"The server answered no result to the call {method}.",
                self.server_name,
            )

        error = response.get("error")
        if error:
            raise McpRpcError(
                str(error.get("message") or error),
                self.server_name,
                error.get("code"),
            )

        result = response.get("result")
        return result if isinstance(result, dict) else {}

    def notify(self, method: str, params: Optional[Dict[str, Any]] = None) -> None:
        """Send a notification - a message the server does not answer.

        Args:
            method: The name of the method.
            params: The parameters of the method.
        """
        with self._lock:
            message: Dict[str, Any] = {"jsonrpc": "2.0", "method": method}
            if params is not None:
                message["params"] = params
            self.transport.send(message)

    def call_with_retry(
        self,
        method: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Send a request, and try again once if the session is gone.

        A server that restarted answers ``404`` to a request that
        carries a session id it does not know.  The session is opened
        again and the call is made a second time.

        Args:
            method: The name of the method.
            params: The parameters of the method.

        Returns:
            The result of the call.
        """
        try:
            return self.request(method, params)
        except McpSessionExpired:
            self.reinitialize()
            return self.request(method, params)

    def close(self) -> None:
        """Release the transport."""
        self.transport.close()

    def __repr__(self) -> str:  # pragma: no cover - a debugging aid
        return (
            f"<McpSession {self.server_name or '(unnamed)'} "
            f"session={self.transport.session_id!r}>"
        )


def _dumps(payload: Dict[str, Any]) -> str:  # pragma: no cover - a helper
    """The JSON of a message, for the log."""
    return json.dumps(payload, sort_keys=True)
