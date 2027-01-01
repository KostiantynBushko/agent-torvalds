"""
The shell (#177) - the operator's own route to the command line.

The operator asked for a way to run a shell command **without a request
to the model**:

    By typing ``$`` in the command line view, the command line view and
    the Markdown Document Viewer are switched into the shell mode.  All
    commands typed in the command line view go directly to shell
    execution.

and for the way back:

    to enter the shell mode the operator types ``$``, and to exit the
    shell mode the operator types ``\\exit``.

The word that opens the shell here is ``\\$``.  The quotes above are
the words of the request that opened the issue; the words of the console
carry the backslash (``\\exit``, ``\\clear``), and a line that begins
with a bare ``$`` is a request to the model, as it always was -- the key
to a shell is not a character to be typed by accident.

This module is the shell itself: what ``\\$`` and ``\\exit`` do, what a key
of the line does, and how a line becomes a command.  The state it keeps is
:mod:`core.shell.state`; the process it starts is :mod:`core.shell.runner`.

**Nothing of the console is here.**  The document pane, the command bar and
the registry of the commands of the TUI are exactly what they were (R4): the
shell is a state and a line of its own, the document the operator was reading
is not touched while the shell is on the screen -- it is not on the screen,
and it is the same document when he comes back (R2, R5).

**Nothing of a terminal is here either.**  The shell is a plain Python
library: it does not import ``rich``, it does not import a view, and it does
not know that anything is drawn.  The multi-window console draws it with the
two views of :mod:`components.tui.shell_transcript` and
:mod:`components.tui.shell_input`; the classic CLI of the agent can give it a
line of its own and print what it says, and the shell would not know the
difference.  What an interface owes this module is a **key name** -- the
strings below, the way an input reader names a key -- and the text of a paste,
which is text and not a key.

**One word, two purposes.**  ``\\exit`` at the console ends the run; in the
shell it gives the console back, and the second ``\\exit`` -- given at the
console, after the first one has done its work -- does what it always did.
The operator accepted the share of the word, and the interface says which of
the two purposes is in front of him (R5).

**A line given to a command that waits is its answer.**  One command runs at a
time, and a line given while one runs is refused -- except on the one moment a
command speaks and stops: a tool that asks a question (``Do you want to
continue? [Y/n]``) is waiting for a line, and the line the operator types is
written into it (:meth:`ShellMode.answer`).  The rule of "a line that is not a
command" is not stretched by it: the question is read from the line the tool
has not ended (:attr:`core.shell.state.ShellState.awaiting_answer`), so the
answer is given to a command that asked, and a command that did not ask is
given nothing.

Category: Core / Shell
Retriever Keywords: shell, mode, switch, exit, keys, command, bypass, library
"""

from __future__ import annotations

import os
from typing import Optional

from .privilege import (
    EXIT_NO_PROGRAM,
    EXIT_NOT_AUTHORIZED,
    NO_PROGRAM,
    NOT_AUTHORIZED,
    PrivilegePlan,
    plan_command,
)
from .runner import ShellRunner
from .state import ENTER_WORD, EXIT_WORD, ShellState


