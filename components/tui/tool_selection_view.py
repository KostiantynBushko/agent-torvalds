"""
Tool Selection View for Torvalds Multi-Window Console.

Provides a TUI-friendly wrapper around the interactive startup tool selection
implemented in :mod:`agent_tool_selection`.

The classic orchestrator (``agent-torvalds-cli.py``) offers a ``--select`` flag
that groups every tool by category and asks the user which categories to load.
The multi-window agent must offer the same capability, but it cannot use the
plain ``input()`` based flow because the Rich ``Live`` display owns the
terminal while the TUI is running.

This module provides:
  - :func:`render_categories_markdown` — renders the category menu as
    Markdown so it can be displayed inside the document pane.
  - :func:`render_tool_list_markdown` — renders the flat list of every
    available tool, with the tools that are loaded marked.
  - :func:`render_loaded_tools_markdown` — renders the tools the agent can
    call right now.
  - :func:`select_tools_interactive_tui` — runs the selection flow against
    an arbitrary input/output pair, so the TUI can drive it through its own
    command bar.

The screens answer **two** questions at once: what the agent *can* reach, and
what it *holds* right now.  The two are not the same: every tool of every
toolkit is reachable in the mode of the retriever, and only the tools the
retriever pulled in for the question that runs now are held.  The loaded set
is measured by the orchestrator and handed over in the state of the console -
the screens never guess which of the two they are showing.

Category: Infrastructure
"""

import sys
from typing import Callable, Dict, List, Optional, Sequence

from llama_index.core.tools import FunctionTool

from agent_tool_selection import (
    _build_category_description,
    _extract_category,
    _extract_short_description,
    group_tools_by_category,
    parse_tool_selection,
    split_mcp_tools,
)


# ---------------------------------------------------------------------------
# The scope of the tools, in the words of the screen
# ---------------------------------------------------------------------------

#: How the agent got its tools, said the way the operator reads it.  The
#: key is the scope the orchestrator measures - the word the telemetry
#: panel uses - and the value is the sentence the screen of the tools
#: shows.
SCOPE_PHRASES = {
    "selected": (
        "The session was started with `--select`: these are the tools the "
        "agent can call."
    ),
    "loaded": (
        "Every tool was loaded upfront: these are the tools the agent can "
        "call."
    ),
    "indexed": (
        "Every tool is indexed and reached on demand: the agent holds the "
        "ones it pulled in for the question that runs now."
    ),
}

#: What the screen says when the scope is not one of the three the
#: orchestrator measures.
SCOPE_PHRASE_UNKNOWN = "These are the tools the agent can call right now."

#: The mark of a tool the agent holds.
LOADED_MARK = "✓"

#: The mark of a tool the agent does not hold.
NOT_LOADED_MARK = "—"


def scope_phrase(scope: str) -> str:
    """
    Say how the agent got its tools.

    Args:
        scope: The scope the orchestrator measured - "selected",
            "loaded" or "indexed".

    Returns:
        The sentence the screen shows.
    """
    return SCOPE_PHRASES.get(str(scope or ""), SCOPE_PHRASE_UNKNOWN)


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

def discover_all_tools() -> List[FunctionTool]:
    """
    Discover every tool available across all toolkits.

    Delegates to :func:`agent_tool_selection._discover_tools` so both
    orchestrators always present exactly the same tool inventory.

    Returns:
        List[FunctionTool]: All available tools.
    """
    from agent_tool_selection import _discover_tools

    return _discover_tools()


def _categories_by_name(tools: Sequence[FunctionTool]) -> Dict[str, str]:
    """
    The category of every tool, by its name.

    Args:
        tools: The tools of the inventory.

    Returns:
        A mapping of tool name -> category.  A tool that is not in the
        inventory is not in the mapping: the skill tools are not there,
        and a category that was guessed for them would be wrong.
    """
    return {
        tool.metadata.name: _extract_category(tool.metadata.description or "")
        for tool in tools
    }


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------

