"""
The transcript view of the shell (#177).

The view takes the place of the *Markdown Document Viewer* while the shell
is on the screen: the pane is the shell's, and the answer of the agent is
not in it (R2).  The document of the console is not edited to make room
for it -- the pane simply shows another view, and the console's document
is the same one when the operator comes back (R4, R5).

The transcript is a **log that grows downwards**, the way the document
pane is: the line of a command, the output of the command under it, and
the note of the shell -- the exit code of a command that did not end
well, the directory the command moved the shell to, the interrupt the
operator gave.  The window follows the end of the log while the operator
has not walked away from it, and `PgUp` / `PgDn` walk it.

**The window is this view's, and not the shell's.**  `core.shell` carries
the lines of the transcript and asks for the end to be followed when the
operator enters the shell or gives a command; the offset of the window,
the number of lines it shows and the page the keys move by are the terms
of a pane of the console, and they are kept here.  That is also why the
lines are wrapped to the width of the pane **before** the window is taken:
the scroll counts the lines the operator sees, and a line the pane wraps
by itself would be a line the scroll does not know about -- the window
would stop short of the end of the output, or walk past it.

Category: TUI / Shell mode
Retriever Keywords: shell, transcript, pane, panel, scroll, wrap, tui
"""

from __future__ import annotations

import textwrap
from typing import List

from rich.panel import Panel
from rich.text import Text

from components.tui.hotkeys import FOCUS_GAP, FOCUS_MARKER
from components.tui.pane_scroll import PaneScroll
from core.shell import LINE_ANSWER, LINE_COMMAND, LINE_OUTPUT, ShellState

#: The cells the panel of the pane spends on its border and on its
#: padding: two for the border, two for the padding.  What is left is
#: the width of the content.
PANEL_OVERHEAD = 4

#: The number of lines a page of the transcript is scrolled by.
SCROLL_PAGE = 6

#: The mark in front of the line of a command, and in front of a note of
#: the shell.  The two are not the same mark: a note is the shell
#: speaking, and a command is the operator.
COMMAND_PREFIX = "❯ "
NOTE_PREFIX = "· "

#: The mark in front of the answer the operator gave to a command that was
#: waiting for one.  It is neither a command of the shell nor the output of
#: one: the tool wrote the question, the operator wrote the answer, and the
#: pipe that carried it echoed nothing.
ANSWER_PREFIX = "› "

#: The title of the pane.
TITLE = "🐚 shell"

#: What the pane says before the first line of the shell was given.
WELCOME = """\
The shell mode.  Every line typed here runs in the shell - no request to
the model, no tool call, no tokens.

\\exit + Enter gives the console back; a line that merely carries the
word (echo '\\exit') is a line the shell runs.

The output arrives while the command runs, and the working directory is
kept.  Ctrl+C stops the command that runs.  A command that asks a question -
apt asking \"Do you want to continue? [Y/n]\" - is answered by typing the
answer while it waits: the question stays on the screen, and the line goes
to the command and not to the shell.

A program that wants the terminal itself - an editor, a password, a
full-screen viewer - is not supported here: the terminal belongs to the
console.

The shell's own exit ends the line and not the mode: the way out is the
word above."""

#: The colours of the lines, in the ANSI form the pane draws.
COMMAND_STYLE = "1;32"
ANSWER_STYLE = "1;36"
NOTE_STYLE = "2;33"
WELCOME_STYLE = "2"


def _styled(text: str, style: str) -> str:
    """A line of the transcript, in the style of its kind.

    Args:
        text: The text of the line.
        style: The ANSI style of the line.

    Returns:
        The line, ready to be drawn by ``Text.from_ansi``.
    """
    return f"\x1b[{style}m{text}\x1b[0m"


