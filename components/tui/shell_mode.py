"""
The shell mode of the Torvalds console (#177).

The operator asked for a way to run a shell command **without a request
to the model**:

    By typing ``$`` in the command line view, the command line view and
    the Markdown Document Viewer are switched into the shell mode.  All
    commands typed in the command line view go directly to shell
    execution.

and for the way back:

    to enter the shell mode the operator types ``$``, and to exit the
    shell mode the operator types ``\\exit``.

The word that opens the mode here is ``\\$``.  The quotes above are
the words of the request that opened the issue; the words of the console
carry the backslash (``\\exit``, ``\\clear``), and a line that begins
with a bare ``$`` is a request to the model, as it always was -- the key
to a shell is not a character to be typed by accident.

This module is the mode itself: what ``\\$`` and ``\\exit`` do, what the
keys of the shell do, and how a line becomes a command.  The two views
it draws with are :mod:`components.tui.shell_transcript` and
:mod:`components.tui.shell_input`; the state it keeps is
:mod:`components.tui.shell_state`; the process it starts is
:mod:`components.tui.shell_runner`.

**The console is not edited to carry the mode.**  The document view, the
command bar and the registry of the commands are exactly what they were
(R4): the mode is a second view in the same two places of the layout, it
has its own state, and the document the operator was reading is not
touched while the shell is on the screen -- it is not on the screen, and
it is the same document when he comes back (R2, R5).

**One word, two purposes.**  ``\\exit`` at the console ends the run; in
the mode it gives the console back, and the second ``\\exit`` -- given at
the console, after the first one has done its work -- does what it always
did.  The operator accepted the share of the word, and the input view
says which of the two purposes is in front of him (R5).

Category: TUI / Shell mode
Retriever Keywords: shell, mode, switch, exit, keys, command, bypass, tui
"""

from __future__ import annotations

import os
from typing import Optional

from components.tui.input_reader import PastedText
from components.tui.input_text import normalize_paste
from components.tui.shell_runner import ShellRunner
from components.tui.shell_state import ENTER_WORD, EXIT_WORD, ShellState

#: The number of lines a page of the transcript is scrolled by.
SCROLL_PAGE = 6


class ShellMode:
    """The shell mode: its state, its runner, and its keys.

    Args:
        start_dir: The directory the first command of the mode runs in.
        runner: The runner of the commands.  None means a runner of the
            mode's own -- the tests pass one that does not start a
            process.
    """

    def __init__(
        self,
        start_dir: str = "",
        runner: Optional[ShellRunner] = None,
    ) -> None:
        # The directory is settled when the mode is built: a relative
        # one would be a different directory after the first ``cd``, and
        # the transcript would say the shell moved when it did not.
        self.state = ShellState(
            cwd=os.path.abspath(start_dir) if start_dir else ""
        )
        self.runner = runner if runner is not None else ShellRunner()
        #: Whether the mode is on the screen.  The application reads it
        #: for every frame, and for every key.
        self.active = False

    # ------------------------------------------------------------------
    # The switch
    # ------------------------------------------------------------------

    def enter(self) -> None:
        """``\\$`` + Enter: the console gives way to the shell.

        The document of the console and the line the operator was
        writing are not touched: they are underneath, and they are what
        he gets back.  The line of the mode starts empty -- the ``\\$``
        that opened it is not a part of the command that follows it.
        """
        self.active = True
        self.state.input_buffer = ""
        self.state.cursor_pos = 0
        self.state.scroll.follow_the_end()

    def leave(self) -> None:
        """``\\exit`` + Enter: the console comes back.

        A command that still runs is **not** stopped: its output goes
        into the transcript, and the mode is the same transcript when
        the operator comes back to it.  The console returns whole -- its
        document and its line are the ones that were underneath, because
        nothing of the mode was ever written into them.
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

        Returns:
            True when the line was taken -- it was run, or it was the
            word that gives the console back.
        """
        if self.state.running:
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

        Args:
            line: The line the operator gave.

        Returns:
            True when the line was taken, and False when it was empty or
            refused -- a command still runs.
        """
        if not line.strip():
            return False

        self.state.remember(line)

        if self.state.is_reserved(line):
            self.leave()
            return True

        if self.state.running:
            self.state.note("a command still runs - Ctrl+C stops it")
            return False

        self.state.begin(line)
        started = self.runner.run(
            line,
            self.state.cwd,
            self.state.output,
            self._done,
        )
        if not started:
            self.state.failed(
                "the command was not started - is the shell on this machine?"
            )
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
        self.state.end(exit_code, duration_ms, cwd, interrupted)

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

    def handle_key(self, key: str) -> bool:
        """Handle a key of the mode.

        The keys of the mode are the keys of a line -- the same ones the
        command bar carries -- and the keys of the pane of the mode.  A
        key that is not one of them is left to the application, so that
        the chords of the console stay live in the shell as well.

        Args:
            key: The name of the key, the way the reader names it.

        Returns:
            True when the key was the mode's, and the application must
            not handle it again.
        """
        if isinstance(key, PastedText):
            self.state.insert(normalize_paste(key))
            return True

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

        if key == "PGUP":
            self.state.scroll.scroll_up(SCROLL_PAGE)
            return True
        if key == "PGDN":
            self.state.scroll.scroll_down(SCROLL_PAGE)
            return True

        if key == "CTRL_C":
            self.interrupt()
            return True

        # ``Ctrl+D`` is not the way out of the mode, the way the shell's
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


__all__ = ["ENTER_WORD", "EXIT_WORD", "SCROLL_PAGE", "ShellMode"]
