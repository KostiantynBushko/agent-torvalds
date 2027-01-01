"""
The state of the shell mode of the Torvalds console (#177).

The mode the operator enters with ``\\$`` and leaves with ``\\exit`` carries
a state of its **own**: the lines of its transcript, the line being
typed, the history of that line, the working directory the commands run
in, and the scroll of its pane.

It is **not** the state of the console.  The document pane keeps the
answer of the agent, and the command bar keeps the request the operator
was writing: the two are not on the screen while the shell is, and they
are the same two when he comes back.  A mode that borrowed the buffers
of the console would give the operator his document back with a command
of the shell written into it.

Every method takes the lock of the state: the output of a command
arrives on the thread that reads the process, and the pane is painted
from the loop that draws the frame.

Category: TUI / Shell mode
Retriever Keywords: shell, mode, transcript, state, input, scroll, tui
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import List

from components.tui.pane_scroll import PaneScroll

#: The word that gives the console back.  It is caught in the mode,
#: before the runner is called, and it is matched as the **whole line**
#: once trimmed -- so ``echo '\exit'`` still runs (R6).
EXIT_WORD = "\\exit"

#: The word that enters the mode, given on the command bar of the
#: console: the line is the word, and nothing else on it (R1).
#:
#: The word is a word of the console, and the words of the console carry
#: the backslash -- ``\exit``, ``\clear``, ``\keys``.  It is
#: not a bare ``$``: a dollar sign is what a request to the model often
#: begins with, and the key to a shell is not a character to be typed by
#: accident.
ENTER_WORD = "\\$"

#: The lines the transcript keeps of one command.  A command that prints
#: more than this is a command whose output nobody reads on a screen, and
#: the transcript says how many lines were left out instead of keeping a
#: document that would make the pane unscrollable.
MAX_OUTPUT_LINES = 4000

#: The kinds of the lines of the transcript.
LINE_COMMAND = "command"
LINE_OUTPUT = "output"
LINE_NOTE = "note"


@dataclass
class ShellLine:
    """One line of the transcript of the mode.

    Attributes:
        kind: What the line is — a command the operator gave, the output
            of a command, or a note of the mode itself.
        text: The text of the line.
    """

    kind: str
    text: str = ""


class ShellState:
    """The state of the shell mode — the transcript and the line being typed.

    The state outlives one visit to the mode: the operator leaves the
    shell for the console and comes back to it, and the commands he ran
    are still there, in the order they ran.  The working directory of the
    last command is kept with them.

    Args:
        cwd: The directory the first command runs in.
    """

    def __init__(self, cwd: str = "") -> None:
        self._lock = threading.RLock()

        #: The directory the next command runs in.  It is read from the
        #: shell after every command: a ``cd`` typed on one line is
        #: still in force on the next one.
        self.cwd: str = cwd

        #: The lines of the transcript, in the order they happened.
        self.lines: List[ShellLine] = []

        #: The line the operator is typing, and where the cursor is in it.
        self.input_buffer: str = ""
        self.cursor_pos: int = 0

        #: The lines the operator gave, the way the console keeps its own
        #: history: ``Up`` walks back into them.
        self.history: List[str] = []
        self.history_index: int = -1
        self._saved_input: str = ""

        #: Whether a command runs right now.  A command that runs holds
        #: the mode: a second line given while it runs is refused, and the
        #: pane says why.
        self.running: bool = False

        #: What went wrong with the command that could not be started --
        #: a shell that is not on the machine, a directory that is gone.
        self.problem: str = ""

        #: The number of lines that were left out of the transcript, for
        #: the command they were left out of.
        self.lines_left_out: int = 0

        #: The scroll of the pane of the mode.  The transcript is a log
        #: that grows downwards, and the window follows its end while the
        #: operator has not walked away from it.
        self.scroll: PaneScroll = PaneScroll()
        self.scroll.follow_the_end()

    # ------------------------------------------------------------------
    # The transcript
    # ------------------------------------------------------------------

    def note(self, text: str) -> None:
        """Write a line of the mode itself.

        The line says what the mode is doing, or what it could not do:
        the shell is ready, the command was interrupted, the output was
        cut.  It is never the output of a command.

        Args:
            text: The line.
        """
        with self._lock:
            self.lines.append(ShellLine(LINE_NOTE, text))

    def begin(self, command: str, cwd: str = "") -> None:
        """A command starts: its line goes into the transcript.

        The line of the command is written **before** the command runs,
        and the output follows it: the operator sees the command and its
        output in the order they happened, and a command that prints
        nothing is still in the transcript.

        Args:
            command: The line the operator gave.
            cwd: The directory the command runs in, when it is not the
                one of the state.
        """
        with self._lock:
            if cwd:
                self.cwd = cwd
            if self.lines:
                self.lines.append(ShellLine(LINE_OUTPUT, ""))
            self.lines.append(ShellLine(LINE_COMMAND, command))
            self.running = True
            self.problem = ""
            self.lines_left_out = 0
            # The window follows the output of the command that was just
            # given: the operator asked for it, and the answer is at the
            # end of the transcript.
            self.scroll.follow_the_end()

    def output(self, text: str) -> None:
        """A line of the output of the running command.

        Args:
            text: The line, without its line break.  An empty line is a
                line: a command that separates its paragraphs is a
                command whose output is read.
        """
        with self._lock:
            if self.lines_left_out:
                return
            if len(self.lines) >= MAX_OUTPUT_LINES:
                self.lines_left_out = 1
                self.lines.append(
                    ShellLine(LINE_NOTE, "the rest of the output was left out")
                )
                return
            self.lines.append(ShellLine(LINE_OUTPUT, text))

    def end(
        self,
        exit_code: int,
        duration_ms: float = 0.0,
        cwd: str = "",
        interrupted: bool = False,
    ) -> None:
        """A command is over.

        The exit code is written into the transcript **when it is not
        zero**: a command that ended well ended well, and a line under
        every one of them is a line nobody reads.  The directory is
        written when the command moved it, because the next command runs
        in the new one and the operator has to see the move.

        Args:
            exit_code: What the command returned.
            duration_ms: What it took, in milliseconds.
            cwd: The directory the shell stands in after the command.
            interrupted: Whether the operator stopped it with ``Ctrl+C``.
        """
        with self._lock:
            self.running = False
            moved = bool(cwd) and cwd != self.cwd
            if cwd:
                self.cwd = cwd

            if interrupted:
                self.lines.append(ShellLine(LINE_NOTE, "the command was stopped"))
            elif exit_code != 0:
                self.lines.append(
                    ShellLine(LINE_NOTE, f"exit {exit_code} · {_duration(duration_ms)}")
                )
            if moved:
                self.lines.append(ShellLine(LINE_NOTE, f"now in {self.cwd}"))

    def failed(self, message: str) -> None:
        """The command could not be started at all.

        Args:
            message: What went wrong.
        """
        with self._lock:
            self.running = False
            self.problem = message
            self.lines.append(ShellLine(LINE_NOTE, message))

    def clear(self) -> None:
        """Empty the transcript, and keep the directory it ran in."""
        with self._lock:
            self.lines.clear()
            self.lines_left_out = 0
            self.problem = ""
            self.scroll.offset = 0
            self.scroll.follow_the_end()

    # ------------------------------------------------------------------
    # The line being typed
    # ------------------------------------------------------------------

    def insert(self, text: str) -> None:
        """Put text into the line, at the cursor.

        Args:
            text: The text to insert.
        """
        with self._lock:
            position = self.cursor_pos
            self.input_buffer = (
                self.input_buffer[:position] + text + self.input_buffer[position:]
            )
            self.cursor_pos = position + len(text)

    def backspace(self) -> None:
        """Delete the character before the cursor."""
        with self._lock:
            position = self.cursor_pos
            if position > 0:
                self.input_buffer = (
                    self.input_buffer[: position - 1] + self.input_buffer[position:]
                )
                self.cursor_pos = position - 1

    def delete(self) -> None:
        """Delete the character under the cursor."""
        with self._lock:
            position = self.cursor_pos
            self.input_buffer = (
                self.input_buffer[:position] + self.input_buffer[position + 1:]
            )

    def move(self, key: str) -> None:
        """Move the cursor, or take it to either end of the line.

        Args:
            key: ``LEFT``, ``RIGHT``, ``HOME`` or ``END``.
        """
        with self._lock:
            position = self.cursor_pos
            length = len(self.input_buffer)
            if key == "LEFT":
                self.cursor_pos = max(0, position - 1)
            elif key == "RIGHT":
                self.cursor_pos = min(length, position + 1)
            elif key == "HOME":
                self.cursor_pos = 0
            elif key == "END":
                self.cursor_pos = length

    def history_up(self) -> None:
        """Walk back into the commands of this mode."""
        with self._lock:
            if not self.history:
                return
            if self.history_index == -1:
                self._saved_input = self.input_buffer
                self.history_index = len(self.history) - 1
            elif self.history_index > 0:
                self.history_index -= 1
            self.input_buffer = self.history[self.history_index]
            self.cursor_pos = len(self.input_buffer)

    def history_down(self) -> None:
        """Walk forward, and back to the line that was being typed."""
        with self._lock:
            if self.history_index == -1:
                return
            if self.history_index < len(self.history) - 1:
                self.history_index += 1
                self.input_buffer = self.history[self.history_index]
            else:
                self.history_index = -1
                self.input_buffer = self._saved_input
            self.cursor_pos = len(self.input_buffer)

    def take_the_line(self) -> str:
        """Take the line the operator gave, and empty the bar.

        The line break at the end of the text is the end of the line,
        and not a part of it.

        Returns:
            The line, as the operator wrote it.
        """
        with self._lock:
            text = self.input_buffer.rstrip("\n")
            self.input_buffer = ""
            self.cursor_pos = 0
            return text

    def remember(self, line: str) -> None:
        """Put a line into the history of the mode.

        The history is the mode's own, the way the history of the
        console is the console's: ``Up`` in the shell walks the commands
        of the shell, and ``Up`` at the console walks the requests.

        Args:
            line: The line the operator gave.
        """
        with self._lock:
            if line.strip():
                self.history.append(line)
            self.history_index = -1
            self._saved_input = ""

    # ------------------------------------------------------------------
    # The reading
    # ------------------------------------------------------------------

    def is_reserved(self, text: str) -> bool:
        """Whether the line is the word that gives the console back.

        The word is matched as the **whole line**, once trimmed, and
        without regard to the case of its letters -- the way the console
        matches its own ``\\exit``.  A line that merely carries the word
        (``echo '\\exit'``) is a line the shell runs (R6).

        Args:
            text: The line the operator gave.

        Returns:
            True when the line is the way out.
        """
        return text.strip().lower() == EXIT_WORD


def _duration(milliseconds: float) -> str:
    """The time a command took, the way the transcript says it.

    Args:
        milliseconds: The time, in milliseconds.

    Returns:
        The time, in seconds under a minute and in minutes above it.
    """
    if milliseconds < 1000:
        return f"{int(milliseconds)} ms"
    seconds = milliseconds / 1000.0
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes} m {seconds} s"


__all__ = [
    "ENTER_WORD",
    "EXIT_WORD",
    "LINE_COMMAND",
    "LINE_NOTE",
    "LINE_OUTPUT",
    "MAX_OUTPUT_LINES",
    "ShellLine",
    "ShellState",
]
