"""
The input view of the shell mode (#177).

The view takes the place of the command bar while the mode is on the
screen.  It is the line the operator types a command on, and it is a
view of its own: the command bar of the console is not edited to carry a
mode, and the line the operator was writing there waits for him
underneath (R4, R5).

**The view says which of the two purposes of the word is in front of the
operator.**  ``\\exit`` is the word the console takes as *end the run*,
and it is the word this mode takes as *give the console back*.  The
operator accepted the two purposes on one word; the least the view owes
him is the sign, so that the shortcut is a shortcut and not a trap
(R5).  The sign stands in the subtitle of the panel, where a command
bar that is being typed in cannot take it away.

The shell the view draws is :mod:`core.shell` -- the transcript, the line,
the history and the runner are a library of their own, and nothing of them
knows this pane.  The view is the line as the operator sees it.

Category: TUI / Shell mode
Retriever Keywords: shell, input, command bar, prompt, cursor, view, tui
"""

from __future__ import annotations

from typing import Optional

from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from components.tui.input_text import (
    DEFAULT_WIDTH,
    MAX_INPUT_LINES,
    visible_window,
)
from components.tui.shell_transcript import PANEL_OVERHEAD
from core.shell import ShellState

#: The prompt of the line of the shell.
SHELL_PROMPT = "$ "

#: The invitation of the line, and the invitation while a command runs.
RUN_INVITATION = "[Enter to run]"
STOP_INVITATION = "[Ctrl+C to stop]"

#: The invitation while the command that runs waits for an answer.  The line
#: is the answer: the tool asked, and Enter hands the line to it.
ANSWER_INVITATION = "[Enter answers the command]"

#: The share of the width of the panel that the line takes.  The rest of
#: it belongs to the invitation, the way the command bar of the console
#: divides itself.
TEXT_COLUMN_RATIO = 75

#: The sign of the second purpose of the word -- the one the console
#: gives it.  It is the subtitle of the panel, and it is always there.
EXIT_SIGN = "\\exit + Enter gives the console back"


def shell_input_width(console_width: int) -> int:
    """The number of cells the panel gives the line being typed.

    Args:
        console_width: The width of the terminal.

    Returns:
        The number of cells of the line on one line of the panel.
    """
    content = max(1, int(console_width) - PANEL_OVERHEAD)
    column = content * TEXT_COLUMN_RATIO // 100
    return max(1, column - len(SHELL_PROMPT))


def _the_line(
    buffer: str,
    cursor_pos: int,
    width: int = DEFAULT_WIDTH,
    max_lines: int = MAX_INPUT_LINES,
) -> str:
    """The line being typed, with the cursor in its place.

    The line is drawn with its cursor, the way the command bar draws it:
    the cursor is a cell of its own, and the character under it is
    painted over.  A line that is longer than the panel is seen through a
    window that follows the cursor.

    Args:
        buffer: The text of the line.
        cursor_pos: Where the cursor is in it.
        width: The number of cells the line has on one line.
        max_lines: The number of lines the panel shows.

    Returns:
        The markup of the lines of the line.
    """
    lines, row, column = visible_window(buffer, cursor_pos, width, max_lines)

    markup = []
    for index, line in enumerate(lines):
        prefix = "" if index == 0 else " " * len(SHELL_PROMPT)
        if index == row:
            before = escape(line[:column])
            cursor_char = escape(line[column]) if column < len(line) else " "
            after = escape(line[column + 1:])
            markup.append(
                f"{prefix}[bold white]{before}"
                f"[black on bright_magenta]{cursor_char}[/black on bright_magenta]"
                f"{after}[/bold white]"
            )
        else:
            markup.append(f"{prefix}[bold white]{escape(line)}[/bold white]")

    return "\n".join(markup)


class ShellInputView:
    """Draws the line of the shell mode in the place of the command bar."""

    def render(
        self,
        shell: ShellState,
        width: Optional[int] = None,
        running: bool = False,
        awaiting: bool = False,
    ) -> Panel:
        """Render the panel of the line.

        Args:
            shell: The state of the shell mode.
            width: The number of cells the line has on one line of the
                panel.  None means a width no line reaches, and nothing
                is wrapped.
            running: Whether a command runs right now.  The invitation of
                the panel says what the next key does.
            awaiting: Whether the command that runs waits for an answer.
                The line is the answer then, and the invitation says so --
                the operator must not find out by the line disappearing
                into a tool he did not see ask.

        Returns:
            The panel to put in the place of the command bar.
        """
        if width is None:
            width = DEFAULT_WIDTH

        table = Table.grid(expand=True)
        table.add_column(justify="left", ratio=TEXT_COLUMN_RATIO)
        table.add_column(justify="right", ratio=100 - TEXT_COLUMN_RATIO)

        line = _the_line(shell.input_buffer, shell.cursor_pos, width)
        text = Text.from_markup(
            f"[bold magenta]{SHELL_PROMPT}[/bold magenta]{line}"
        )

        # The invitation stands on the last line of the panel, in the
        # lower right corner, where the command bar of the console has
        # its own: the operator finds the two in the same place.
        lines, _, _ = visible_window(
            shell.input_buffer, shell.cursor_pos, width, MAX_INPUT_LINES
        )
        last_row = max(0, len(lines) - 1)
        if awaiting:
            sign = ANSWER_INVITATION
        elif running:
            sign = STOP_INVITATION
        else:
            sign = RUN_INVITATION
        invitation = Text.from_markup("\n" * last_row + f"[dim]{sign}[/dim]")
        table.add_row(text, invitation)

        return Panel(
            table,
            title="[bold magenta]🐚 shell[/bold magenta]",
            subtitle=f"[dim]{escape(EXIT_SIGN)}[/dim]",
            border_style="bright_magenta",
            padding=(0, 1),
        )


__all__ = [
    "ANSWER_INVITATION",
    "EXIT_SIGN",
    "RUN_INVITATION",
    "SHELL_PROMPT",
    "STOP_INVITATION",
    "ShellInputView",
    "shell_input_width",
]