def render_loaded_tools_markdown(
    loaded: Sequence[str],
    tools: Sequence[FunctionTool],
    scope: str = "",
) -> str:
    """
    Render the tools the agent can call right now.

    The operator picked the tools at startup and the telemetry panel
    names the categories they came from - "Operating System, Project
    Management".  The names of the tools are what the operator asked
    for here: the name of one tool out of the eleven of a category says
    what the agent can do, and the name of the category does not.

    Args:
        loaded: The names of the tools the agent holds.
        tools: The tools of the inventory, for the categories.
        scope: How the agent got them - "selected", "loaded" or
            "indexed".

    Returns:
        str: Markdown document naming the tools that are loaded.
    """
    names = list(loaded or [])
    categories = _categories_by_name(tools)

    lines = [
        f"## Loaded now ({len(names)})",
        "",
        scope_phrase(scope),
        "",
    ]

    if not names:
        lines.append(
            "No tool is loaded right now.  The agent reaches for the tools "
            "it needs when it needs them."
        )
        lines.append("")
        return "\n".join(lines)

    lines.append("| Tool | Category |")
    lines.append("| ---: | :--- |")
    for name in names:
        category = categories.get(name) or NOT_LOADED_MARK
        lines.append(f"| `{name}` | {category} |")

    lines.append("")
    return "\n".join(lines)


def render_categories_markdown(
    groups: dict,
    total_tools: int,
    loaded: Optional[Sequence[str]] = None,
    scope: str = "",
) -> str:
    """
    Render the tool category menu as Markdown for the document pane.

    Args:
        groups: Mapping of category name -> list of tools.
        total_tools: Total number of tools across all categories.
        loaded: The names of the tools the agent holds right now.  The
            menu names how many of the tools of a category are held.
        scope: How the agent got its tools - "selected", "loaded" or
            "indexed".

    Returns:
        str: Markdown document describing the selectable categories.
    """
    loaded_names = set(loaded or [])
    loaded_of = {
        category: sum(
            1
            for tool in tools
            if tool.metadata.name in loaded_names
        )
        for category, tools in groups.items()
    }

    lines = [
        "# 🧰 Startup Tool Selection",
        "",
        "Select the tool categories to load for this session.",
        "",
        f"**Total:** {total_tools} tools across {len(groups)} categories.",
        "",
    ]

    if loaded_names:
        # The count is of the tools of the inventory that are held.  A
        # tool that is held and is not in the inventory - a skill tool -
        # is named in the list of the loaded tools, and it is not
        # counted against the tools of the menu.
        held = sum(
            1
            for tools_of_category in groups.values()
            for tool in tools_of_category
            if tool.metadata.name in loaded_names
        )
        lines.extend([
            f"**Loaded now:** {held} of {total_tools} tools.",
            "",
        ])

    lines.extend([
        "| # | Category | Tools | Loaded | Capabilities |",
        "| :--- | :--- | ---: | ---: | :--- |",
    ])

    for idx, (category, tools) in enumerate(groups.items(), start=1):
        summary = _build_category_description(tools)
        held = loaded_of.get(category, 0)
        mark = f"{held}/{len(tools)}" if loaded_names else NOT_LOADED_MARK
        lines.append(f"| {idx} | {category} | {len(tools)} | {mark} | {summary} |")

    lines.extend([
        "",
        "**How to select:**",
        "- Single category: `1`",
        "- Multiple categories: `1,3,5`",
        "- Range of categories: `1-4`",
        "- Mixed: `1-3,7,10`",
        "",
        "Type your selection in the command bar below and press **Enter**.",
    ])

    return "\n".join(lines)


def render_tool_list_markdown(
    tools: Sequence[FunctionTool],
    loaded: Optional[Sequence[str]] = None,
    scope: str = "",
) -> str:
    """
    Render a flat numbered list of tools as Markdown.

    The list carries the tools that are loaded next to the tools that
    are only available: the operator picked the tools at startup, and
    the screen says which of the ones on it the agent holds.

    Args:
        tools: Tools to list.
        loaded: The names of the tools the agent holds right now.
        scope: How the agent got its tools - "selected", "loaded" or
            "indexed".

    Returns:
        str: Markdown document listing every tool with its short description.
    """
    loaded_names = set(loaded or [])
    loaded_count = sum(
        1 for tool in tools if tool.metadata.name in loaded_names
    )

    lines = [
        "# 🧰 Tools",
        "",
        f"**Loaded now: {loaded_count} of {len(tools)} available.**",
        "",
        scope_phrase(scope),
        "",
        "## All available",
        "",
        "| # | Tool | Description | Loaded |",
        "| ---: | --- | :--- | :---: |",
    ]

    for idx, tool in enumerate(tools, start=1):
        description = tool.metadata.description or ""
        short = _extract_short_description(description)
        mark = (
            LOADED_MARK
            if tool.metadata.name in loaded_names
            else NOT_LOADED_MARK
        )
        lines.append(f"| {idx} | `{tool.metadata.name}` | {short} | {mark} |")

    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Interactive selection
