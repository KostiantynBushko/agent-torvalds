"""
The state of the shell (#177).

The shell the operator types into carries a state of its **own**: the lines
of its transcript, the line being typed, the history of that line, and the
working directory the commands run in.

It is **not** the state of the console.  The document pane of the TUI keeps
the answer of the agent, and the command bar keeps the request the operator
was writing: the two are not on the screen while the shell is, and they are
the same two when he comes back.  A mode that borrowed the buffers of the
console would give the operator his document back with a command of the
shell written into it.

**Nothing here is drawn, and nothing here knows a terminal.**  The module is
a plain Python library: it carries the transcript and the line as data, and
it asks the thing that draws them -- a pane of the TUI, a loop of the classic
CLI -- to follow the end of the transcript when the operator gave a command.
The **window** of the transcript is the drawing side's: the lines are wrapped
to a width that only the drawing side knows, and a scroll that counts lines
nobody wrapped would count lines nobody sees.

**A command that asks a question is answered.**  The command reads a pipe
(:mod:`core.shell.runner`), and the line the operator gives while the command
waits is written into it -- so the state carries the **question that waits**,
which is the line the tool wrote and did not end, and the answer the operator
gave, which goes into the transcript where he gave it.  A question is
recognized by :mod:`core.shell.question`, and the reading is deliberately
narrow: a false one would take a line the operator meant as a command for an
answer to a tool that never asked.

The state also keeps the **last lines** of the command that runs, for the one
case the pipe does not cover: a command that closes its own input, or stops
on a question the reader did not know.  The transcript then says that the
question went unanswered, instead of leaving a prompt and an ``Abort.`` that
read like the judgement of the tool on the operator's line.

Every method takes the lock of the state: the output of a command arrives on
the thread that reads the process, and the transcript is read from the loop
that draws the frame.

Category: Core / Shell
Retriever Keywords: shell, mode, transcript, state, input, history, library
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import List

from .question import LINES_READ_BACK, asked_in, is_question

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

#: The line the transcript writes under a command that ended on a question
#: nobody answered.  A prompt with the ``Abort.`` of the tool under it reads
#: like the judgement of the tool on the operator's own line, and the answer
#: the tool wanted was never written into it.
UNANSWERED_QUESTION = (
    "the question had no answer - the command stopped on it; a line typed "
    "while a command waits is handed to it (for apt, -y still works)"
)

#: The kinds of the lines of the transcript.
LINE_COMMAND = "command"
LINE_OUTPUT = "output"

#: The line the operator gave to a command that was waiting for an answer.
#: It is neither a command of the shell nor the output of one: nothing of the
#: tool echoes it -- the input of a command is a pipe, and a pipe does not
#: echo -- so the transcript is the only place the answer is seen.
LINE_ANSWER = "answer"

LINE_NOTE = "note"


@dataclass
class ShellLine:
    """One line of the transcript of the shell.

    Attributes:
        kind: What the line is — a command the operator gave, the output
            of a command, or a note of the shell itself.
        text: The text of the line.
    """

    kind: str
    text: str = ""


class ShellState:
    """The state of the shell — the transcript and the line being typed.

    The state outlives one visit to the shell: the operator leaves it for
    the console and comes back to it, and the commands he ran are still
    there, in the order they ran.  The working directory of the last
    command is kept with them.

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
        #: the shell: a second line given while it runs is refused, and
        #: the pane says why.
        self.running: bool = False

        #: What went wrong with the command that could not be started --
        #: a shell that is not on the machine, a directory that is gone.
        self.problem: str = ""

        #: The number of lines that were left out of the transcript, for
        #: the command they were left out of.
        self.lines_left_out: int = 0

        #: The last lines the command that runs has written, and no more
        #: than :data:`core.shell.question.LINES_READ_BACK` of them.  A
        #: command that asks a question asks it at its end -- and the
        #: question is what the transcript explains when the command stops
        #: on a question the pipe never answered.
        self._tail: List[str] = []

        #: The line the command is writing and has not ended yet.  A tool
        #: that waits for an answer writes its question and stops on it,
        #: without a line break: the question that waits is **this** line,
        #: and never one of the lines behind it, which are what the tool
        #: wrote after the answer it did not get.
        self._open_line: str = ""

        #: The start of the row of the command that is **already in the
        #: transcript** -- the question the operator answered: it is written
        #: where it was asked, and the answer under it.  The row is not over
        #: when the answer is given: the tool carries on writing on the same
        #: row, and the reader reports it from its first byte again, because
        #: a pipe does not echo and the tool never wrote it twice.  What the
        #: reader reports is therefore cut by this much, and only what the
        #: tool wrote after the answer is left.
        self._written_row: str = ""

        #: Whether the operator answered since the command last said
        #: anything.  The question stays on the screen until the tool writes
        #: past it, and the next line must not be read as an answer to it
        #: twice.
        self._answered: bool = False

        #: Whether anything at all was answered for the command that runs.
        #: A command that was answered did not stop on a question nobody
        #: answered, whatever it wrote after the answer.
        self._answered_any: bool = False

        #: Whether the thing that draws the transcript should go to its
        #: end.  The shell asks for it when the operator enters the mode
        #: and when he gives a command -- the answer is at the end of the
        #: transcript, and he asked for it -- and the drawing side takes
        #: the request away with :meth:`take_follow_request`.  The window
        #: itself, its offset and its height, is the drawing side's.
        self._follow_end: bool = True

    # ------------------------------------------------------------------
    # The transcript
    # ------------------------------------------------------------------

    def note(self, text: str) -> None:
        """Write a line of the shell itself.

        The line says what the shell is doing, or what it could not do:
        the command was interrupted, the output was cut.  It is never the
        output of a command.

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
            self._tail = []
            self._open_line = ""
            self._written_row = ""
            self._answered = False
            self._answered_any = False
            # The window follows the output of the command that was just
            # given: the operator asked for it, and the answer is at the
            # end of the transcript.
            self._follow_end = True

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
            if self._written_row:
                # The row that was answered is finished.  Its start is in
                # the transcript already -- above the answer -- so what is
                # written now is the rest of it, and a row the tool never
                # wrote past is a row that is written once.
                written = self._written_row
                self._written_row = ""
                self._open_line = ""
                self._answered = False
                text = text[len(written):].lstrip() if text.startswith(written) else text
                if not text.strip():
                    return
            self.lines.append(ShellLine(LINE_OUTPUT, text))
            # The line break ended the line that was open, and a command that
            # wrote a line is not a command waiting on the one before it.
            self._open_line = ""
            self._answered = False
            if text.strip():
                self._tail.append(text)
                del self._tail[:-LINES_READ_BACK]

    def open_line(self, text: str) -> None:
        """The line the command is writing, and has not ended yet.

        A tool that waits for an answer writes its question and stops on it:
        the question arrives without a line break, and it is what the
        transcript reads to know that a line given now is an **answer** and
        not a command (:attr:`awaiting_answer`).

        Args:
            text: The line as far as the command has written it, and an
                empty string when nothing of it is open.
        """
        with self._lock:
            if self._written_row and text.startswith(self._written_row):
                # The row the operator answered is being written on: what
                # is open is the rest of it.  Its start is on the
                # transcript, and a question written there is not a
                # question that waits for a second answer.
                text = text[len(self._written_row):].lstrip()
            if text == self._open_line:
                return
            self._open_line = text
            # The command said something new: whatever it says now is not
            # answered yet, however the last question ended.
            self._answered = False

    @property
    def pending(self) -> str:
        """The line the command is writing and has not ended, for the view.

        A question that waits is on this line, and a pane that drew only the
        lines that are ended would show the operator nothing at the moment
        the command stopped to ask him something.

        Returns:
            The open line, and an empty string when nothing is open.
        """
        with self._lock:
            return self._open_line

    @property
    def awaiting_answer(self) -> bool:
        """Whether the command that runs waits for an answer right now.

        It does when a command runs, when nothing was answered since the
        command last wrote, and when the line it has not ended is a question
        (:func:`core.shell.question.is_question`).  The lines that are
        *ended* are not read here: a tool that asks leaves its question
        open, and the ended lines of a command that was answered carry the
        question it was answered for.

        Returns:
            True when a line given now is an answer to the command.
        """
        with self._lock:
            return (
                self.running
                and not self._answered
                and is_question(self._open_line)
            )

    def answered(self, text: str) -> None:
        """The answer the operator gave to the command that runs.

        The answer goes into the transcript where it was given: nothing of
        the tool echoes it -- its input is a pipe, and a pipe does not echo
        -- so a transcript that did not write it would leave the operator
        with a conversation only one side of which can be seen.

        Args:
            text: The line the operator gave.
        """
        with self._lock:
            if self._open_line.strip():
                # The question goes into the transcript **before** the
                # answer.  The pipe does not echo, so the question reaches
                # the transcript only when the reader ends it -- after the
                # tool wrote the rest of its output -- and the operator
                # would read his own answer above the question it answered.
                self.lines.append(
                    ShellLine(LINE_OUTPUT, self._open_line.rstrip())
                )
                self._written_row = self._open_line
            self.lines.append(ShellLine(LINE_ANSWER, text))
            self._answered = True
            self._answered_any = True
            self._open_line = ""
            self._follow_end = True

    def end(
        self,
        exit_code: int,
        duration_ms: float = 0.0,
        cwd: str = "",
        interrupted: bool = False,
        elevated: str = "",
    ) -> None:
        """A command is over.

        The exit code is written into the transcript **when it is not
        zero**: a command that ended well ended well, and a line under
        every one of them is a line nobody reads.  The one exception is
        the command that went through the privilege window: it says how it
        ended even when it ended well, because the operator gave a
        password to a window of another program and has no other way of
        knowing whether the command ran at all.  The directory is
        written when the command moved it, because the next command runs
        in the new one and the operator has to see the move.

        A command that **stopped on a question** gets a line of its own:
        the input of a command is closed, so the question was never
        answered, and a prompt that ends in somebody else's ``Abort.``
        reads like a refusal of the operator's own line.  The question is
        the last thing the command wrote, so it is above the line, and the
        line says why it went unanswered -- see :mod:`core.shell.question`.

        Args:
            exit_code: What the command returned.
            duration_ms: What it took, in milliseconds.
            cwd: The directory the shell stands in after the command.
            interrupted: Whether the operator stopped it with ``Ctrl+C``.
            elevated: The user the command was elevated to, and an empty
                string when it was not elevated.
        """
        with self._lock:
            self.running = False
            self._written_row = ""
            moved = bool(cwd) and cwd != self.cwd
            if cwd:
                self.cwd = cwd

            if interrupted:
                self.lines.append(ShellLine(LINE_NOTE, "the command was stopped"))
            elif exit_code != 0:
                self.lines.append(
                    ShellLine(LINE_NOTE, f"exit {exit_code} · {_duration(duration_ms)}")
                )
                # A command that stopped on a question is the one failure a
                # line of the output does not explain: the tool asked, read
                # nothing, and wrote the "no" of its own.  The transcript says
                # so -- unless the operator answered it, in which case the
                # question in the output is the one he answered.
                if not self._answered_any and asked_in(self._tail):
                    self.lines.append(ShellLine(LINE_NOTE, UNANSWERED_QUESTION))
            elif elevated:
                # A command that went through the window of polkit is the
                # one command whose ending is not written into its output:
                # the window, the password and the run of the program are
                # three things the operator did not see, and "it worked" is
                # a line he has no other way of reading.
                self.lines.append(
                    ShellLine(
                        LINE_NOTE,
                        f"{elevated} · exit 0 · {_duration(duration_ms)}",
                    )
                )
            self._tail = []
            self._open_line = ""
            self._answered = False
            self._answered_any = False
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
            self._open_line = ""
            self._written_row = ""
            self._answered = False
            self._answered_any = False
            self.lines.append(ShellLine(LINE_NOTE, message))

    def clear(self) -> None:
        """Empty the transcript, and keep the directory it ran in."""
        with self._lock:
            self.lines.clear()
            self.lines_left_out = 0
            self.problem = ""
            self._tail = []
            self._open_line = ""
            self._written_row = ""
            self._answered = False
            self._answered_any = False
            self._follow_end = True

    # ------------------------------------------------------------------
    # The window of the transcript
    # ------------------------------------------------------------------

    def follow_the_end(self) -> None:
        """Ask the drawing side to go to the end of the transcript.

        The shell asks for it when it is entered and when a command is
        given.  The request is taken once, with
        :meth:`take_follow_request`: a pane that was asked to follow the
        end would undo the ``PgUp`` the operator gave after it.
        """
        with self._lock:
            self._follow_end = True

    def take_follow_request(self) -> bool:
        """Take the request to follow the end, and forget it.

        Returns:
            True when the drawing side should go to the end of the
            transcript; False when nobody asked for it since the last
            time it was taken.
        """
        with self._lock:
            wanted = self._follow_end
            self._follow_end = False
            return wanted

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
        """Walk back into the commands of this shell."""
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
        """Put a line into the history of the shell.

        The history is the shell's own, the way the history of the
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

    The text is made here, and not by the thing that draws it, so that
    every interface of the shell says a duration the same way.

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
    "LINE_ANSWER",
    "LINE_COMMAND",
    "LINE_NOTE",
    "LINE_OUTPUT",
    "MAX_OUTPUT_LINES",
    "UNANSWERED_QUESTION",
    "ShellLine",
    "ShellState",
]
