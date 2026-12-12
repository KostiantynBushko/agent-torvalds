"""
The MCP toolkit - the agent adapter.

This is the **only** module of the toolkit that knows about the
framework the agent is built on.  The library half around it - the
transport, the session, the protocol, the server - speaks the Model
Context Protocol and nothing else, so it stays usable - and testable -
as a plain Python library.

The adapter does three things:

* it reads the file of the servers and connects to the ones that are
  enabled;
* it materializes the tools of every server as the tools of the
  agent, with the name prefixed and the hint of the server prepended
  to the description;
* it hands them to the retriever, so the model finds the tools of a
  server when it needs them and not before.

A server that is not running is a **warning**, not a failed boot: the
agent starts, the tools of the other servers are there, and the log
says which server did not answer.

The catalog is read **once** per session.  The tools of a server do
not change while the agent runs, and the handshake is paid once.

Importing this adapter
----------------------
The toolkit lives in a hyphenated directory (``toolkits/mcp-toolkit/``),
which is not a valid Python identifier, so it is reached through the
alias that ``toolkits/__init__.py`` registers::

    from toolkits.mcp_toolkit.agent_mcp_toolkit import get_all_tools

The adapter pulls the core package in with a **relative** import
(``from . import ...``), so the adapter and the library share one set
of module objects - there is never a second copy of ``transport.py`` in
memory.

Category: Infrastructure / MCP
Retriever Keywords: mcp, model context protocol, adapter, tools, servers,
                    retriever, materialize, agent
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Dict, List, Optional, Tuple

from llama_index.core.tools import FunctionTool

# The core package is imported with a *relative* import.  That is the only
# form that resolves both inside this repository (where the directory name
# carries a hyphen) and in a standalone installation of the package.
#
# The names come from the package itself, so the adapter and the library
# always share one set of module objects.
from .config import load_servers
from .errors import McpError, describe, log_failure
from .materialize import TOOL_NAME_PREFIX, materialize_tools
from .server import McpServer

# The operations carry the logger; the adapter re-exports it so that the
# whole toolkit logs through one logger, as it did when the toolkit was a
# single module at the project root.
from .server import logger

__all__ = [
    "logger",
    "get_all_tools",
    "get_always_on_tools",
    "get_servers",
    "is_mcp_tool",
    "reset_catalog",
]

#: The catalog of the session: the servers that answered, and the tools
#: of every one of them.
#:
#: It is read once and kept, because the tools of a server do not change
#: while the agent runs and the handshake is worth paying once.
_CATALOG: Optional[List[Tuple[McpServer, List[Dict[str, Any]]]]] = None

#: The lock that guards the catalog.
_CATALOG_LOCK = threading.Lock()


def reset_catalog() -> None:
    """Forget the catalog of the session.

    The next call reads it again.  The tests use it, and an operator
    who starts a server while the agent runs would use it too.
    """
    global _CATALOG
    with _CATALOG_LOCK:
        if _CATALOG is not None:
            for server, _ in _CATALOG:
                server.close()
        _CATALOG = None


def _read_catalog() -> List[Tuple[McpServer, List[Dict[str, Any]]]]:
    """Connect to every server and read its catalog.

    A server that fails is a warning: the other servers are still
    there, and the log says which one did not answer.

    Returns:
        The servers that answered, with the tools of every one of them.
    """
    catalog: List[Tuple[McpServer, List[Dict[str, Any]]]] = []
    for config in load_servers():
        server = McpServer(config)
        try:
            server.connect()
            tools = server.list_tools()
        except McpError as exc:
            logger.warning(
                "The MCP server %s did not answer: %s", config.name, describe(exc)
            )
            log_failure(exc)
            continue
        except Exception as exc:  # noqa: BLE001 - a server must never break the boot
            logger.warning(
                "The MCP server %s could not be used: %s", config.name, exc
            )
            continue
        catalog.append((server, tools))
    return catalog


def is_mcp_tool(tool: FunctionTool) -> bool:
    """
    Whether the tool belongs to one of the MCP servers.

    The name of every tool of a server carries the prefix of the
    toolkit, so the prefix tells a tool of a server from a tool of the
    agent.  The caller that needs the distinction - the menu of the
    startup tool selection - asks the toolkit itself, so the rule lives
    in one place.

    Args:
        tool: The tool to check.

    Returns:
        True when the tool is a tool of one of the MCP servers.
    """
    return tool.metadata.name.startswith(TOOL_NAME_PREFIX)


def get_servers() -> List[McpServer]:
    """The servers the agent talks to, connected.

    Every server of the file that is enabled is connected and its
    catalog is read.  A server that fails is a warning: the other
    servers are still there, and the log says which one did not
    answer.

    Returns:
        The servers that answered.
    """
    return [server for server, _ in _catalog()]


def _catalog() -> List[Tuple[McpServer, List[Dict[str, Any]]]]:
    """The catalog of the session: the servers and their tools.

    The catalog is read once and kept.  The second call of the session
    costs nothing.

    Returns:
        The servers that answered, with the tools of every one of them.
    """
    global _CATALOG
    with _CATALOG_LOCK:
        if _CATALOG is None:
            _CATALOG = _read_catalog()
        return _CATALOG


def _as_function_tools(
    server: McpServer,
    catalog: List[Dict[str, Any]],
) -> List[FunctionTool]:
    """The tools of a server, as the tools of the agent.

    The library half of the toolkit builds plain data - a name, a
    description, a model and a callable - and the adapter turns it into
    the tools of the framework.  The library half therefore stays free
    of the framework, and the adapter is the only module that knows
    about it.

    Args:
        server: The server the tools belong to.
        catalog: The tools of the server, in the shape of the protocol.

    Returns:
        The tools of the agent.
    """
    return [
        FunctionTool.from_defaults(
            fn=tool.fn,
            name=tool.name,
            description=tool.description,
            fn_schema=tool.model,
        )
        for tool in materialize_tools(server, catalog)
    ]


def get_all_tools() -> List[FunctionTool]:
    """The tools of the servers, as the tools of the agent.

    The tools are handed to the retriever of the agent, so the model
    finds the ones that fit the question and not the whole catalog.
    The cost of the catalog is paid once, at the start of the session,
    and it never enters the conversation.

    The tools of a server in **tool-search mode** are **not** here:
    they are always on, and the agent holds the always-on tools and
    the retrieved ones side by side.  A tool that is in both would be
    in the prompt twice.

    Returns:
        The tools of the servers that are not in tool-search mode.
    """
    tools: List[FunctionTool] = []
    for server, catalog in _catalog():
        if server.config.tool_search:
            continue
        tools.extend(_as_function_tools(server, catalog))
    return tools


def get_always_on_tools() -> List[FunctionTool]:
    """The tools of the servers that hide their catalog behind meta-tools.

    A server in **tool-search mode** answers ``tools/list`` with a few
    meta-tools - the tools that describe and call the real ones - and
    the real catalog is behind them.  The retriever finds the
    meta-tools of such a server by their name and their description,
    but the measurement of the investigation says it finds them only
    two to four times out of eight.

    The meta-tools are therefore **always on**: the model has to be
    able to ask for a tool it cannot see, the way the skill tools are
    always on.  The cost is the four schemas, and it is paid by every
    request.

    A server that is not in tool-search mode contributes nothing here:
    its tools are found by the retriever, seven to eight times out of
    eight, and putting them in the prompt as well would cost the whole
    catalog on every request.

    Returns:
        The always-on tools of the servers in tool-search mode.
    """
    tools: List[FunctionTool] = []
    for server, catalog in _catalog():
        if not server.config.tool_search:
            continue
        tools.extend(_as_function_tools(server, catalog))
    return tools