# ---------------------------------------------------------------------------

def select_tools_interactive_tui(
    all_tools: Optional[List[FunctionTool]] = None,
    input_func: Optional[Callable[[str], str]] = None,
    output_func: Optional[Callable[[str], None]] = None,
) -> List[FunctionTool]:
    """
    Run the interactive category selection flow using injectable I/O.

    This mirrors :func:`agent_tool_selection.select_tools_interactively` but
    accepts pluggable ``input_func``/``output_func`` callables so the
    multi-window TUI can drive the flow through its own command bar instead
    of blocking on the terminal.

    Args:
        all_tools: Optional pre-discovered tool list.
        input_func: Callable that receives a prompt and returns a string.
        output_func: Callable that writes a message.

    Returns:
        List[FunctionTool]: Tools belonging to the selected categories.
    """
    if all_tools is None:
        all_tools = discover_all_tools()

    if input_func is None:
        input_func = input
    if output_func is None:
        output_func = print

    # The MCP servers are not a category of the menu: the operator has
    # already chosen them by writing the file of the servers.  They are
    # taken out of the menu and put back into the selection whatever
    # the operator picks.
    mcp_tools, selectable_tools = split_mcp_tools(all_tools)

    groups = group_tools_by_category(selectable_tools)
    category_list = list(groups.keys())
    total_categories = len(category_list)

    if not category_list:
        output_func("No tools available for selection.")
        return []

    output_func(render_categories_markdown(groups, len(selectable_tools)))

    while True:
        try:
            raw = input_func(
                f"Select categories [example: 1,2,5 or 1-3] (1-{total_categories}): "
            )
        except EOFError:
            output_func("Input stream ended. Aborting selection.")
            return []
        except KeyboardInterrupt:
            output_func("Selection interrupted. Aborting.")
            return []

        raw = (raw or "").strip()

        if not raw:
            output_func("No selection made. Please enter at least one category index.")
            continue

        try:
            selected_indexes = parse_tool_selection(raw, maximum=total_categories)
        except ValueError as exc:
            output_func(f"  ✗ {exc}")
            continue

        if not selected_indexes:
            output_func("No categories selected. Please try again.")
            continue

        break

    selected_categories = {category_list[i - 1] for i in selected_indexes}
    selected_tools = [
        t for t in selectable_tools
        if _extract_category(t.metadata.description) in selected_categories
    ]

    # The tools of the MCP servers are always with the agent.
    selected_tools = selected_tools + mcp_tools

    summary_lines = [
        f"Selected {len(selected_categories)} categories "
        f"({len(selected_tools)} of {len(all_tools)} tools):"
    ]
    for cat in selected_categories:
        summary_lines.append(f"  ✓ {cat} ({len(groups[cat])} tools)")
    if mcp_tools:
        summary_lines.append(
            f"  ✓ MCP servers ({len(mcp_tools)} tools) — always included"
        )

    output_func("\n".join(summary_lines))

    return selected_tools


def is_tool_selection_command(cmd: str) -> bool:
    """
    Check whether a command string targets the tool selection flow.

    Recognised commands:
    - ``\\tools`` — open the category selection menu
    - ``\\tool-list`` — show the flat list of every available tool
    - ``\\tool-select <spec>`` — select categories non-interactively
      (e.g. ``\\tool-select 1-3,7``)

    Args:
        cmd: The command string to check.

    Returns:
        True if the command is a tool selection command.
    """
    cmd_lower = (cmd or "").strip().lower()
    if not cmd_lower:
        return False
    return (
        cmd_lower in ("\\tools", "\\tool-list", "\\tool-select")
        or cmd_lower.startswith("\\tool-select ")
    )


__all__ = [
    "discover_all_tools",
    "render_categories_markdown",
    "render_loaded_tools_markdown",
    "render_tool_list_markdown",
    "scope_phrase",
    "select_tools_interactive_tui",
    "is_tool_selection_command",
]
