"""
The file of the MCP servers.

The agent has one configuration file, and it holds one value per
setting.  A list of servers is not one value, so the servers live in
a file of their own, next to the configuration of the agent:

    ~/.config/torvalds/mcp.toml

The file is **optional**.  Without it the agent has no MCP tools and
runs as it does today - the absence of the file *is* the "off" state,
and nothing has to be switched off.

The file is TOML, because ``tomllib`` is in the standard library since
Python 3.11, so it costs no dependency, and a syntax error is a hard
error with a line number.

::

    [[servers]]
    name = "example"
    transport = "http"
    url = "http://127.0.0.1:8000/mcp"
    timeout = 120
    enabled = true
    description = "An example server: the tasks it keeps, the projects they belong to."

    [[servers]]
    name = "files"
    transport = "stdio"
    command = "npx"
    args = ["-y", "@modelcontextprotocol/server-filesystem", "/srv/projects"]
    env = { LOG_LEVEL = "error" }
    timeout = 30
    enabled = true
    description = "The filesystem of the machine: read, write and search files."

A server that wants a bearer token says so, and names the file the
provider of the server gave the operator:

::

    [[servers]]
    name = "gmail"
    transport = "http"
    url = "https://gmailmcp.googleapis.com/mcp/v1"
    auth = "oauth"
    oauth_client_info = "~/.config/torvalds/oauth_client_info.json"
    scopes = ["https://www.googleapis.com/auth/gmail.readonly"]

The ``tool_search`` field says that the server hides its catalog
behind meta-tools - the tools that describe and call the real ones.
The meta-tools of such a server are kept always on, because the
retriever finds them only two to four times out of eight.

The ``description`` is the one field that is not a field of the
protocol, and it is the one that decides whether the tools of the
server are found: the server describes its tools in the language of
the protocol, and the model asks in the language of the task.  The
sentence bridges the two.

Category: Infrastructure / MCP
Retriever Keywords: mcp, configuration, servers, toml, file, description,
                    hint, enabled, transport
"""

from __future__ import annotations

import logging
import os
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional

from .server import ServerConfig

logger = logging.getLogger(__name__)

__all__ = [
    "CONFIG_ENV_VAR",
    "CONFIG_FILENAME",
    "default_config_path",
    "load_servers",
    "read_servers",
]

#: The name of the file of the servers.
CONFIG_FILENAME = "mcp.toml"

#: The environment variable that points at another file of the servers.
#:
#: It exists for the tests, for a second installation, and for the
#: operator who keeps the configuration of several machines in one
#: place.
CONFIG_ENV_VAR = "TORVALDS_MCP_CONFIG"


def default_config_path(environ: Optional[Dict[str, str]] = None) -> Path:
    """The path of the file of the servers.

    The file sits next to the configuration of the agent, so it follows
    the convention of the platform the agent runs on.

    Args:
        environ: The environment to read.  Defaults to ``os.environ``.

    Returns:
        The path of the file of the servers.
    """
    env = os.environ if environ is None else environ

    override = (env.get(CONFIG_ENV_VAR) or "").strip()
    if override:
        return Path(override).expanduser()

    # The directory of the configuration of the agent, computed the same
    # way it is computed there - the XDG convention, the macOS one and
    # the Windows one.
    from components.config import default_config_dir

    return default_config_dir(env) / CONFIG_FILENAME


