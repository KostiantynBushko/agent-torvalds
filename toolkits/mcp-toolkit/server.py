"""
One MCP server.

A server is a place the agent can reach: a filesystem, a database, a
browser.  This module is the whole of one of them - where it is, how
to reach it, what it offers, and how to close it again.

The configuration of a server is a plain dataclass, so the file of the
operator and the code of the agent agree on one shape.

Category: Infrastructure / MCP
Retriever Keywords: mcp, server, connect, list, call, close, configuration
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .errors import McpTransportError
from .protocol import call_tool, list_tools
from .session import McpSession
from .transport import HttpTransport, SseTransport, StdioTransport, Transport

logger = logging.getLogger(__name__)

__all__ = ["McpServer", "ServerConfig"]


@dataclass
class ServerConfig:
    """How one MCP server is reached.

    Attributes:
        name: The name of the server.  It is the prefix of the names of
            the tools of the server, so it has to be short and it has
            to be different from the names of the other servers.
        transport: How the messages travel - ``http``, ``stdio`` or
            ``sse``.
        url: The endpoint of the server, for the ``http`` and ``sse``
            transports.
        command: The program to run, for the ``stdio`` transport.
        args: The arguments of the program.
        env: The environment of the program, on top of the environment
            of the agent.
        headers: The headers every request to the server carries.  They
            are the way a server that wants a fixed key - an API token,
            a routing key - is reached over ``http`` or ``sse``.
        cwd: The working directory of the program.
        timeout: The seconds a single call may take.
        description: The sentence that says what the server is about.
            It is prepended to the description of every tool of the
            server, and it is what lets the retriever find the tools
            of the server: the server describes its tools in the
            language of the protocol, and the model asks in the
            language of the task.
        tool_search: Whether the server hides its catalog behind
            meta-tools.  A server in tool-search mode answers
            ``tools/list`` with a few meta-tools - the tools that
            describe and call the real ones - and the real catalog is
            behind them.  The retriever finds such a meta-tool only
            two to four times out of eight, so the meta-tools of such
            a server are kept **always on** instead.
        enabled: Whether the server is used at all.
        auth: How the server is authenticated - ``oauth`` for a server
            that wants a bearer token.  Empty means the server is
            reached with its static headers alone, or with none.
        oauth_client_info: The file of the registration of the agent
            with the authorization server, for ``auth = "oauth"``.
        scopes: The scopes to ask for.  A server grants what its own
            registration allows; asking for less is never wrong.
        authorization_server: The issuer of the authorization server,
            when the server does not name it itself in its ``401``.
    """

    name: str
    transport: str = "http"
    url: str = ""
    command: str = ""
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    headers: Dict[str, str] = field(default_factory=dict)
    cwd: Optional[str] = None
    timeout: float = 120.0
    description: str = ""
    tool_search: bool = False
    enabled: bool = True
    # The credential.  A server that wants a token says so with auth;
    # everything else about it is read from the file the provider of
    # the server gave the operator.
    auth: str = ""
    oauth_client_info: str = ""
    scopes: List[str] = field(default_factory=list)
    authorization_server: str = ""
    #: The parameters a provider wants on the consent screen.
    #:
    #: Google issues no refresh token without
    #: ``access_type=offline``, and issues one again only with
    #: ``prompt=consent``, so this is not a detail: without it the
    #: operator signs in again every hour.
    auth_params: Dict[str, str] = field(default_factory=dict)

    def build_token_provider(
        self,
        interactive: bool = False,
    ) -> Optional[Callable[[bool], Optional[str]]]:
        """The callable that mints the bearer token, when there is one.

        The sign-in is **not** interactive by default: a browser that
        opens in the middle of a turn surprises the operator, so the
        agent stays quiet and the 401 names the command that signs in.
        The command itself builds the same provider as interactive.

        Args:
            interactive: Whether the provider may start a sign-in by
                itself when the token it holds is not enough.

        Returns:
            The provider, or ``None`` when the server wants no token.
        """
        kind = (self.auth or "").strip().lower()
        if kind not in ("oauth", "bearer"):
            return None

        from .oauth import OAuthTokenProvider

        return OAuthTokenProvider(
            self.name,
            Path(self.oauth_client_info).expanduser() if self.oauth_client_info else None,
            scopes=self.scopes,
            resource_url=self.url,
            authorization_server=self.authorization_server,
            interactive=interactive,
            extra_authorize_params=self.auth_params,
            timeout=self.timeout,
        )

    def build_transport(
        self,
        token_provider: Optional[Callable[[bool], Optional[str]]] = None,
    ) -> Transport:
        """The transport this server is reached over.

        Args:
            token_provider: The callable that mints the bearer token,
                for a server that wants one.  It is handed to the
                transports that carry HTTP headers.

        Returns:
            The transport, ready to carry messages.

        Raises:
            McpTransportError: The transport of the server is not one
                the client speaks, or it is missing what it needs.
        """
        kind = (self.transport or "http").strip().lower()

        if kind == "http":
            if not self.url:
                raise McpTransportError(
                    f"The MCP server {self.name} has no url, and the http "
                    "transport needs one."
                )
            return HttpTransport(
                self.url,
                timeout=self.timeout,
                headers=self.headers,
                token_provider=token_provider,
            )

        if kind == "stdio":
            if not self.command:
                raise McpTransportError(
                    f"The MCP server {self.name} has no command, and the "
                    "stdio transport needs one."
                )
            return StdioTransport(
                self.command,
                args=self.args,
                env=self.env,
                cwd=self.cwd,
                timeout=self.timeout,
            )

        if kind == "sse":
            if not self.url:
                raise McpTransportError(
                    f"The MCP server {self.name} has no url, and the sse "
                    "transport needs one."
                )
            return SseTransport(
                self.url,
                timeout=self.timeout,
                headers=self.headers,
                token_provider=token_provider,
            )

        raise McpTransportError(
            f"The MCP server {self.name} asks for the transport "
            f"{self.transport!r}, and the client speaks http, stdio and sse."
        )


class McpServer:
    """One MCP server, connected.

    Attributes:
        config: How the server is reached.
        session: The session with the server, once it is connected.
    """

    def __init__(self, config: ServerConfig) -> None:
        self.config = config
        self.session: Optional[McpSession] = None

    @property
    def name(self) -> str:
        """The name of the server."""
        return self.config.name

    @property
    def description(self) -> str:
        """The sentence that says what the server is about."""
        return self.config.description

    def connect(self) -> McpSession:
        """Open the session with the server.

        The handshake is done here, so a server that is not there fails
        here and not in the middle of a question.

        Returns:
            The session with the server.
        """
        transport = self.config.build_transport(
            token_provider=self.config.build_token_provider()
        )
        session = McpSession(transport, server_name=self.config.name)
        session.initialize()
        self.session = session
        return session

    def _require_session(self) -> McpSession:
        """The session of the server, connected if it is not.

        Returns:
            The session with the server.
        """
        if self.session is None:
            return self.connect()
        return self.session

    def list_tools(self) -> List[Dict[str, Any]]:
        """Every tool the server offers.

        Returns:
            The tools of the server, in the shape of the protocol.
        """
        return list_tools(self._require_session())

    def call_tool(
        self,
        name: str,
        arguments: Optional[Dict[str, Any]] = None,
        progress_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Call one tool of the server.

        Args:
            name: The name of the tool.
            arguments: The arguments of the tool.
            progress_token: The token the server reports its progress
                under.

        Returns:
            The answer of the server, in the shape of the protocol.
        """
        return call_tool(
            self._require_session(),
            name,
            arguments,
            progress_token,
        )

    def close(self) -> None:
        """Close the session with the server."""
        if self.session is not None:
            self.session.close()
            self.session = None

    def __repr__(self) -> str:  # pragma: no cover - a debugging aid
        return f"<McpServer {self.name!r} transport={self.config.transport!r}>"
