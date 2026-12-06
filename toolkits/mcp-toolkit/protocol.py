"""
The methods of the Model Context Protocol.

The protocol is a small set of JSON-RPC methods.  This module is the
vocabulary of those methods: the names, the parameters, and the shape
of the answers.

Two of them carry a rule that is easy to miss:

* **``tools/list`` paginates.**  A server that has many tools answers
  with a page and a cursor, and the client that reads only the first
  page sees a part of the catalog.  :func:`list_tools` follows the
  cursor until the server stops giving one.
* **``tools/call`` answers with content, not with a string.**  The
  answer is a list of blocks - text, an image, a resource - and the
  client has to flatten it into something the model can read.

The resources and the prompts are here as well.  The first version of
the client does not turn them into tools, but a server that offers
them is a server the operator expects to be reachable.

Category: Infrastructure / MCP
Retriever Keywords: mcp, protocol, tools, list, call, resources,
                    prompts, pagination, cursor
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from .errors import McpProtocolError, McpRpcError
from .session import McpSession

logger = logging.getLogger(__name__)

__all__ = [
    "call_tool",
    "list_prompts",
    "list_resources",
    "list_tools",
    "read_resource",
]

#: The page size asked of a server that paginates.
DEFAULT_PAGE_SIZE = 100

#: The guard against a server that never stops giving a cursor.
MAX_PAGES = 1000

#: The JSON-RPC code of a method the server does not know.
#:
#: A server that does not offer resources or prompts answers the
#: request for them with this code, and that is not a failure - the
#: server simply has none.
METHOD_NOT_FOUND = -32601


def list_tools(
    session: McpSession,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> List[Dict[str, Any]]:
    """Every tool of the server.

    The cursor of the specification is followed until the server stops
    giving one, so the whole catalog is returned and not the first
    page of it.

    Args:
        session: The session of the server.
        page_size: The page size asked of the server.

    Returns:
        The tools of the server, in the order the server gave them.
    """
    tools: List[Dict[str, Any]] = []
    cursor: Optional[str] = None
    pages = 0

    while True:
        params: Dict[str, Any] = {}
        if page_size:
            params["pageSize"] = page_size
        if cursor:
            params["cursor"] = cursor

        result = session.call_with_retry("tools/list", params)
        page = result.get("tools")
        if page is None:
            raise McpProtocolError(
                "The server answered the request for its tools with "
                "something that carries no tools.",
                session.server_name,
            )
        if not isinstance(page, list):
            raise McpProtocolError(
                "The server answered the request for its tools with a "
                "list that is not a list.",
                session.server_name,
            )

        tools.extend(tool for tool in page if isinstance(tool, dict))

        cursor = result.get("nextCursor")
        if not cursor:
            break

        pages += 1
        if pages >= MAX_PAGES:
            # A server that never stops giving a cursor would hang the
            # agent; the catalog so far is better than no agent.
            logger.warning(
                "The MCP server %s gave more than %d pages of tools; the "
                "rest of the catalog was left out.",
                session.server_name or "(unnamed)",
                MAX_PAGES,
            )
            break

    return tools


def call_tool(
    session: McpSession,
    name: str,
    arguments: Optional[Dict[str, Any]] = None,
    progress_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Call one tool of the server.

    Args:
        session: The session of the server.
        name: The name of the tool.
        arguments: The arguments of the tool.
        progress_token: The token the server reports its progress
            under.  A long call - the Unreal Engine Editor compiles a
            blueprint for minutes - is better with one.

    Returns:
        The answer of the server, in the shape of the protocol.
    """
    params: Dict[str, Any] = {"name": name, "arguments": arguments or {}}
    if progress_token:
        params["_meta"] = {"progressToken": progress_token}
    return session.call_with_retry("tools/call", params)


def list_resources(session: McpSession) -> List[Dict[str, Any]]:
    """Every resource the server offers.

    A server that does not offer resources answers the request with an
    error - the method is not one it knows - and that is not a failure:
    the server simply has no resources.

    Args:
        session: The session of the server.

    Returns:
        The resources of the server.
    """
    try:
        result = session.call_with_retry("resources/list", {})
    except McpRpcError as exc:
        if exc.code == METHOD_NOT_FOUND:
            return []
        raise
    resources = result.get("resources")
    if resources is None:
        return []
    if not isinstance(resources, list):
        raise McpProtocolError(
            "The server answered the request for its resources with "
            "something that is not a list.",
            session.server_name,
        )
    return [item for item in resources if isinstance(item, dict)]


def read_resource(
    session: McpSession,
    uri: str,
) -> List[Dict[str, Any]]:
    """Read one resource of the server.

    Args:
        session: The session of the server.
        uri: The URI of the resource.

    Returns:
        The contents of the resource.
    """
    result = session.call_with_retry("resources/read", {"uri": uri})
    contents = result.get("contents")
    if contents is None:
        return []
    if not isinstance(contents, list):
        raise McpProtocolError(
            "The server answered the request for a resource with "
            "something that is not a list.",
            session.server_name,
        )
    return [item for item in contents if isinstance(item, dict)]


def list_prompts(session: McpSession) -> List[Dict[str, Any]]:
    """Every prompt the server offers.

    Args:
        session: The session of the server.

    Returns:
        The prompts of the server.
    """
    try:
        result = session.call_with_retry("prompts/list", {})
    except McpRpcError as exc:
        if exc.code == METHOD_NOT_FOUND:
            return []
        raise
    prompts = result.get("prompts")
    if prompts is None:
        return []
    if not isinstance(prompts, list):
        raise McpProtocolError(
            "The server answered the request for its prompts with "
            "something that is not a list.",
            session.server_name,
        )
    return [item for item in prompts if isinstance(item, dict)]
