"""
The shell in the classic console of the Torvalds agent (#177).

The shell the operator types into is a library of the core —
:mod:`core.shell` — and it draws nothing.  The multi-window console gives
it two views of its own; this module gives it the line of the classic
console of ``agent-torvalds-cli.py``, which is a line and not a pane.

**What the console owes the library** is what any interface owes it: a
line, the keys it was given as names, and the text of a paste.  The
classic console reads whole lines, so the keys are not here at all -- a
line arrives complete, and the line is the command.  What remains is the
transcript: the library appends the lines of a command to the state as
the command writes them, and this module prints the ones it has not
printed yet, which is what makes the output arrive *while* the command
runs instead of after it.

**The two words are the two words of the console.**  ``\\$`` alone at the
console gives the line to the shell, and ``\\exit`` alone in the shell
gives the console back.  ``\\exit`` at the console still ends the run: the
word is caught in the shell **before** the console sees it, exactly as it
is caught in the library before the runner sees it, and a line that
merely carries it (``echo '\\exit'``) is a line the shell runs.

**A command that asks a question is answered at the prompt of its own
question.**  The console reads whole lines, and a tool that waits for an
answer writes its question and stops on it without a line break: there is no
line of the transcript to print until the tool writes past it.  So the
question is the prompt of the answer -- `Do you want to continue? [Y/n] y` --
and the line the operator typed is written into the command
(:meth:`CliShellMode._answer`).  The answer stands in the transcript under the
question (`› y`), because the pipe the command reads does not echo.

**``Ctrl+C`` belongs to the command, not to the agent.**  The console's
own reader is a signal, and the signal handler of the agent ends the run;
an operator who stopped a command with ``Ctrl+C`` would take the agent
down with it.  While a command of the shell runs, the key is routed to
the command -- to the group of the process, through the runner -- and the
handler of the agent is given back the moment the command is over.

Category: TUI / Shell mode
Retriever Keywords: shell, cli, console, reprompt, mode, switch, streaming
"""

from __future__ import annotations

import asyncio
import signal
import threading
from typing import Any, Optional

from rich.console import Console
from rich.markup import escape

from components.console_output import print_verbatim
from core.shell import (
    ENTER_WORD,
    EXIT_WORD,
    LINE_ANSWER,
    LINE_COMMAND,
    LINE_OUTPUT,
    ShellMode,
)

#: The prompt of the line of the shell.  It is the dollar of a shell, and
#: not the ``>>> `` of the console: the operator sees which of the two
#: lines he is typing into.
SHELL_PROMPT = "[green]$ [/green]"

#: What the console says when the shell takes the line -- the two words
#: that switch, and the fact that the model is not called.
ENTER_BANNER = (
    "shell mode - every line runs in the shell, and the model is not called.\n"
    f"type {EXIT_WORD} to give the console back."
)

#: What the console says when the shell gives the line back.
LEAVE_NOTE = f"the console is back - {ENTER_WORD} alone enters the shell again"

#: The mark in front of the line of a command, and the way the output of a
#: command and a note of the shell are printed.
COMMAND_PREFIX = "❯ "

#: The mark of the answer the operator gave to a command that was waiting
#: for one.  A pipe does not echo, so the transcript is the only place the
#: answer is seen.
ANSWER_PREFIX = "› "

#: The seconds between two looks at the transcript while a command runs.
#: It is short enough that the output looks like a stream and long enough
#: that the loop does not spin.
POLL_SECONDS = 0.02


