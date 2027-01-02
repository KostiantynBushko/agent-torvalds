"""
The runner of the shell (#177).

The shell runs the line the operator gave **directly**: no request to the
model, no tool call, no timeout of the toolkit, no permission prompt of
the toolkit (R3).

The runner is not the toolkit's ``execute_shell_command``, and it does
not call it.  That function is the route the **model** takes to the
shell: it waits for the command to be over before it returns anything,
it gives the command the timeout of a tool call, and it escalates a
``sudo`` through ``pkexec``.  A shell the operator types into needs the
opposite of all three -- the output arrives while the command runs, the
command is over when the operator stops it, and nothing of the console
takes part in a privilege decision.  What it keeps of the toolkit's
route is the shape of the answer: what the command printed, and what it
returned.

**The working directory is kept.**  A command that moves the shell --
``cd /tmp`` -- moves the one the next command runs in: the shell reports
where it stands when the command is over, and the runner hands that
directory back with the exit code.  The environment is not kept: an
``export`` on one line is gone on the next one.  A variable given to one
command (``VAR=value command``) is given to that command.

**The code of the line is the code of the shell.**  The report of the
directory is a command of the shell the line was given to, and a shell
answers for the last command it ran -- so the code of the line is put aside
before the report is written, and given back as the code the command
returned (:data:`STATUS`).  Without it every plain line of the shell came
back as a line that ended well: a command that failed printed no exit code
in the transcript, and the note of a question nobody answered had nothing to
hang on.  A line that needs root is not affected -- the runner waits for
``pkexec`` itself, and the code is its own.

**The terminal is not the shell's; the input is the operator's.**  The
command is started with a **pipe** on its input and not with the terminal:
the console is drawing on the terminal, and a command that read from it
would take the keys the operator meant for the console, and would leave the
screen in a state the console did not draw.  What the pipe carries is the
line the operator gives while the command waits -- a command that stops on
a question (``Do you want to continue? [Y/n]``) is answered, and not given
the end of the file (:meth:`ShellRunner.answer`).  A command is handed one
line at a time, and the pipe is closed the moment the command closes its
own output, so a program that waits on an input nobody will write is not
left waiting for it.

**A question that waits is a line that is not ended.**  A tool writes its
question and stops on it: the question arrives without a line break, and it
is the only line of the output that can still be open when the command is
waiting.  So the open line is handed over as it grows
(:data:`PartialHandler`), and the mode reads the question there -- the lines
that *are* ended are the ones the tool wrote after the answer it did not
get, and reading those for a question would take a question that was
answered for one that was not.

**The two streams of a command are one stream here.**  The error stream
is handed to the same pipe as the output, so a line of ``stderr`` stands
in the transcript where the command wrote it, and not at the end of the
output.  What is lost is which of the two wrote the line; what is kept
is the order, and the order is what the operator reads.

**A command cannot be waited for in the loop that paints the screen.**
The output is read on a thread of its own, and every line is handed to
the state of the mode as it arrives.  ``Ctrl+C`` sends the interrupt to
the **group** of the command -- the shell and everything it started --
and not to the console.

**Nothing here knows a terminal, and nothing here draws.**  The runner is a
plain Python library: it starts a process, reads what it wrote and reports
what it returned.  Whether the lines it hands over end up in a pane of the
console, in a pipe or in a file is the caller's business.

Category: Core / Shell
Retriever Keywords: shell, runner, subprocess, streaming, cwd, interrupt,
    library
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from typing import Callable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

#: The shell the lines are given to.
DEFAULT_SHELL = "/bin/bash"

#: The variable that carries the exit code of the line **across** the
#: report.  The report is a command of the same shell, and a shell answers
#: for the last command it ran: without the variable, every line of the
#: shell would come back as a line that ended well, and the transcript
#: would print no exit code at all.
STATUS = "__torvalds_status"

#: The bytes read from the command at a time.
READ_SIZE = 4096

#: The seconds a command that was interrupted is given to end by itself,
#: before the group it lives in is killed outright.
KILL_GRACE = 1.0

#: What a command was handed: a line of its output, as it arrives.
OutputHandler = Callable[[str], None]

#: What a command is writing and has not ended yet: the open line, as it
#: grows.  A tool that waits for an answer writes its question and stops on
#: it, without a line break, so the question that waits is the line that is
#: not ended yet.
PartialHandler = Callable[[str], None]

#: What the runner hands back when a command is over: the exit code, the
#: directory the shell stands in, what the command took, and whether the
#: operator stopped it.
DoneHandler = Callable[[int, str, float, bool], None]


def rows(text: str, partial: str) -> Tuple[List[str], str]:
    """The rows a piece of output ends, and the row it leaves open.

    A line ends on its line break, and a piece of a stream ends where it
    ends: what is left over is the line that is still being written, and it
    is carried to the piece that follows.

    A **carriage return** is a second thing.  A command that draws progress
    -- the percentage of a copy, a bar, the count of a download -- writes
    its row, returns to the start of it, and writes the row again; a
    terminal keeps the last version of the row and nothing of the ones
    before it.  The transcript is read the same way: a return that does not
    begin a CRLF starts the row again, and a progress line arrives as one
    line and not as a column of them.

    Args:
        text: The piece of the stream that was read.
        partial: The row that was open when the piece arrived.

    Returns:
        The rows the piece ended, in the order the command wrote them, and
        the row that is still open.
    """
    completed: List[str] = []

    if "\r" not in text:
        # The common piece, and the fast one: nothing goes back, so a row
        # ends on its break and nothing else.
        start = 0
        while True:
            end = text.find("\n", start)
            if end < 0:
                return completed, partial + text[start:]
            completed.append(partial + text[start:end])
            partial = ""
            start = end + 1

    # A return.  The row is built a character at a time, because the byte
    # that follows the return is what says whether the row begins again or
    # ends: the return of a CRLF is a line break written the other way.
    # A return that ends the piece is read as the break of a CRLF -- a
    # terminal sends a line break as one \r\n, and a piece that cuts it in
    # two is far likelier than a redraw that stops on its return.
    buffer = [partial]
    position = 0
    length = len(text)
    while position < length:
        character = text[position]
        if character == "\n":
            completed.append("".join(buffer))
            buffer = []
        elif character == "\r":
            following = text[position + 1] if position + 1 < length else "\n"
            if following != "\n":
                buffer = []
            else:
                completed.append("".join(buffer))
                buffer = []
                if position + 1 < length:
                    position += 1
        else:
            buffer.append(character)
        position += 1
    return completed, "".join(buffer)


def build_argv(
    command: str,
    shell: str = DEFAULT_SHELL,
    report: Optional[int] = None,
) -> List[str]:
    """The argument vector that runs one line and reports where it ended.

    The line is given to a shell of its own, and the shell is asked for
    the directory it stands in once the line is over.  **The report travels
    on a channel of its own** -- the file descriptor ``report`` -- and never
    through the output of the command: the output of a command is every byte
    the command wrote, and not one byte of it is taken for the report,
    whatever the command printed, and whether or not it ended its last line
    (#180).

    With no channel (``report=None``) the line is run and nothing is
    reported.  That is what a line of the privilege route is: ``pkexec`` runs
    a program, no shell of ours stands between the line and the process, and
    the shell keeps the directory it had.

    The exit code of the line is kept **across** the report: the report is a
    command of the same shell, and a shell answers for the last command it
    ran -- so the code of the operator's line is put aside before the report
    is written, and given back as the code of the shell.

    Args:
        command: The line the operator gave.
        shell: The shell to run it with.
        report: The file descriptor the shell writes the directory it ended
            in, and ``None`` when the line reports nothing.

    Returns:
        The argument vector, ready for :class:`subprocess.Popen`.
    """
    if report is None:
        return [shell, "-c", command]
    program = (
        f"{command}\n"
        f"{STATUS}=$?\n"
        f"printf '%s' \"$PWD\" >&{int(report)}\n"
        f"exit ${STATUS}"
    )
    return [shell, "-c", program]


def _taken_report(channel: int) -> str:
    """Take the directory the shell reported, and close the channel.

    The shell wrote it before it exited, so the channel holds it already and
    the read waits for nothing.  A channel nobody wrote to -- a shell killed
    on its way out, an interrupt that ended it -- gives an empty string, and
    the shell keeps the directory it had (:meth:`ShellRunner.run`).

    The read does not block: a program the line left behind may still hold
    the other end of the pipe after the shell itself is gone, and a reader
    that waited for the end of that pipe would wait for a command that is
    already over.

    Args:
        channel: The reader's end of the pipe the shell reported on.

    Returns:
        The directory, exactly as the shell wrote it -- a directory whose
        name carries a line break is a directory like any other -- and ``""``
        when nothing was written.
    """
    chunks: List[bytes] = []
    try:
        os.set_blocking(channel, False)
        while True:
            try:
                chunk = os.read(channel, READ_SIZE)
            except BlockingIOError:
                break
            if not chunk:
                break
            chunks.append(chunk)
    except OSError as error:  # pragma: no cover - the system closed it
        logger.warning("The report of the shell was not read: %s", error)
    finally:
        try:
            os.close(channel)
        except OSError:  # pragma: no cover - closed twice
            pass
    return b"".join(chunks).decode("utf-8", errors="replace")


class ShellRunner:
    """Runs the lines of the shell mode, one command at a time.

    A command runs on a thread of its own, and its output is handed to
    the caller as it arrives.  One command runs at a time: the mode is a
    line the operator types, and a second line given while the first one
    runs would be a line with no place in the transcript.

    Args:
        shell: The shell the lines are given to.
    """

    def __init__(self, shell: str = DEFAULT_SHELL) -> None:
        self.shell = shell
        self._lock = threading.RLock()
        self._process: Optional[subprocess.Popen] = None
        self._interrupted = False
        self._thread: Optional[threading.Thread] = None

    @property
    def busy(self) -> bool:
        """Whether a command runs right now."""
        with self._lock:
            process = self._process
        return process is not None and process.poll() is None

    def run(
        self,
        command: str,
        cwd: str,
        on_line: OutputHandler,
        on_done: DoneHandler,
        argv: Optional[Sequence[str]] = None,
        on_partial: Optional[PartialHandler] = None,
    ) -> bool:
        """Run one line of the shell, and hand back everything it prints.

        The command is started here and read on a thread: this returns as
        soon as the process is up, and the caller keeps painting the
        screen while the command runs.

        Args:
            command: The line the operator gave.
            cwd: The directory the command runs in.
            on_line: What to call with every line of the output, in the
                order the command wrote them.
            on_done: What to call when the command is over, with its exit
                code, the directory it left the shell in, what it took and
                whether it was interrupted.
            argv: The program and its arguments, when the line is not one a
                shell reads.  A line of the privilege route is exactly that:
                polkit runs a program, and there is no shell between the
                line and the process to report the directory -- so the
                directory comes back empty, and the shell keeps the one it
                had.
            on_partial: What to call with the line the command is writing
                and has not ended yet, every time it grows.  A command that
                waits for an answer is the one that writes its question and
                stops on it, so the question is read from here and not from
                the lines that are ended -- see :data:`PartialHandler`.

        Returns:
            True when the command was started, and False when it could
            not be -- the shell is not on the machine, or the directory
            is gone.  The reason is logged, and it is the caller's to
            show.
        """
        with self._lock:
            if self.busy:
                return False
            self._interrupted = False

        channel: Optional[int] = None
        writing: Optional[int] = None
        if argv is not None:
            start = list(argv)
        else:
            # The channel the shell reports its directory on.  It is a pipe of
            # the runner's own and not the output of the command: the report
            # travels beside the output, so no byte a command prints can be
            # taken for it (#180).
            channel, writing = os.pipe()
            start = build_argv(command, self.shell, report=writing)
        try:
            process = subprocess.Popen(
                start,
                cwd=cwd or None,
                # The pipe the operator answers on.  It is not the terminal:
                # the terminal is the console's, and a command that read from
                # it would take the keys meant for the console.
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                bufsize=0,
                # The channel stays open in the shell, on the number the
                # argument vector names.
                pass_fds=(writing,) if writing is not None else (),
            )
        except OSError as error:
            logger.warning("The command was not started: %s", error)
            if channel is not None:
                os.close(channel)
            return False
        finally:
            # The reader holds the other end: the shell's copy is its own, and
            # a copy of ours left open would keep the channel from closing.
            if writing is not None:
                os.close(writing)

        with self._lock:
            self._process = process

        started = time.monotonic()
        self._thread = threading.Thread(
            target=self._read,
            args=(process, started, on_line, on_done, channel, on_partial),
            name="shell-mode-runner",
            daemon=True,
        )
        self._thread.start()
        return True

    def answer(self, text: str) -> bool:
        """Hand a line to the command that runs, as the answer to its question.

        The line is written to the pipe the command reads: it is the
        **operator's** line, and the shell gives it no meaning of its own --
        no default is filled in, nothing is appended to the answer, and a
        command that asks twice is answered twice.

        Args:
            text: The line the operator gave, without its line break.

        Returns:
            True when the line reached the command, and False when no
            command runs, or when it closed its input and nothing will
            read the line.
        """
        with self._lock:
            process = self._process

        if process is None or process.poll() is not None:
            return False
        stream = process.stdin
        if stream is None:  # pragma: no cover - the pipe is the runner's
            return False

        try:
            stream.write((text.rstrip("\n") + "\n").encode("utf-8", "replace"))
            stream.flush()
        except (OSError, ValueError) as error:
            logger.warning("The answer did not reach the command: %s", error)
            return False
        return True

    def interrupt(self) -> bool:
        """Stop the command that runs now.

        The interrupt goes to the **group** of the command: the shell the
        line was given to, and everything the line started.  A signal to
        the shell alone would leave the program it is waiting for
        running, and the transcript would say the command was stopped
        while it still holds the machine.

        Returns:
            True when a command was running and was interrupted.
        """
        with self._lock:
            process = self._process
            if process is None or process.poll() is not None:
                return False
            self._interrupted = True

        try:
            os.killpg(os.getpgid(process.pid), signal.SIGINT)
        except (ProcessLookupError, PermissionError):  # pragma: no cover - a race
            return False
        return True

    def close(self) -> None:
        """Let go of the command that runs, if one runs.

        The console is closing, and a command left running would keep a
        process of the operator's machine alive after the screen is
        gone.
        """
        with self._lock:
            process = self._process
        if process is not None and process.poll() is None:
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):  # pragma: no cover - a race
                pass
        if process is not None:
            self._close_the_input(process)

    # ------------------------------------------------------------------
    # The reading
    # ------------------------------------------------------------------

    def _read(
        self,
        process: subprocess.Popen,
        started: float,
        on_line: OutputHandler,
        on_done: DoneHandler,
        report: Optional[int] = None,
        on_partial: Optional[PartialHandler] = None,
    ) -> None:
        """Read the command until it is over, and report what it said.

        The output of the command is read in pieces of a fixed size, and
        **every byte of it is the output**: the directory the shell stands in
        arrives on a channel of its own (:func:`_taken_report`), and never at
        the end of this stream.  A line of the output may end in the middle
        of a piece, and nothing is taken out of the order it arrived in.  A
        line that the command writes over itself -- the percentage of a
        progress bar, which comes back to the start of its row with a
        carriage return -- is read as the row it ended on, not as one line
        per version of it; the split is :func:`rows`, and it is the whole of
        what this method knows about a carriage return.

        Args:
            process: The command that was started.
            started: The clock the command was started on.
            on_line: What to call with every line of the output.
            on_done: What to call when the command is over.
            report: The reader's end of the channel the shell reports the
                directory on, and ``None`` for a line no shell of ours stands
                between the process and the caller -- an escalated line
                reports no directory, and the shell keeps the one it had.
            on_partial: What to call with the line that is not ended yet,
                every time it grows -- and with an empty string when it is
                ended, or when the command is over.
        """
        #: The line that was read, and not ended yet.
        partial = ""

        def feed(text: str) -> None:
            """Hand every line the piece completes to the caller."""
            nonlocal partial
            completed, partial = rows(text, partial)
            for line in completed:
                on_line(line)

        try:
            while True:
                chunk = process.stdout.read(READ_SIZE)
                if not chunk:
                    break
                feed(chunk.decode("utf-8", errors="replace"))
                if on_partial is not None:
                    on_partial(partial)
        except (OSError, ValueError) as error:  # pragma: no cover - a closed pipe
            logger.warning("The output of the command was not read: %s", error)
        finally:
            if process.stdout is not None:
                process.stdout.close()

        # The command closed its output, so nothing of it will read a line
        # ever again: the pipe is closed before the process is waited for, so
        # a program that waits on an input that will never come is given the
        # end of the file instead of being left waiting on a pipe of ours.
        self._close_the_input(process)

        exit_code = process.wait()

        with self._lock:
            interrupted = self._interrupted
            self._process = None

        if interrupted:
            self._kill_the_group(process)

        # The report is complete the moment the shell is over: it wrote the
        # directory before it exited, and it wrote it on a channel of its own.
        directory = _taken_report(report) if report is not None else ""

        if partial:
            # The command ended without a line break, so the line it was
            # writing is a line: what was read is the output it printed.
            on_line(partial)
        if on_partial is not None:
            # Nothing is open any more: no line of this command is waiting
            # for an answer.
            on_partial("")

        on_done(
            exit_code,
            directory,
            (time.monotonic() - started) * 1000.0,
            interrupted,
        )

    @staticmethod
    def _close_the_input(process: subprocess.Popen) -> None:
        """Close the pipe the command was given, and let it go.

        A command that ended leaves the pipe broken, and a command that is
        killed leaves it open: either way nothing reads it again, and a pipe
        of ours that stayed open would outlive the command it was made for.

        Args:
            process: The command whose input is closed.
        """
        stream = process.stdin
        if stream is None:  # pragma: no cover - the pipe is the runner's
            return
        try:
            stream.close()
        except (OSError, ValueError):  # pragma: no cover - it is gone already
            pass

    @staticmethod
    def _kill_the_group(process: subprocess.Popen) -> None:
        """Take down what is left of an interrupted command.

        A command that was interrupted may have started a program of its
        own that did not take the interrupt.  The group is given a moment
        to end by itself, and then it is killed: the mode has one command
        at a time, and a leftover of the last one is a process nobody
        owns.

        Args:
            process: The command that was interrupted.
        """
        try:
            group = os.getpgid(process.pid)
        except ProcessLookupError:  # pragma: no cover - it is gone already
            return

        end = time.monotonic() + KILL_GRACE
        while time.monotonic() < end:
            if process.poll() is not None and not _group_alive(group):
                return
            time.sleep(0.05)

        try:
            os.killpg(group, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):  # pragma: no cover - a race
            pass


def _group_alive(group: int) -> bool:
    """Whether anything of a group of processes is still running.

    Args:
        group: The id of the group.

    Returns:
        True when a process of the group is still there.
    """
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # pragma: no cover - another user's process
        return True
    return True


__all__ = [
    "DEFAULT_SHELL",
    "PartialHandler",
    "READ_SIZE",
    "ShellRunner",
    "build_argv",
]
