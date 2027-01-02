"""
The tests of the runner of the shell - the process behind a line.

The runner is not the toolkit's ``execute_shell_command``, and the tests
hold it to the shape of the operator's route: the output arrives while the
command runs, the error stream stands where it was written, the directory
the shell ended in comes back with the exit code, one command runs at a
time, and ``Ctrl+C`` reaches the command and everything it started.

The tests run a real ``bash``: what they check is the way a process is
read, and a process that is not read is not read at all.
"""

import os
import threading
import time

from ..runner import (
    DEFAULT_SHELL,
    STATUS,
    ShellRunner,
    build_argv,
    rows,
)

#: The seconds a test waits for a command to be over.
PATIENCE = 15.0


class Collected:
    """What a command said, and how it ended."""

    def __init__(self) -> None:
        self.lines = []
        self.pending = ""
        self.done = threading.Event()
        self.exit_code = None
        self.cwd = ""
        self.duration_ms = 0.0
        self.interrupted = False

    def on_line(self, text: str) -> None:
        self.lines.append(text)

    def on_partial(self, text: str) -> None:
        self.pending = text

    def on_done(self, exit_code, cwd, duration_ms, interrupted) -> None:
        self.exit_code = exit_code
        self.cwd = cwd
        self.duration_ms = duration_ms
        self.interrupted = interrupted
        self.done.set()


def run(runner: ShellRunner, command: str, cwd: str = ".") -> Collected:
    """Run a line and wait for it to be over."""
    collected = Collected()
    started = runner.run(
        command, cwd, collected.on_line, collected.on_done,
        on_partial=collected.on_partial,
    )
    assert started, f"the command was not started: {command}"
    assert collected.done.wait(PATIENCE), f"the command never ended: {command}"
    return collected


def wait_until_busy(runner: ShellRunner) -> None:
    """Wait for the command that was given to be running."""
    end = time.monotonic() + PATIENCE
    while not runner.busy and time.monotonic() < end:
        time.sleep(0.01)
    assert runner.busy, "the command never started"


# ---------------------------------------------------------------------------
# The argument vector
# ---------------------------------------------------------------------------


def test_the_vector_runs_the_line_and_asks_where_it_ended():
    argv = build_argv("ls -la", report=9)

    assert argv[0] == DEFAULT_SHELL
    assert argv[1] == "-c"
    assert argv[2].startswith("ls -la\n")
    assert ">&9" in argv[2] and "$PWD" in argv[2]


def test_a_line_that_reports_nothing_is_the_line_and_nothing_else():
    """Without a channel there is no report: the line is all the shell is given."""
    assert build_argv("ls -la") == [DEFAULT_SHELL, "-c", "ls -la"]


def test_the_shell_of_the_line_can_be_chosen():
    assert build_argv("ls", shell="/bin/sh")[0] == "/bin/sh"


def test_the_vector_keeps_the_code_of_the_line_across_the_report():
    """The report is a command of the shell, and a shell answers for the last one."""
    program = build_argv("false", report=9)[2]

    assert program.index(STATUS) < program.index("$PWD")
    assert program.rstrip().endswith(f"exit ${STATUS}")


# ---------------------------------------------------------------------------
# The output
# ---------------------------------------------------------------------------


def test_the_output_arrives_and_the_exit_code_comes_with_it():
    collected = run(ShellRunner(), "echo one; echo two")

    assert collected.lines == ["one", "two"]
    assert collected.exit_code == 0
    assert collected.interrupted is False


def test_the_output_arrives_while_the_command_runs():
    """A library that answered when the command was over would freeze the screen."""
    runner = ShellRunner()
    collected = Collected()

    assert runner.run(
        "printf 'first\\n'; sleep 1; printf 'second\\n'",
        ".",
        collected.on_line,
        collected.on_done,
    )

    end = time.monotonic() + PATIENCE
    while "first" not in collected.lines and time.monotonic() < end:
        time.sleep(0.01)

    assert "first" in collected.lines, "nothing arrived before the command was over"
    assert not collected.done.is_set(), "the command was over before its second line"

    assert collected.done.wait(PATIENCE)


def test_the_error_stream_stands_where_it_was_written():
    collected = run(ShellRunner(), "echo first; echo second >&2; echo third")

    assert collected.lines == ["first", "second", "third"], (
        "the error stream was collected at the end instead of where it was written"
    )


def test_the_last_line_without_a_line_break_is_reported():
    collected = run(ShellRunner(), "printf tail")

    assert collected.lines == ["tail"], "the line the command did not end was lost"


def test_a_command_that_prints_nothing_prints_nothing():
    collected = run(ShellRunner(), "true")

    assert collected.lines == []
    assert collected.exit_code == 0


def test_the_code_of_a_line_that_failed_comes_back():
    """The report used to answer for the code, and every line ended well."""
    collected = run(ShellRunner(), "false")

    assert collected.exit_code == 1


