"""
The ``\\state`` command — the effective state of the agent, and where it came from.

The configuration of the agent has four layers, and the state of the
agent has three: the file of the project, the global file and the
built-in default.  When a pane is not the way the operator expected,
the only useful question is **"which file won?"** — and that question
has to have an answer, or the state file is a mystery box.

This module renders that answer: every key the agent resolved, the
value that won, and the file it came from.

    \\state
    \\state ui.sidebar_view

Category: Infrastructure / Configuration
Retriever Keywords: state, panes, sidebar, effective, source, provenance,
                    where did this value come from
"""

from __future__ import annotations

from typing import Optional

from components.state import Source, State

__all__ = [
    "handle_state_markdown",
    "render_effective_markdown",
    "render_help",
    "render_key_markdown",
]


#: The name of the command.
COMMAND_NAME = "\\state"

#: The one-line description the command registry shows.
DESCRIPTION = "Show the effective state of the agent and where every value came from"


def render_help() -> str:
    """The help text of the command."""
    return (
        "**\\\\state** — show the effective state of the agent, and where "
        "every value came from.\n\n"
        "The state of the agent is what it remembers between the runs: "
        "the panes of the TUI, and everything else the agent keeps.  "
        "It lives in `~/.local/state/torvalds/state.json`, and a "
        "project may have a file of its own in `.torvalds/state.json` "
        "— the file of the project wins over the global one.\n\n"
        "**`\\\\state <key>`** — one key in detail: its value and the "
        "file it came from.\n\n"
        "The command reads.  The panes are changed with their keys — "
        "`Ctrl+R` and `Ctrl+T` — and the change is on the screen at "
        "once."
    )


def render_key_markdown(state: State, key: str) -> str:
    """One key of the state, as markdown.

    Args:
        state: The state of the running agent.
        key: The dotted name of the key -- ``ui.sidebar_view``.

    Returns:
        The markdown of the key.
    """
    rows = {row.key: row for row in state.effective()}

    if key not in rows:
        keys = sorted(rows)
        listed = ", ".join(f"`{name}`" for name in keys) if keys else "none"
        return (
            f"**The state does not carry `{key}`.**\n\n"
            f"The keys it carries are: {listed}"
        )

    row = rows[key]
    lines = [
        f"## `{key}`",
        "",
        f"**{_render_value(row.value)}**",
        "",
        f"- it came from: {Source.short(row.source)}",
        f"- the file: {_the_file_of(row.source, state)}",
    ]
    return "\n".join(lines)


def render_effective_markdown(state: State) -> str:
    """The effective state of the agent, as markdown.

    The multi-window agent renders its commands into the document pane,
    and the table of the state belongs there like every other command.

    Args:
        state: The state of the running agent.

    Returns:
        The markdown of the table, of the files and of the problems.
    """
    rows = state.effective()

    lines = ["## The state of the agent", ""]

    if rows:
        lines.append("| key | value | it came from |")
        lines.append("|---|---|---|")
        for row in rows:
            lines.append(
                f"| `{row.key}` | {_render_value(row.value)} "
                f"| {Source.short(row.source)} |"
            )
    else:
        lines.append("_The agent has nothing to remember yet._")

    lines.append("")
    lines.append("### The files")
    lines.append("")
    lines.append(f"- the global file: `{state.path}` — {_is_there(state.present)}")
    if state.project_path is not None:
        lines.append(
            f"- the file of the project: `{state.project_path}` — "
            f"{_is_there(state.project_present)}"
        )
    lines.append(f"- the file that is written: `{state.target}`")

    if state.problems:
        lines.append("")
        lines.append("### The state has problems")
        lines.append("")
        for problem in state.problems:
            lines.append(f"- {problem}")

    return "\n".join(lines)


def handle_state_markdown(state: State, argument: str = "") -> str:
    """The ``\\state`` command, as markdown.

    The multi-window agent renders its commands into the document pane,
    so the command returns the markdown instead of printing it.

    Args:
        state: The state of the running agent.
        argument: What came after the command.

    Returns:
        The markdown of the command.
    """
    argument = (argument or "").strip()

    if not argument:
        return render_effective_markdown(state)

    return render_key_markdown(state, argument)


def _render_value(value: object) -> str:
    """Render one value for the table."""
    if value is None:
        return "_not set_"
    if isinstance(value, bool):
        return "`true`" if value else "`false`"
    return f"`{value}`"


def _is_there(present: bool) -> str:
    """Say whether a file is there."""
    return "it is there" if present else "it is not there"


def _the_file_of(source: str, state: State) -> str:
    """The path of the file a value came from."""
    if source.startswith(Source.PROJECT_STATE_FILE):
        return str(state.project_path)
    if source.startswith(Source.STATE_FILE):
        return str(state.path)
    return "the agent"