class ShellMode:
    """The shell: its state, its runner, and its keys.

    Args:
        start_dir: The directory the first command of the shell runs in.
        runner: The runner of the commands.  None means a runner of the
            shell's own -- the tests pass one that does not start a
            process.
    """

    def __init__(
        self,
        start_dir: str = "",
        runner: Optional[ShellRunner] = None,
    ) -> None:
        # The directory is settled when the shell is built: a relative
        # one would be a different directory after the first ``cd``, and
        # the transcript would say the shell moved when it did not.
        self.state = ShellState(
            cwd=os.path.abspath(start_dir) if start_dir else ""
        )
        self.runner = runner if runner is not None else ShellRunner()
        #: The plan of the command that runs, when it was an elevated one.
        #: The end of the command reads it to say what polkit answered, and
        #: one command runs at a time, so it is the plan of the one running.
        self._privilege: Optional[PrivilegePlan] = None
        #: Whether the shell is on the screen.  The application reads it
        #: for every frame, and for every key.
        self.active = False

    # ------------------------------------------------------------------
    # The switch
    # ------------------------------------------------------------------

    def enter(self) -> None:
        """``\\$`` + Enter: the console gives way to the shell.

        The document of the console and the line the operator was
        writing are not touched: they are underneath, and they are what
        he gets back.  The line of the shell starts empty -- the ``\\$``
        that opened it is not a part of the command that follows it.
        """
        self.active = True
        self.state.input_buffer = ""
        self.state.cursor_pos = 0
        self.state.follow_the_end()

    def leave(self) -> None:
        """``\\exit`` + Enter: the console comes back.

        A command that still runs is **not** stopped: its output goes
        into the transcript, and the shell is the same transcript when
        the operator comes back to it.  The console returns whole -- its
        document and its line are the ones that were underneath, because
        nothing of the shell was ever written into them.
        """
        self.active = False
        self.state.input_buffer = ""
        self.state.cursor_pos = 0
        self.state.history_index = -1

    def close(self) -> None:
        """Let go of the command that runs, if one runs."""
        self.runner.close()

    # ------------------------------------------------------------------
    # The command
    # ------------------------------------------------------------------

    def submit_typed_line(self) -> bool:
        """Submit the line the operator typed.

        A line given while a command runs is **not** taken: it stays on
        the screen, and the operator either waits for the command or
        stops it with ``Ctrl+C``.  A line that was taken and refused
        would have to be typed again, and a line that is still there can
        be run with one key.

        The one exception is the command that waits for an answer: the line
        is taken, and it is written into the command -- the tool asked, and
        the line on the screen is what it asked for.

        Returns:
            True when the line was taken -- it was run, it was the answer of
            a command that waits, or it was the word that gives the console
            back.
        """
        if self.state.running and not self.state.awaiting_answer:
            self.state.note("a command still runs - Ctrl+C stops it")
            return False
        return self.submit(self.state.take_the_line())

    def submit(self, line: str) -> bool:
        """Give a line to the shell.

        The line is the word that gives the console back, or a command.
        The word is caught **here**, before the runner is called, and it
        is matched as the whole line once trimmed -- so a line that
        merely carries it (``echo '\\exit'``) is a line the shell runs
        (R6).

        A line that begins with ``sudo`` is read by
        :func:`core.shell.privilege.plan_command` before anything runs: it
        either becomes a program that polkit runs as its target user, or it
        is refused with the reason in the transcript.  It is never run
        plain -- a ``sudo`` the shell could not elevate is not a ``sudo``
        it should fake.

        Args:
            line: The line the operator gave.

        Returns:
            True when the line was taken, and False when it was empty or
            refused -- a command still runs.
        """
        if not line.strip():
            # An empty line is no command.  It is still an answer when a
            # command waits on a question with a default: the line break is
            # what the operator meant to give it, and nothing else.
            if self.state.awaiting_answer:
                return self.answer(line)
            return False

        self.state.remember(line)

        if self.state.is_reserved(line):
            self.leave()
            return True

        # A command that asked and stopped is waiting for this line.  It is
        # checked after the word that gives the console back: the way out of a
        # command that waits is the word, and not an answer the tool would
        # read as the operator's judgement on his own line.
        if self.state.awaiting_answer:
            return self.answer(line)

        if self.state.running:
            self.state.note("a command still runs - Ctrl+C stops it")
            return False

        plan = plan_command(line)
        if plan.refused:
            # A line the shell will not elevate is a line it does **not**
            # run plain: ``sudo`` with a pipe in it would fail at the
            # missing terminal, and the operator would read an error of the
            # shell instead of the reason of the privilege route.
            self.state.failed(plan.reason)
            return True

        self.state.begin(line)
        if plan.escalated:
            # What runs is not what was typed -- the ``sudo`` is the plan's
            # and the program is ``pkexec``'s -- so the transcript says what
            # runs, and as whom, before the first line of its output.
            self.state.note(plan.summary)
            self._privilege = plan
            started = self.runner.run(
                line,
                self.state.cwd,
                self.state.output,
                self._done,
                argv=plan.argv,
                on_partial=self.state.open_line,
            )
        else:
            started = self.runner.run(
                line,
                self.state.cwd,
                self.state.output,
                self._done,
                on_partial=self.state.open_line,
            )
        if not started:
            self.state.failed(
                "the command was not started - is the shell on this machine?"
            )
        return True

    def answer(self, line: str) -> bool:
        """Hand a line to the command that waits, as the answer to its question.

        The line is the operator's, and nothing is added to it: the shell
        does not take the default of a prompt, does not append a yes and does
        not answer a question the tool did not ask.  The answer goes into the
        transcript where it was given, because a pipe does not echo.

        Args:
            line: The line the operator gave.

        Returns:
            True when the command took it, and False when it is not waiting
            for an answer, or when it closed its input before the line could
            reach it.
        """
        if not self.state.awaiting_answer:
            return False
        if not self.runner.answer(line):
            self.state.note("the answer did not reach the command - it is gone")
            return False
        self.state.answered(line)
        return True

    def _done(
        self,
        exit_code: int,
        cwd: str,
        duration_ms: float,
        interrupted: bool,
    ) -> None:
        """The command is over: its end goes into the transcript.

        The runner calls this from the thread that read the command.

        Args:
            exit_code: What the command returned.
            cwd: The directory the shell stands in, and an empty string
                when the shell did not say.
            duration_ms: What the command took, in milliseconds.
            interrupted: Whether the operator stopped it.
        """
        plan = self._privilege
        self._privilege = None
        # A command that ran out of the window of polkit says how it ended
        # even having ended well: the window, the password and the run of
        # the program are three things the operator did not see here, and
        # the silence of a plain command would leave him reading the output
        # of the command to find out whether it ran at all.
        elevated = plan.target if plan is not None and not interrupted else ""
        self.state.end(
            exit_code, duration_ms, cwd, interrupted, elevated=elevated
        )

        # ``pkexec`` says two things with an exit code of its own: polkit did
        # not authorise the command, or the program could not be run.  The
        # code alone is a number the operator has to look up, and the reason
        # is a line of the transcript.
        if plan is not None and not interrupted:
            if exit_code == EXIT_NOT_AUTHORIZED:
                self.state.note(NOT_AUTHORIZED)
            elif exit_code == EXIT_NO_PROGRAM:
                self.state.note(NO_PROGRAM)

    def interrupt(self) -> bool:
        """``Ctrl+C``: stop the command that runs, or clear the line.

        Returns:
            True when something was stopped or cleared.
        """
        if self.runner.interrupt():
            return True
        if self.state.input_buffer:
            self.state.input_buffer = ""
            self.state.cursor_pos = 0
            return True
        return False

    # ------------------------------------------------------------------
    # The keys
    # ------------------------------------------------------------------

    def insert_text(self, text: str) -> None:
        """Put text into the line, as text and not as a key.

        A paste arrives in one piece and it is not a keypress: the
        interface that read it hands it over here.  What the text has to
        be cleaned of -- the control characters of a clipboard, the line
        endings of the system it was copied on -- is the interface's
        business, because the terminal those characters act on is the
        interface's and not this library's.

        Args:
            text: The text to put into the line, at the cursor.
        """
        self.state.insert(text)

    def handle_key(self, key: str) -> bool:
        """Handle a key of the shell.

        The keys of the shell are the keys of a line: the same names the
        command bar of the console uses, and the names an interface maps
        its own keys to.  A key that is not one of them is left to the
        caller, so that the chords of the console stay live in the shell
        as well.

        The **scroll** of the transcript is not here: the lines are
        wrapped to the width of whatever draws them, and a page of a
        transcript nobody has wrapped is a page of the wrong size.  The
        interface keeps the window, and it gives the page keys to it.

        Args:
            key: The name of the key, the way the reader names it.

        Returns:
            True when the key was the shell's, and the caller must not
            handle it again.
        """
        if key == "ENTER":
            self.submit_typed_line()
            return True

        if key == "BACKSPACE":
            self.state.backspace()
            return True
        if key == "DELETE":
            self.state.delete()
            return True
        if key in ("LEFT", "RIGHT", "HOME", "END"):
            self.state.move(key)
            return True

        if key == "UP":
            self.state.history_up()
            return True
        if key == "DOWN":
            self.state.history_down()
            return True

        if key == "CTRL_C":
            self.interrupt()
            return True

        # ``Ctrl+D`` is not the way out of the shell, the way the shell's
        # own ``exit`` is not: the way out is a word the operator types,
        # and it is ``\exit`` (R5).  The key does nothing here, and the
        # transcript says so the first time it is given.
        if key == "CTRL_D":
            self.state.note("Ctrl+D does not leave the shell - \\exit does")
            return True

        if key.startswith("ALT_"):
            character = " " if key == "ALT_SPACE" else key[4:]
            if len(character) == 1 and character.isprintable():
                self.state.insert(character)
                return True
            return False

        if len(key) == 1 and key.isprintable():
            self.state.insert(key)
            return True

        return False


__all__ = ["ENTER_WORD", "EXIT_WORD", "ShellMode"]