class ShellTranscriptView:
    """Draws the transcript of the shell in the place of the document.

    The scroll of the pane is the view's own: the shell asks for the end
    of the transcript to be followed, and this view is what keeps the
    window, the page the keys move by and the place the operator walked
    to.
    """

    def __init__(self) -> None:
        #: The window over the transcript: the offset, the height, and
        #: whether it follows the end of the log.
        self.scroll = PaneScroll()
        self.scroll.follow_the_end()

    # ------------------------------------------------------------------
    # The window
    # ------------------------------------------------------------------

    def scroll_up(self) -> None:
        """``PgUp``: walk the transcript back by a page."""
        self.scroll.scroll_up(SCROLL_PAGE)

    def scroll_down(self) -> None:
        """``PgDn``: walk the transcript forward by a page."""
        self.scroll.scroll_down(SCROLL_PAGE)

    # ------------------------------------------------------------------
    # The pane
    # ------------------------------------------------------------------

    def render(
        self,
        shell: ShellState,
        width: int,
        max_height: int = 10,
        focused: bool = False,
    ) -> Panel:
        """Render the pane of the shell.

        Args:
            shell: The state of the shell.
            width: The number of cells the pane has on the screen.
            max_height: The number of lines the pane shows.  The number
                is the one the layout really uses.
            focused: Whether the pane carries the focus of the console.
                The pane that has it carries the brighter border and the
                marker in its title, the way every pane of the console
                does.

        Returns:
            The panel to put in the place of the document pane.
        """
        content_width = max(8, int(width) - PANEL_OVERHEAD)
        lines = self._the_lines_of(shell, content_width)

        height_limit = max(1, int(max_height))
        scroll = self.scroll
        # The shell asked for the end -- it was entered, or a command was
        # given -- and the request is taken once: a pane that followed the
        # end on every frame would undo the PgUp the operator gave.
        if shell.take_follow_request():
            scroll.follow_the_end()
        scroll.set_frame(lines, height=height_limit, follow_end=True)
        window = scroll.window()

        marker = f"{FOCUS_MARKER}{FOCUS_GAP}" if focused else ""
        border_style = "bright_magenta" if focused else "magenta"
        title = f"[bold magenta]{marker}{TITLE}[/bold magenta]"

        return Panel(
            Text.from_ansi("\n".join(window)),
            title=title,
            subtitle=f"[dim]{self._subtitle(shell, scroll)}[/dim]",
            border_style=border_style,
            padding=(0, 1),
        )

    # ------------------------------------------------------------------
    # The lines
    # ------------------------------------------------------------------

    def _the_lines_of(self, shell: ShellState, content_width: int) -> List[str]:
        """The whole transcript, wrapped to the width of the pane.

        Args:
            shell: The state of the shell.
            content_width: The width of the content of the pane.

        Returns:
            The lines of the transcript, every one of them no wider than
            the pane.
        """
        lines: List[str] = []

        if not shell.lines:
            return self._wrapped(WELCOME.splitlines(), content_width, WELCOME_STYLE)

        for line in shell.lines:
            if line.kind == LINE_COMMAND:
                lines.extend(self._wrapped_one(COMMAND_PREFIX + line.text,
                                              content_width,
                                              COMMAND_STYLE,
                                              hanging=len(COMMAND_PREFIX)))
            elif line.kind == LINE_OUTPUT:
                # The output is drawn as it came: a command that drew a
                # table is a command whose table the operator reads.
                lines.extend(self._wrapped_one(line.text, content_width, ""))
            elif line.kind == LINE_ANSWER:
                # The answer is the operator's, and the tool echoed nothing:
                # the pane is the only place it is seen.
                lines.extend(self._wrapped_one(ANSWER_PREFIX + line.text,
                                               content_width,
                                               ANSWER_STYLE,
                                               hanging=len(ANSWER_PREFIX)))
            else:
                lines.extend(self._wrapped_one(NOTE_PREFIX + line.text,
                                              content_width,
                                              NOTE_STYLE,
                                              hanging=len(NOTE_PREFIX)))

        # The line the command is writing and has not ended.  A tool that
        # asks a question stops **on** it, and a pane that drew only the
        # lines that are ended would say nothing at the moment the command
        # stopped to ask something.
        if shell.pending:
            lines.extend(self._wrapped_one(shell.pending, content_width, ""))
        return lines

    def _wrapped_one(
        self,
        text: str,
        content_width: int,
        style: str,
        hanging: int = 0,
    ) -> List[str]:
        """One line of the transcript, wrapped to the pane.

        The wrapped pieces stand under the text they belong to, and not
        under its mark: a line that continues the command is read as the
        command, and not as a command of its own.

        Args:
            text: The text of the line.
            content_width: The width of the content of the pane.
            style: The ANSI style of the line, and an empty string for
                the plain one.
            hanging: The cells the mark in front of the line takes.

        Returns:
            The lines, ready to be drawn.
        """
        pieces = self._wrap(text, content_width, hanging)
        return [piece if not style else _styled(piece, style) for piece in pieces]

    def _wrapped(
        self,
        texts: List[str],
        content_width: int,
        style: str = "",
    ) -> List[str]:
        """Several lines of one kind, wrapped to the pane."""
        lines: List[str] = []
        for text in texts:
            lines.extend(self._wrapped_one(text, content_width, style))
        return lines

    def _wrap(self, text: str, content_width: int, hanging: int = 0) -> List[str]:
        """The physical lines of one line of the transcript.

        Args:
            text: The text of the line.
            content_width: The width of the content of the pane.
            hanging: The cells the mark takes on the first line.

        Returns:
            The physical lines, at least one of them.
        """
        if not text:
            # An empty line of the output is a line: the space between
            # two paragraphs of a command is what makes them readable.
            return [""]

        pieces = textwrap.wrap(
            text,
            width=max(8, content_width),
            subsequent_indent=" " * hanging,
            replace_whitespace=False,
            drop_whitespace=False,
        )
        return pieces or [""]

    # ------------------------------------------------------------------
    # The subtitle
    # ------------------------------------------------------------------

    def _subtitle(self, shell: ShellState, scroll: PaneScroll) -> str:
        """What the pane says under it: where the shell stands, and how far.

        Args:
            shell: The state of the shell.
            scroll: The scroll of the pane.

        Returns:
            The subtitle of the panel.
        """
        parts: List[str] = []
        if shell.cwd:
            parts.append(shell.cwd)
        if shell.awaiting_answer:
            parts.append("waiting for an answer — the line is handed to the command")
        elif shell.running:
            parts.append("running — Ctrl+C stops the command")
        where = scroll.subtitle()
        if where:
            parts.append(where)
        if not parts:
            parts.append("PgUp/PgDn to scroll")
        return " │ ".join(parts)


__all__ = [
    "ANSWER_PREFIX",
    "ANSWER_STYLE",
    "COMMAND_PREFIX",
    "NOTE_PREFIX",
    "PANEL_OVERHEAD",
    "SCROLL_PAGE",
    "ShellTranscriptView",
    "TITLE",
    "WELCOME",
]