class CliShellMode:
    """The shell of the classic console: the switch, the line, the output.

    The class is the seam between the console's loop and the library.  It
    owns no state of its own beyond the lines it has printed: the
    transcript, the line, the history and the directory are the library's,
    and they outlive one visit to the shell exactly as they do in the TUI.

    Args:
        console: The console the transcript is printed to.
        start_dir: The directory the first command runs in.
        mode: The shell to drive.  ``None`` means a shell of the mode's
            own -- the tests pass one whose runner starts no process.
        poll: The seconds between two looks at the transcript.
    """

    def __init__(
        self,
        console: Console,
        start_dir: str = "",
        mode: Optional[ShellMode] = None,
        poll: float = POLL_SECONDS,
    ) -> None:
        self.console = console
        self.mode = mode if mode is not None else ShellMode(start_dir=start_dir)
        self._poll = poll
        #: The lines of the transcript that have reached the console.  The
        #: transcript outlives one visit to the shell, and so does this
        #: count: the operator who leaves and comes back is not shown the
        #: commands he has already read.
        self._printed = 0

        #: The question that was written as the prompt of the answer to it.
        #: The tool closes that line only when it writes past it, and the
        #: console must not print the question a second time when it does.
        self._shown_question = ""

    # ------------------------------------------------------------------
    # The switch
    # ------------------------------------------------------------------

    @property
    def active(self) -> bool:
        """Whether the shell holds the line right now."""
        return self.mode.active

    @property
    def prompt(self) -> str:
        """The prompt of the line the operator types into."""
        return SHELL_PROMPT

    def enter(self) -> None:
        """``\\$`` at the console: the shell takes the line."""
        self.mode.enter()
        self.console.print(ENTER_BANNER, markup=False, highlight=False)

    def handle_console_line(self, line: str) -> bool:
        """Take the line of the console, when it is the word that switches.

        ``\\$`` is the word **as the whole line**: ``\\$ ls -la`` is a
        request to the model, as it always was, and ``\\exit`` at the
        console is the word that ends the run and is left to the console
        to catch.

        Args:
            line: The line the operator gave at the console.

        Returns:
            True when the line was the switch and the console must not see
            it again.
        """
        if line != ENTER_WORD:
            return False
        self.enter()
        return True

    # ------------------------------------------------------------------
    # The line of the shell
    # ------------------------------------------------------------------

    async def handle_line(self, line: str) -> None:
        """Give a line to the shell, and print what it says as it says it.

        The command runs on the thread of the runner, and the transcript
        is printed while it runs: this waits for the command to be over,
        so that the next prompt is not written in the middle of the
        output, and the line the operator gave is never left half done.

        Args:
            line: The line the operator gave in the shell.
        """
        if not self.mode.active:
            # The console holds the line, and the shell has nothing to do
            # with it.  The caller asks the shell only while it is on the
            # screen, and a line that reached it anyway is not run.
            return

        if not self.mode.submit(line):
            # An empty line, or a line the shell refused -- the transcript
            # already says why, and the line is taken either way.
            self._flush()
            return

        if not self.mode.active:
            # ``\exit``: the library has already given the console back.
            self._flush()
            self.console.print(LEAVE_NOTE, markup=False, highlight=False)
            return

        await self._until_the_command_is_over()

    async def _until_the_command_is_over(self) -> None:
        """Print the transcript until the command that runs is over.

        A command that stops on a question is **answered here**: the console
        reads whole lines, and the line it reads while the command waits is
        the answer to the tool that asked -- the question is the prompt of
        that line, because a tool writes its question and stops on it
        without a line break, and the transcript has no line to print until
        the tool writes past it.

        ``Ctrl+C`` is the command's while this runs: the signal is routed
        to the group of the process, and the handler of the agent -- which
        ends the run -- is given back afterwards, whatever happened.
        """
        previous = self._take_ctrl_c()
        try:
            answered = set()
            self._shown_question = ""
            while self.mode.state.running:
                self._flush()
                question = self.mode.state.pending
                if (
                    self.mode.state.awaiting_answer
                    and question
                    and question not in answered
                ):
                    answered.add(question)
                    self._answer(question)
                await asyncio.sleep(self._poll)
            self._flush()
        finally:
            self._give_ctrl_c_back(previous)

    def _answer(self, question: str) -> None:
        """Read the answer of the command that waits, and hand it over.

        Args:
            question: The question the command stopped on.
        """
        line = self.console.input(f"[dim]{escape(question)}[/dim] ")
        if self.mode.answer(line):
            # The question was the prompt of the answer, and the line that
            # closes it is the same text: the console has shown it once.
            self._shown_question = question
        self._flush()

    # ------------------------------------------------------------------
    # The transcript
    # ------------------------------------------------------------------

    def _flush(self) -> None:
        """Print the lines of the transcript that have not been printed.

        The lines are appended by the thread that reads the command, and
        this reads them from the loop of the console.  The count of the
        lines printed is kept, and the transcript is never emptied by the
        console, so a slice of it is enough -- and a transcript that was
        emptied anyway is printed from its new beginning.
        """
        lines = self.mode.state.lines
        if self._printed > len(lines):
            self._printed = 0
        fresh = lines[self._printed:]
        if not fresh:
            return
        self._printed += len(fresh)
        for line in fresh:
            self._render(line.kind, line.text)

    def _render(self, kind: str, text: str) -> None:
        """Print one line of the transcript, the way its kind is printed.

        The text of a command and the output of a command are **not**
        markup: a command that prints ``[red]`` prints those six
        characters, and Rich would eat them.  Only the mark and the note
        of the shell carry a style.

        Args:
            kind: What the line is -- a command, its output, or a note.
            text: The text of the line.
        """
        if kind == LINE_COMMAND:
            self.console.print(
                COMMAND_PREFIX + text,
                style="green",
                markup=False,
                highlight=False,
                soft_wrap=True,
            )
        elif kind == LINE_OUTPUT:
            shown = self._shown_question
            if shown and text.startswith(shown):
                # The question was the prompt of the answer, and the tool
                # wrote past it: what is printed is what it wrote **after**
                # the question, and not the question a second time.
                self._shown_question = ""
                text = text[len(shown):]
                if not text.strip():
                    return
            # The colour of the answer is not the colour of a command: what
            # the command printed is printed as it printed it.
            print_verbatim(self.console, text, style="")
        elif kind == LINE_ANSWER:
            self.console.print(
                ANSWER_PREFIX + text,
                style="cyan",
                markup=False,
                highlight=False,
                soft_wrap=True,
            )
        else:
            self.console.print(
                text,
                style="dim",
                markup=False,
                highlight=False,
                soft_wrap=True,
            )

    # ------------------------------------------------------------------
    # The interrupt
    # ------------------------------------------------------------------

    def _take_ctrl_c(self) -> Optional[Any]:
        """Route ``Ctrl+C`` to the command that runs.

        The signal is a signal of the machine, and it can be taken only
        from the main thread of the process -- the thread the console's
        loop runs in.  A caller in another thread is left the handler of
        the agent, and the command is stopped the way the shell stops it.

        Returns:
            The handler that was there, for :meth:`_give_ctrl_c_back`, or
            ``None`` when the signal was not taken.
        """
        if threading.current_thread() is not threading.main_thread():
            return None
        try:
            previous = signal.getsignal(signal.SIGINT)
            signal.signal(signal.SIGINT, self._interrupted)
        except (ValueError, OSError):  # pragma: no cover - a signal that cannot be set
            return None
        return previous

    def _give_ctrl_c_back(self, previous: Optional[Any]) -> None:
        """Give the console's handler of ``Ctrl+C`` back.

        Args:
            previous: What :meth:`_take_ctrl_c` returned.
        """
        if previous is None:
            return
        try:
            signal.signal(signal.SIGINT, previous)
        except (ValueError, OSError):  # pragma: no cover - a signal that cannot be set
            pass

    def _interrupted(self, signum=None, frame=None) -> None:
        """``Ctrl+C``: stop the command that runs, and not the agent.

        Args:
            signum: The signal number, as the handler of a signal is given.
            frame: The frame of the handler, as it is given.
        """
        self.mode.interrupt()


__all__ = [
    "ANSWER_PREFIX",
    "CliShellMode",
    "COMMAND_PREFIX",
    "ENTER_BANNER",
    "LEAVE_NOTE",
    "POLL_SECONDS",
    "SHELL_PROMPT",
]
