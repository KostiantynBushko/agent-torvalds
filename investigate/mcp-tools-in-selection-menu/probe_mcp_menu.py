"""
The probe of the MCP servers in the startup tool selection menu.

The probe is **read-only**: it reads the file of the servers, asks the
toolkit what the tools of the servers are, and prints what the menu of
the startup tool selection would show.  It writes no file, changes no
configuration, and talks to no server that is not there for the
purpose.

The question the probe answers is the one the operator asked:

> why does "[12] MCP (gmail) (30 tools)" appear in the tool selection
> menu on agent start-up, and why does the agent have to select it?

Run it from the root of the repository:

    python investigate/mcp-tools-in-selection-menu/probe_mcp_menu.py

The file of the servers is read from ``~/.config/torvalds/mcp.toml``,
or from the file that ``TORVALDS_MCP_CONFIG`` names.  The probe never
writes to it.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))


def _rule(title: str) -> None:
    """Print a heading that separates the sections of the output."""
    print()
    print("=" * 78)
    print(title)
    print("=" * 78)


def _the_file_of_the_servers() -> str:
    """The path of the file of the servers, as the toolkit resolves it."""
    from toolkits.mcp_toolkit.config import default_config_path

    return str(default_config_path())


def _the_servers() -> list:
    """The servers of the file, as the toolkit reads them."""
    from toolkits.mcp_toolkit.config import load_servers

    return load_servers()


def _category_of(tool) -> str:
    """The category a tool carries."""
    from agent_tool_selection import _extract_category

    return _extract_category(tool.metadata.description)


def main() -> int:
    """Print the evidence of the question."""
    print("the probe of the MCP servers in the startup tool selection menu")
    print(f"python {sys.version.split()[0]} on {sys.platform}")
    print(f"the file of the servers: {_the_file_of_the_servers()}")

    _rule("1. THE SERVERS OF THE OPERATOR")

    servers = _the_servers()
    if not servers:
        print("no server is configured - the probe has nothing to show.")
        print("the file of the servers is the 'off' state, and it is not a failure.")
        return 0

    for server in servers:
        print(
            f"  {server.name:<12} transport={server.transport:<6} "
            f"enabled={server.enabled}"
        )

    _rule("2. THE TOOLS OF THE SERVERS")

    from toolkits.mcp_toolkit.agent_mcp_toolkit import get_all_tools, is_mcp_tool

    tools = get_all_tools()
    print(f"the servers offer {len(tools)} tools in total")
    if tools:
        print(f"  the first one: {tools[0].metadata.name}")
        print(f"  its category  : {_category_of(tools[0])}")
    print(
        "  every one of them is a tool of a server: "
        f"{all(is_mcp_tool(t) for t in tools)}"
    )

    _rule("3. WHAT THE MENU SHOWS")

    from agent_tool_selection import (
        _discover_tools,
        group_tools_by_category,
        split_mcp_tools,
    )

    inventory = _discover_tools()
    mcp_tools, other_tools = split_mcp_tools(inventory)

    print(f"the inventory of the agent holds {len(inventory)} tools")
    print(f"  the tools of the MCP servers  : {len(mcp_tools)}")
    print(f"  the tools of the other toolkits: {len(other_tools)}")

    groups = group_tools_by_category(other_tools)
    print()
    print("the categories of the menu, as the operator sees them:")
    for index, (category, category_tools) in enumerate(groups.items(), start=1):
        print(f"  [{index}] {category} ({len(category_tools)} tools)")

    mcp_categories = [c for c in groups if c.startswith("MCP (")]
    print()
    print(f"the menu carries a category of the MCP servers: {bool(mcp_categories)}")
    if mcp_categories:
        print(f"  {mcp_categories}")

    _rule("4. WHAT THE SELECTION CARRIES")

    print("the operator picks one category, and the selection is:")
    print("  the tools of that category")
    print("  + the tools of the MCP servers - always, whatever is picked")
    print()
    print("the servers are not a choice the menu offers: the file of the")
    print("servers is the choice, and the menu asks a different question.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
