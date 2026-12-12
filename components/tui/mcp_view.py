"""
MCP Servers View for the Torvalds console.

``\\mcp`` answers the one question the file of the servers leaves open:
*what does a server actually offer?*  The file names the servers the
agent may talk to - ``~/.config/torvalds/mcp.toml`` - and the boot log
says how many tools each of them gave.  Neither says **which** tools
they are.  The command asks the servers themselves, with one
``tools/list`` request per enabled server, and renders the catalog.

The request is live.  It goes to the servers and not to the catalog of
the session, so a server that died since the boot is reported dead and
a server that was started afterwards is seen.  The cost of that is a
handshake per server at the moment the command runs, and for the
``stdio`` transport a process: that is why the caller runs the work in
a thread.

What the command deliberately does **not** do:

* it does not read the catalog of the agent, so it cannot report a
  stale one;
* it does not touch the tool selection.  It uses ``load_servers()`` of
  the configuration - which returns the enabled servers and contacts
  nothing else - and ``McpServer.list_tools()`` of the protocol.  Both
  are the library half of the toolkit, which imports no framework, so
  the menu, the selection and the tools the agent holds are untouched
  by this command;
* it calls no tool.  ``tools/list`` is read-only: nothing on a server
  changes because the operator asked what it has.

One server that does not answer is a paragraph of text in the pane, not
a failed screen.  The servers are asked one after the other, each in
its own guard, and the ones that answered are shown in full.

Category: Infrastructure / MCP
Retriever Keywords: mcp, servers, tools, catalog, list, mcp.toml, enabled,
                    transport, diagnose, tools/list
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

__all__ = [
    "PROBE_TIMEOUT_CEILING",
    "ServerTools",
    "collect_servers",
    "handle_mcp_command_markdown",
    "probe_server",
    "render_servers_markdown",
]


#: The longest a single server may take to answer the command.
#:
#: The ``timeout`` of the file is written for the work of the agent -
#: a search across a filesystem legitimately takes minutes.  The command
#: is a question about the catalog, and a server that is not there must
#: not keep the pane for two minutes: the ceiling keeps ``\\mcp`` an
#: answer rather than a wait.
PROBE_TIMEOUT_CEILING = 30.0

#: How much of the description of a tool the table carries.
_DESCRIPTION_LIMIT = 140


# ---------------------------------------------------------------------------
# The answer of one server
# ---------------------------------------------------------------------------

@dataclass
class ServerTools:
    """
    What one server said when it was asked for its tools.

    Attributes:
        name: The name of the server, from the file of the servers.
        transport: How it is reached - ``http``, ``stdio`` or ``sse``.
        description: The sentence of the operator about the server.
        tools: The tools of the server, in the shape of the protocol.
        error: Why the server did not answer.  Empty when it did.
    """

    name: str
    transport: str = "http"
    description: str = ""
    tools: List[Dict[str, Any]] = field(default_factory=list)
    error: str = ""

    @property
    def answered(self) -> bool:
        """Whether the server answered the request for its tools."""
        return not self.error

    @property
    def count(self) -> int:
        """How many tools the server offered."""
        return len(self.tools)


# ---------------------------------------------------------------------------
# Asking the servers
# ---------------------------------------------------------------------------

def probe_server(server: Any) -> ServerTools:
    """
    Ask one server for its tools.

    The handshake is done first, so a server that is not there fails
    here and the failure is reported as one line of text.  The session
    is closed on every path, including the one that failed.

    Args:
        server: The configuration of the server, as ``load_servers()``
            returned it.

    Returns:
        What the server said, or why it said nothing.
    """
    from toolkits.mcp_toolkit.server import McpServer

    # A diagnostic command answers quickly or not at all: the timeout of
    # the file belongs to the work of the agent, not to this question.
    config = server
    if getattr(server, "timeout", 0) > PROBE_TIMEOUT_CEILING:
        config = replace(server, timeout=PROBE_TIMEOUT_CEILING)

    client = McpServer(config)
    try:
        tools = client.list_tools()
    except Exception as exc:
        # Every failure is the same failure here: the server was asked
        # and did not answer.  The message of the toolkit is prose
        # already, so it is carried as it is.
        logger.warning("The MCP server %s did not answer: %s", server.name, exc)
        return ServerTools(
            name=server.name,
            transport=server.transport,
            description=server.description,
            error=str(exc) or type(exc).__name__,
        )
    finally:
        try:
            client.close()
        except Exception:  # pragma: no cover - a transport that is gone
            logger.debug("The session with %s did not close cleanly", server.name)

    return ServerTools(
        name=server.name,
        transport=server.transport,
        description=server.description,
        tools=list(tools),
    )


def collect_servers(
    config_path: Optional[Path] = None,
    environ: Optional[Dict[str, str]] = None,
) -> List[ServerTools]:
    """
    Ask every **enabled** server of the file for its tools.

    ``load_servers()`` does the filtering: a server that is switched off
    is not in the list and is therefore not contacted at all.

    Args:
        config_path: The file of the servers.  The default is the file
            next to the configuration of the agent.
        environ: The environment to read.  Defaults to ``os.environ``.

    Returns:
        The answer of each enabled server, in the order of the file.
    """
    from toolkits.mcp_toolkit.config import load_servers

    path = Path(config_path) if config_path is not None else None
    servers = load_servers(path, environ)
    return [probe_server(server) for server in servers]


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _display_path(path: Path) -> str:
    """
    The path as the operator writes it - with ``~`` for the home.

    Args:
        path: The path to shorten.

    Returns:
        The path, with the home directory replaced by ``~``.
    """
    try:
        return str(path).replace(str(Path.home()), "~", 1)
    except Exception:  # pragma: no cover - a home that cannot be read
        return str(path)


def _cell(text: str, limit: int = _DESCRIPTION_LIMIT) -> str:
    """
    One cell of a table: one line, no pipe, and not too long.

    A description that carries a newline ends the row of the table, and
    one that carries a pipe starts a column that is not there.  Both are
    neutralised, because the text comes from a server.

    Args:
        text: The text of the cell.
        limit: The longest the cell may be.

    Returns:
        The text, ready for a table.
    """
    flat = " ".join((text or "").split())
    flat = flat.replace("|", "\\|")
    if len(flat) > limit:
        flat = flat[: limit - 1].rstrip() + "…"
    return flat or "—"


def _render_server(server: ServerTools) -> List[str]:
    """
    The block of one server: its heading, its sentence and its tools.

    Args:
        server: The answer of the server.

    Returns:
        The lines of Markdown.
    """
    mark = "🔌" if server.answered else "❌"
    lines = [f"## {mark} {server.name} · {server.transport}", ""]

    if server.description:
        lines += [f"_{_cell(server.description, 400)}_", ""]

    if not server.answered:
        lines += [
            f"**The server did not answer.** {_cell(server.error, 400)}",
            "",
            "The other servers are unaffected - each one is asked on its own.",
            "",
        ]
        return lines

    if not server.tools:
        lines += [
            "_The server answered, and offers no tools._",
            "",
        ]
        return lines

    lines += [
        f"**{server.count} tool{'' if server.count == 1 else 's'}.**",
        "",
        "| # | Tool | Description |",
        "| ---: | --- | :--- |",
    ]
    for idx, tool in enumerate(server.tools, start=1):
        name = tool.get("name") or "(no name)"
        description = tool.get("description") or ""
        lines.append(f"| {idx} | `{_cell(name, 80)}` | {_cell(description)} |")
    lines.append("")
    return lines


def render_servers_markdown(
    servers: Sequence[ServerTools],
    config_path: Optional[Path] = None,
) -> str:
    """
    Render the answers of the servers as Markdown.

    Args:
        servers: The answer of each enabled server.
        config_path: The file the servers came from, for the empty
            screen.  The default is the file of the agent.

    Returns:
        The Markdown document.
    """
    answered = [server for server in servers if server.answered]
    total = sum(server.count for server in answered)

    lines = ["# 🔌 MCP Servers", ""]

    if not servers:
        # Not a failure: the file of the servers *is* the off state, and
        # an operator who reads "0 tools" would look for a bug.
        lines += [
            "**No MCP server is enabled.**",
            "",
            "The file of the servers is the whole of the configuration, and "
            "a server it does not name, or names with `enabled = false`, "
            "is never contacted.",
            "",
            f"`{_display_path(config_path or _config_path())}`",
            "",
            "A file that is absent, unreadable or not valid TOML is read as "
            "no servers at all; the reason is in the log.",
            "",
        ]
        return "\n".join(lines)

    lines += [
        f"**{len(servers)} server{'' if len(servers) == 1 else 's'} enabled · "
        f"{len(answered)} answered · {total} tool{'' if total == 1 else 's'} "
        "in total.**",
        "",
    ]

    failed = len(servers) - len(answered)
    if failed:
        lines += [
            f"{failed} of them did not answer; they are marked below and the "
            "rest is shown in full.",
            "",
        ]

    for server in servers:
        lines += _render_server(server)

    lines += [
        "---",
        "",
        "_`tools/list` of each server, asked when the command ran.  No tool "
        "was called and nothing was changed._",
        "",
    ]
    return "\n".join(lines)


def _config_path() -> Path:
    """
    The file of the servers, as the toolkit resolves it.

    Returns:
        The path of the file.
    """
    from toolkits.mcp_toolkit.config import default_config_path

    return default_config_path()


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------

def handle_mcp_command_markdown() -> str:
    """
    The answer of ``\\mcp``: every enabled server, and the tools it holds.

    Blocking: it opens a session with each server.  The caller runs it in
    a thread, so the layout of the TUI keeps painting while it waits.

    Returns:
        The Markdown document of the command.
    """
    try:
        servers = collect_servers()
        config_path = _config_path()
    except Exception as exc:
        # The file of the servers, the toolkit itself, or the import of
        # one of them: the command reports it instead of ending the TUI.
        logger.warning("The MCP servers could not be asked: %s", exc)
        return f"# 🔌 MCP Servers\n\n**Error:** {_cell(str(exc), 400)}\n"

    return render_servers_markdown(servers, config_path=config_path)
