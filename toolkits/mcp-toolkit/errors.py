"""
What to say when an MCP server fails.

The agent talks to an MCP server over HTTP, over a pipe or over a
stream, and the failure arrives in the shape the transport gave it: a
status code, a broken pipe, a JSON-RPC error object.  None of those
says what to do.

This module says what actually went wrong, in the words of the person
who has to fix it, and keeps the traceback for the log - under the
DEBUG level, where the frames of the agent belong.

The wording is the wording of :mod:`components.llm_errors`: the message
names what failed and what to do about it, and it never carries a
traceback.

Category: Infrastructure / MCP
Retriever Keywords: mcp, error, failure, transport, timeout, protocol,
                    json-rpc, describe, session
"""

from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)

__all__ = [
    "McpAuthError",
    "McpError",
    "McpProtocolError",
    "McpRpcError",
    "McpSessionExpired",
    "McpTimeoutError",
    "McpToolError",
    "McpTransportError",
    "describe",
    "log_failure",
]


class McpError(Exception):
    """The base of every failure of the MCP client.

    Attributes:
        server: The name of the server that failed, when the failure
            knows it.  The message names the server, so the operator
            knows which one of them to look at.
    """

    def __init__(self, message: str, server: Optional[str] = None) -> None:
        super().__init__(message)
        self.server = server


class McpTransportError(McpError):
    """The server could not be reached, or the connection broke."""


class McpTimeoutError(McpTransportError):
    """The server did not answer in time."""


class McpAuthError(McpError):
    """The server wanted a credential, and it did not get a good one.

    A ``401`` is not a broken connection and it is not a violation of
    the protocol: the server is answering correctly.  What is wrong is
    the credential - it is missing, it has expired, or it was granted
    for a different scope - and the operator is the one who can fix
    that, so the message says so.

    Attributes:
        resource_metadata: The address of the OAuth metadata the
            server pointed at with ``WWW-Authenticate``, when it
            pointed at one.
    """

    def __init__(
        self,
        message: str,
        server: Optional[str] = None,
        resource_metadata: Optional[str] = None,
    ) -> None:
        super().__init__(message, server)
        self.resource_metadata = resource_metadata


class McpProtocolError(McpError):
    """The server answered something the protocol does not allow."""


class McpSessionExpired(McpProtocolError):
    """The session of the server is gone - the server restarted.

    The specification says a server that no longer knows the session
    answers ``404``.  The client re-initializes and tries again, so
    this is a signal and not a dead end.
    """


class McpRpcError(McpProtocolError):
    """The server answered with a JSON-RPC error.

    Attributes:
        code: The JSON-RPC error code.
    """

    def __init__(
        self,
        message: str,
        server: Optional[str] = None,
        code: Optional[int] = None,
    ) -> None:
        super().__init__(message, server)
        self.code = code


class McpToolError(McpError):
    """The tool itself failed.

    Attributes:
        tool: The name of the tool that failed.
    """

    def __init__(
        self,
        message: str,
        server: Optional[str] = None,
        tool: Optional[str] = None,
    ) -> None:
        super().__init__(message, server)
        self.tool = tool


def _the_server(server: Optional[str]) -> str:
    """How the server is called in a sentence."""
    if not server:
        return "The MCP server"
    return f"The MCP server {server}"


def describe(exc: BaseException) -> str:
    """The message to show the operator when a call to a server fails.

    The message names what failed and what to do about it.  It never
    carries a traceback: the traceback belongs in the log, and the
    operator is not the one who has to read the frames.

    Args:
        exc: The exception that ended the call.

    Returns:
        The message to show.
    """
    server = getattr(exc, "server", None)

    if isinstance(exc, McpAuthError):
        return (
            f"{_the_server(server)} refused the credentials. They are "
            "missing, expired, or granted for something else - sign in "
            f"again, and check that the scopes cover this call. It said: {exc}"
        )

    if isinstance(exc, McpSessionExpired):
        return (
            f"{_the_server(server)} restarted and lost the session. The "
            "client re-initialized and tried again."
        )

    if isinstance(exc, McpTimeoutError):
        return (
            f"{_the_server(server)} did not answer in time. The call may "
            "be too long, or the server may be busy with another one."
        )

    if isinstance(exc, McpTransportError):
        return (
            f"{_the_server(server)} could not be reached. Is it running, and "
            "is the address in the configuration file right?"
        )

    if isinstance(exc, McpToolError):
        tool = getattr(exc, "tool", None)
        subject = f"The tool {tool}" if tool else "The tool"
        return f"{subject} of {_the_server(server).lower()} failed. It said: {exc}"

    if isinstance(exc, McpRpcError):
        return f"{_the_server(server)} refused the call. It said: {exc}"

    if isinstance(exc, McpProtocolError):
        return (
            f"{_the_server(server)} answered with something the protocol "
            f"does not allow. It said: {exc}"
        )

    return f"Error: {exc}"


def log_failure(exc: BaseException) -> None:
    """Write a failure to the log.

    Two records are written, and they answer two different questions.
    The **ERROR** record says *what* failed, in the words of
    :func:`describe`.  The **DEBUG** record carries the frames of the
    agent - they say where the failure happened *inside* the agent, and
    they are of no use to anybody who did not write the agent - so they
    are written under the DEBUG level, where they are found when they
    are looked for and stay out of the way when they are not.
    """
    logger.error("The MCP call failed: %s", describe(exc))
    logger.debug("The MCP failure in detail:", exc_info=exc)
