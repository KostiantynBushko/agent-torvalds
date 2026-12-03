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

from typing import Mapping, Optional

from components.state import Source, State

__all__ = [
    "handle_state_markdown",
    "parse_state_command",
    "render_effective_markdown",
    "render_forget_hint_markdown",
    "render_forgotten_markdown",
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
        "**`\\\\state forget <key>`** — the agent forgets the key: it is "
        "removed from every file that carries it, and the panes go back "
        "to where the project shipped them.\n\n"
        "**`\\\\state forget all`** — every key is forgotten.\n\n"
        "The panes are changed with their keys — `Ctrl+R` and `Ctrl+T` "
        "— and the change is on the screen at once.  The command does "
        "not change a pane: it forgets that one was ever chosen."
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
    lines = ["## The state of the agent", ""]
    lines.extend(_the_table(state))
    lines.append("")
    lines.extend(_the_files(state))
    lines.extend(_the_problems(state))

    return "\n".join(lines)


def parse_state_command(argument: str) -> tuple[str, str]:
    """The verb of the ``\\state`` family, and its argument.

    Args:
        argument: What came after the command.

    Returns:
        The verb — ``"show"`` or ``"forget"`` — and the argument of the
        verb.  A ``forget`` with an empty argument asks what to
        forget.
    """
    head, _, rest = argument.strip().partition(" ")

    if head.lower() == "forget":
        return "forget", rest.strip()

    return "show", argument.strip()


def render_forget_hint_markdown() -> str:
    """The answer to a ``\\state forget`` that does not say what.

    Returns:
        The markdown of the answer.
    """
    return (
        "## The state of the agent\n\n"
        "**What should the agent forget?**\n\n"
        "- `\\state forget <key>` — one key, for example "
        "`\\state forget ui.sidebar_view`\n"
        "- `\\state forget all` — every key\n\n"
        "A forgotten key is removed from every file that carries it, and "
        "the panes go back to where the project shipped them."
    )


def render_forgotten_markdown(
    state: State,
    forgotten: list[str],
    sources: Mapping[str, str],
    problem: Optional[str] = None,
    everything: bool = False,
) -> str:
    """The answer of a forget, as markdown.

    Args:
        state: The state of the running agent, after the forget.
        forgotten: The keys that were forgotten.
        sources: The file every forgotten key came from.
        problem: The problem of the write, when there was one.
        everything: Whether every key was forgotten, and not one key.

    Returns:
        The markdown of the answer.
    """
    lines = ["## The state of the agent", ""]

    if forgotten:
        if everything:
            lines.append(
                "Every key is forgotten.  The agent remembers nothing, "
                "and the panes are the ones the project shipped."
            )
            lines.append("")
            for key in forgotten:
                where = sources.get(key)
                if where:
                    lines.append(f"- `{key}` — forgotten from {where}")
        else:
            key = forgotten[0]
            where = sources.get(key, "the file that carried it")
            lines.append(
                f"`{key}` is forgotten.  It was in {where}, and it is "
                f"not remembered any more."
            )
    else:
        lines.append(
            "**Nothing was forgotten.**  The key is not remembered, and "
            "there is nothing to forget."
        )

    if problem:
        lines.append("")
        lines.append(f"**The state was not written.** {problem}")

    lines.append("")
    lines.extend(_the_table(state))
    lines.append("")
    lines.extend(_the_files(state))
    lines.extend(_the_problems(state))

    return "\n".join(lines)


def _the_table(state: State) -> list[str]:
    """The table of the effective state."""
    rows = state.effective()

    if not rows:
        return ["_The agent has nothing to remember yet._"]

    lines = ["| key | value | it came from |", "|---|---|---|"]
    for row in rows:
        lines.append(
            f"| `{row.key}` | {_render_value(row.value)} "
            f"| {Source.short(row.source)} |"
        )
    return lines


def _the_files(state: State) -> list[str]:
    """The files of the state, and the one that is written."""
    lines = ["### The files", ""]
    lines.append(f"- the global file: `{state.path}` — {_is_there(state.present)}")
    if state.project_path is not None:
        lines.append(
            f"- the file of the project: `{state.project_path}` — "
            f"{_is_there(state.project_present)}"
        )
    lines.append(f"- the file that is written: `{state.target}`")
    return lines


def _the_problems(state: State) -> list[str]:
    """The problems of the state, when there are any."""
    if not state.problems:
        return []

    lines = ["", "### The state has problems", ""]
    for problem in state.problems:
        lines.append(f"- {problem}")
    return lines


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