def test_the_code_is_the_code_of_the_line_and_the_directory_still_comes_back():
    collected = run(ShellRunner(), 'cd /tmp && sh -c "exit 7"')

    assert collected.exit_code == 7
    assert collected.cwd == os.path.realpath("/tmp")


def test_a_line_that_leaves_the_shell_keeps_its_own_code():
    """``exit 3`` ends the shell before the report, and the code is still its own."""
    collected = run(ShellRunner(), "exit 3")

    assert collected.exit_code == 3
    assert collected.cwd == "", "a shell that is gone reports no directory"


# ---------------------------------------------------------------------------
# The directory
# ---------------------------------------------------------------------------


def test_the_directory_the_shell_ended_in_comes_back():
    """A ``cd`` on one line is in force on the next one."""
    collected = run(ShellRunner(), "cd /tmp")

    assert collected.cwd == os.path.realpath("/tmp")


def test_the_directory_that_was_given_is_where_the_command_ran():
    collected = run(ShellRunner(), "pwd", cwd="/tmp")

    assert collected.lines == [os.path.realpath("/tmp")]


def test_a_separator_byte_in_the_output_is_the_output():
    """#180: a command that printed the old separator lost all that came after it."""
    collected = run(ShellRunner(), "printf 'a\\n\\036b\\nc\\n'")

    assert collected.lines == ["a", "\x1eb", "c"], collected.lines
    assert collected.cwd == os.path.realpath("."), "the output was taken for a report"


def test_the_directory_comes_back_whole_when_its_name_carries_a_line_break(tmp_path):
    """The report is a channel of its own: no byte of the path can end it early."""
    directory = tmp_path / "a\nb"
    directory.mkdir()

    collected = run(ShellRunner(), f'cd "{directory}"')

    assert "\n" in collected.cwd, collected.cwd
    assert os.path.realpath(collected.cwd) == os.path.realpath(str(directory))


# ---------------------------------------------------------------------------
# The interrupt, and one command at a time
# ---------------------------------------------------------------------------


def test_a_command_that_runs_holds_the_runner():
    runner = ShellRunner()
    collected = Collected()
    try:
        assert runner.run("sleep 30", ".", collected.on_line, collected.on_done)
        wait_until_busy(runner)

        assert runner.run(
            "echo second", ".", collected.on_line, collected.on_done
        ) is False, "a second command was started while the first one ran"
    finally:
        runner.interrupt()
        collected.done.wait(PATIENCE)
        runner.close()


def test_the_interrupt_reaches_the_command():
    runner = ShellRunner()
    collected = Collected()
    try:
        assert runner.run("sleep 30", ".", collected.on_line, collected.on_done)
        wait_until_busy(runner)

        started = time.monotonic()
        assert runner.interrupt() is True, "the interrupt was not taken"

        assert collected.done.wait(5.0), "the command kept running after the interrupt"
        assert time.monotonic() - started < 5.0
        assert collected.interrupted is True, "the runner did not say it was stopped"
    finally:
        runner.close()


def test_an_interrupt_with_nothing_running_is_not_taken():
    assert ShellRunner().interrupt() is False


def test_a_shell_that_is_not_on_the_machine_starts_nothing():
    collected = Collected()

    started = ShellRunner(shell="/nonexistent/shell").run(
        "ls", ".", collected.on_line, collected.on_done
    )

    assert started is False


def test_the_runner_that_is_busy_is_not_free():
    runner = ShellRunner()
    collected = Collected()
    try:
        assert runner.busy is False
        assert runner.run("sleep 30", ".", collected.on_line, collected.on_done)
        assert runner.busy is True
    finally:
        runner.interrupt()
        collected.done.wait(PATIENCE)
        runner.close()


# ---------------------------------------------------------------------------
# The line that is a program, not a line a shell reads
# ---------------------------------------------------------------------------


def test_an_argv_line_is_run_as_it_is():
    """A line of the privilege route is a program: no shell of ours wraps it."""
    collected = Collected()

    assert ShellRunner().run(
        "id -u",
        ".",
        collected.on_line,
        collected.on_done,
        argv=["/bin/echo", "as-the-program"],
    )
    assert collected.done.wait(PATIENCE)

    assert collected.lines == ["as-the-program"]
    assert collected.exit_code == 0


def test_an_argv_line_reports_no_directory_of_its_own():
    """No shell stood between the line and the process to say where it ended."""
    collected = Collected()

    assert ShellRunner().run(
        "pwd", ".", collected.on_line, collected.on_done, argv=["/bin/pwd"]
    )
    assert collected.done.wait(PATIENCE)

    assert collected.cwd == "", "a directory nobody reported was reported"
    assert collected.exit_code == 0