def _server_from_table(table: Dict[str, Any]) -> Optional[ServerConfig]:
    """One server out of one table of the file.

    A table that does not carry a name is not a server; it is a
    mistake in the file, and it is reported and left out.

    Args:
        table: The table of the file.

    Returns:
        The server, or ``None`` when the table does not describe one.
    """
    name = str(table.get("name") or "").strip()
    if not name:
        logger.warning(
            "A server of the file of the MCP servers has no name and was "
            "left out."
        )
        return None

    args = table.get("args") or []
    if not isinstance(args, list):
        logger.warning(
            "The MCP server %s has args that are not a list; they were "
            "left out.",
            name,
        )
        args = []

    env = table.get("env") or {}
    if not isinstance(env, dict):
        logger.warning(
            "The MCP server %s has env that is not a table; it was left out.",
            name,
        )
        env = {}

    headers = table.get("headers") or {}
    if not isinstance(headers, dict):
        logger.warning(
            "The MCP server %s has headers that are not a table; they were "
            "left out.",
            name,
        )
        headers = {}

    try:
        timeout = float(table.get("timeout", 120.0))
    except (TypeError, ValueError):
        logger.warning(
            "The MCP server %s has a timeout that is not a number; the "
            "default of 120 seconds was used.",
            name,
        )
        timeout = 120.0

    scopes = table.get("scopes") or []
    if not isinstance(scopes, list):
        logger.warning(
            "The MCP server %s has scopes that are not a list; they were "
            "left out.",
            name,
        )
        scopes = []

    auth_params = table.get("auth_params") or {}
    if not isinstance(auth_params, dict):
        logger.warning(
            "The MCP server %s has auth_params that are not a table; they "
            "were left out.",
            name,
        )
        auth_params = {}

    return ServerConfig(
        name=name,
        transport=str(table.get("transport") or "http").strip().lower(),
        url=str(table.get("url") or "").strip(),
        command=str(table.get("command") or "").strip(),
        args=[str(arg) for arg in args],
        env={str(key): str(value) for key, value in env.items()},
        # A header is where a key lives, so its value may name an
        # environment variable: the key itself then stays out of the
        # file, where the next reader of the file would find it.
        headers={
            str(key): os.path.expandvars(str(value))
            for key, value in headers.items()
        },
        cwd=str(table["cwd"]).strip() if table.get("cwd") else None,
        timeout=timeout,
        description=str(table.get("description") or "").strip(),
        tool_search=bool(table.get("tool_search", False)),
        enabled=bool(table.get("enabled", True)),
        # The credential.  The path of the client file goes through the
        # same expansion as a header, so the operator may point at it
        # with an environment variable and keep the path out of the file.
        auth=str(table.get("auth") or "").strip().lower(),
        oauth_client_info=os.path.expandvars(
            str(table.get("oauth_client_info") or "").strip()
        ),
        scopes=[str(scope) for scope in scopes],
        authorization_server=str(table.get("authorization_server") or "").strip(),
        auth_params={str(key): str(value) for key, value in auth_params.items()},
    )


def read_servers(path: Path) -> List[ServerConfig]:
    """The servers of the file.

    A file that cannot be read is a **warning**, not a failed boot: the
    agent runs as it does today, and the operator is told what was
    wrong with the file.

    Args:
        path: The path of the file.

    Returns:
        The servers of the file.
    """
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        # The absence of the file is the "off" state, not a problem.
        return []
    except OSError as exc:
        logger.warning(
            "The file of the MCP servers could not be read (%s); the agent "
            "runs without MCP tools.",
            exc,
        )
        return []

    try:
        document = tomllib.loads(raw.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        logger.warning(
            "The file of the MCP servers could not be parsed (%s); the "
            "agent runs without MCP tools.",
            exc,
        )
        return []

    tables = document.get("servers")
    if tables is None:
        return []
    if not isinstance(tables, list):
        logger.warning(
            "The file of the MCP servers has a 'servers' that is not a "
            "list; the agent runs without MCP tools."
        )
        return []

    servers: List[ServerConfig] = []
    for table in tables:
        if not isinstance(table, dict):
            logger.warning(
                "A server of the file of the MCP servers is not a table and "
                "was left out."
            )
            continue
        server = _server_from_table(table)
        if server is not None:
            servers.append(server)
    return servers


def load_servers(
    path: Optional[Path] = None,
    environ: Optional[Dict[str, str]] = None,
) -> List[ServerConfig]:
    """The servers the agent talks to.

    Only the servers that are enabled are returned: a server that is
    switched off is not contacted at all.

    Args:
        path: The path of the file.  The default is the file next to
            the configuration of the agent.
        environ: The environment to read.  Defaults to ``os.environ``.

    Returns:
        The servers that are enabled.
    """
    resolved = path if path is not None else default_config_path(environ)
    servers = read_servers(resolved)
    return [server for server in servers if server.enabled]