def test_a_byte_of_an_argv_line_is_the_programs_own_byte():
    """With no shell of ours to report, no byte of the output is a report."""
    collected = Collected()

    assert ShellRunner().run(
        "printf",
        ".",
        collected.on_line,
        collected.on_done,
        argv=["/usr/bin/printf", "a\x1eb"],
    )
    assert collected.done.wait(PATIENCE)

    assert collected.lines == ["a\x1eb"]
    assert collected.cwd == ""


def test_an_argv_line_whose_program_is_missing_is_not_started():
    """The program is ``pkexec`` and it is there; when it is not, say so."""
    collected = Collected()

    started = ShellRunner().run(
        "nothing", ".", collected.on_line, collected.on_done, argv=["/nope"]
    )

    assert started is False
    assert not collected.done.is_set()


# ---------------------------------------------------------------------------
# The command that waits for an answer
# ---------------------------------------------------------------------------

#: A command that asks a question and stops on it, the way ``apt`` does: the
#: prompt has no line break, so the question is the line that is not ended.
ASKING = (
    "printf 'Continue? [Y/n] '; read -r answer; printf 'answer=%s\\n' \"$answer\""
)


def wait_until_asked(collected: Collected, question: str) -> None:
    """Wait for the command to stop on the line it is writing."""
    end = time.monotonic() + PATIENCE
    while time.monotonic() < end:
        if question in collected.pending:
            return
        time.sleep(0.01)
    raise AssertionError(
        f"the command never asked: pending={collected.pending!r}, lines={collected.lines!r}"
    )


def test_the_line_the_command_is_writing_is_handed_over_while_it_waits():
    """A question that waits is a line that is not ended, and it arrives."""
    runner = ShellRunner()
    collected = Collected()
    try:
        assert runner.run(
            ASKING, ".", collected.on_line, collected.on_done,
            on_partial=collected.on_partial,
        )
        wait_until_asked(collected, "Continue? [Y/n]")

        assert collected.pending == "Continue? [Y/n] "
        assert not collected.done.is_set(), (
            "the command was over before it was answered: its input is not the pipe"
        )
    finally:
        runner.interrupt()
        collected.done.wait(PATIENCE)
        runner.close()


def test_a_command_that_asks_is_given_the_answer_of_the_operator():
    """The answer written into the pipe is what the command reads."""
    runner = ShellRunner()
    collected = Collected()
    try:
        assert runner.run(
            ASKING, ".", collected.on_line, collected.on_done,
            on_partial=collected.on_partial,
        )
        wait_until_asked(collected, "Continue? [Y/n]")

        assert runner.answer("y") is True, "the answer did not reach the command"

        assert collected.done.wait(PATIENCE), "the command kept waiting after the answer"
        assert collected.lines == ["Continue? [Y/n] answer=y"], collected.lines
        assert collected.exit_code == 0
        assert collected.pending == "", "the transcript was left with an open line"
    finally:
        runner.close()


def test_an_answer_with_nothing_running_is_not_taken():
    assert ShellRunner().answer("y") is False


# ---------------------------------------------------------------------------
# The rows of the output
# ---------------------------------------------------------------------------


def test_a_line_ends_on_its_break():
    assert rows("one\ntwo\n", "") == (["one", "two"], "")


def test_a_line_that_is_not_ended_is_carried_to_the_next_piece():
    """The stream ends where it ends, and the line does not."""
    completed, partial = rows("one\ntw", "")

    assert completed == ["one"]
    assert partial == "tw"

    completed, partial = rows("o\n", partial)

    assert completed == ["two"]
    assert partial == ""


def test_a_return_rewrites_the_row_it_is_on():
    """A percentage written over itself is one line, and it is the last one."""
    completed, partial = rows("\r10%", "")
    assert (completed, partial) == ([], "10%")

    completed, partial = rows("\r55%", partial)
    assert (completed, partial) == ([], "55%")

    completed, partial = rows("\r100%\n", partial)

    assert completed == ["100%"], "the versions before the last one were kept"
    assert partial == ""


def test_a_return_inside_one_piece_rewrites_the_row_it_is_on():
    completed, partial = rows("Reading database 45%\rReading database 90%\n", "")

    assert completed == ["Reading database 90%"], completed
    assert partial == ""


def test_the_return_of_a_carriage_return_line_break_is_not_a_rewrite():
    """A terminal sends a line break as a return and a break: the row stands."""
    assert rows("one\r\n", "") == (["one"], "")


def test_a_return_does_not_keep_what_was_written_before_it():
    """The row of a progress bar starts again, and its start is the last return."""
    completed, partial = rows("Downloading ", "")

    completed, partial = rows("\r50%", partial)

    assert (completed, partial) == ([], "50%")


def test_the_answer_does_not_reach_a_command_that_is_over():
    runner = ShellRunner()
    run(runner, "true")
    try:
        assert runner.answer("y") is False, (
            "an answer was written into a command that had ended"
        )
    finally:
        runner.close()
