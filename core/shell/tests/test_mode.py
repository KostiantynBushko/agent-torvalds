"""
The tests of the shell itself - the switch, the line and the command.

The shell is a library of the core: the tests here give it a runner of
their own and no console at all.  A line becomes a command, the word that
gives the console back is the word and nothing else, and the keys of the
line edit the line -- while the window over the transcript, the page the
page keys move and everything that is drawn are left to the interface
that carries the shell.

What is proved here:

* ``\\$`` opens the shell and ``\\exit`` closes it, as the **whole line**;
* a line that merely carries the word is a line the shell runs;
* a command goes to the runner with the directory of the shell, and its
  end comes back into the transcript;
* a second line waits for the first one, and says so;
* the keys of the line are the shell's, and the page keys are not.

One test is the chain end to end, and it runs a real ``bash``: a command
that asks a question gets no input, and the transcript says why it stopped.
Every other test here gives the shell a runner that starts no process.
"""

import time

from ..mode import ShellMode
from ..runner import ShellRunner
from ..state import (
    ENTER_WORD,
    EXIT_WORD,
    LINE_ANSWER,
    LINE_COMMAND,
    LINE_NOTE,
    LINE_OUTPUT,
    UNANSWERED_QUESTION,
)

#: The seconds a test waits for a command of a real ``bash`` to be over.
PATIENCE = 15.0


class RecordingRunner:
    """A runner that records the lines and starts no process.

    Args:
        started: What :meth:`run` answers -- False is a command that could
            not be started at all.
        interrupt: What :meth:`interrupt` answers -- True is a command that
            was running and was stopped.
        accepts_answer: What :meth:`answer` answers -- False is a command
            whose input is closed, and which takes no line any more.
    """

    def __init__(
        self,
        started: bool = True,
        interrupt: bool = False,
        accepts_answer: bool = True,
    ) -> None:
        self.started = started
        self.will_interrupt = interrupt
        self.accepts_answer = accepts_answer
        self.lines = []
        self.directories = []
        self.argvs = []
        self.answers = []
        self.interrupts = 0
        self.closed = False
        self._on_done = None
        self._on_line = None
        self._on_partial = None

    def run(self, command, cwd, on_line, on_done, argv=None, on_partial=None):
        self.lines.append(command)
        self.directories.append(cwd)
        self.argvs.append(argv)
        self._on_done = on_done
        self._on_line = on_line
        self._on_partial = on_partial
        return self.started

    def writes(self, text, ended=False):
        """The command writes a line: the open one, or one that is ended."""
        if ended:
            self._on_partial("")
            self._on_line(text)
            return
        self._on_partial(text)

    def finish(self, exit_code=0, cwd="", duration_ms=0.0, interrupted=False):
        """The command is over, the way the real runner reports it."""
        self._on_done(exit_code, cwd, duration_ms, interrupted)

    def answer(self, text):
        self.answers.append(text)
        return self.accepts_answer

    def interrupt(self):
        self.interrupts += 1
        return self.will_interrupt

    def close(self):
        self.closed = True


def a_shell(start_dir: str = "/tmp", **runner) -> ShellMode:
    """A shell whose lines go to a runner that starts no process."""
    return ShellMode(start_dir=start_dir, runner=RecordingRunner(**runner))


def the_lines(shell: ShellMode, kind: str = "") -> list:
    """The text of the lines of the transcript, of one kind or of all."""
    return [line.text for line in shell.state.lines if not kind or line.kind == kind]


# ---------------------------------------------------------------------------
# The switch
# ---------------------------------------------------------------------------


def test_the_word_opens_the_shell():
    shell = a_shell()
    shell.state.insert("a line the operator was writing")

    shell.enter()

    assert shell.active
    assert shell.state.input_buffer == "", (
        "the line of the console came into the shell: the word that opened "
        "it would begin the first command"
    )
    assert shell.state.take_follow_request(), (
        "the shell was entered and nothing asked for the end of the transcript"
    )


def test_the_word_gives_the_console_back():
    shell = a_shell()
    shell.enter()
    shell.state.insert(EXIT_WORD)

    taken = shell.submit_typed_line()

    assert taken, "the word was refused"
    assert not shell.active, "the console did not come back"
    assert shell.state.input_buffer == ""
    assert shell.runner.lines == [], "the word was given to the shell to run"


def test_the_word_is_the_whole_line_once_trimmed():
    shell = a_shell()
    shell.enter()
    shell.state.insert("  " + EXIT_WORD + "  ")

    shell.submit_typed_line()

    assert not shell.active, "the trimmed word was not the way out"


def test_a_line_that_begins_with_the_word_runs():
    """``\\exiting`` is not the word: it is a command."""
    shell = a_shell()
    shell.enter()

    taken = shell.submit(EXIT_WORD + "ing")

    assert taken
    assert shell.active, "a line that merely begins with the word left the shell"
    assert shell.runner.lines == [EXIT_WORD + "ing"]


def test_a_line_that_carries_the_word_runs():
    """``echo '\\exit'`` is a line the shell runs (R6)."""
    shell = a_shell()
    shell.enter()

    shell.submit("echo '" + EXIT_WORD + "'")

    assert shell.active, "the shell was left by a line it ran"
    assert shell.runner.lines == ["echo '" + EXIT_WORD + "'"], (
        "the word was caught inside the line"
    )
    assert the_lines(shell, LINE_COMMAND) == ["echo '" + EXIT_WORD + "'"]


def test_the_word_of_the_console_is_not_a_command_of_the_shell():
    """The shell is entered by the console, and it knows the word only as a way out."""
    assert ENTER_WORD == "\\$"
    shell = a_shell()
    shell.enter()

    shell.submit(ENTER_WORD)

    assert shell.runner.lines == [ENTER_WORD], (
        "the word that enters the shell was taken inside it"
    )


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def test_the_line_goes_to_the_runner_with_the_directory_of_the_shell():
    shell = a_shell(start_dir="/tmp")
    shell.enter()

    taken = shell.submit("ls -la")

    assert taken
    assert shell.runner.lines == ["ls -la"]
    assert shell.runner.directories == ["/tmp"]
    assert shell.state.running, "the shell does not know a command runs"
    assert the_lines(shell, LINE_COMMAND) == ["ls -la"]


def test_the_end_of_a_command_goes_into_the_transcript():
    shell = a_shell(start_dir="/tmp")
    shell.enter()
    shell.submit("cd /var")

    shell.runner.finish(exit_code=0, cwd="/var", duration_ms=5.0)

    assert not shell.state.running
    assert shell.state.cwd == "/var"
    assert the_lines(shell, LINE_NOTE) == ["now in /var"]


def test_an_empty_line_is_not_a_command():
    shell = a_shell()
    shell.enter()

    assert shell.submit("") is False
    assert shell.submit("   ") is False
    assert shell.runner.lines == []


def test_a_second_line_waits_for_the_first_one():
    shell = a_shell()
    shell.enter()
    shell.submit("sleep 30")

    refused = shell.submit("echo second")
    typed_refused = shell.submit_typed_line()

    assert refused is False, "a second command was started"
    assert typed_refused is False
    assert shell.runner.lines == ["sleep 30"]
    why = "a command still runs - Ctrl+C stops it"
    assert the_lines(shell, LINE_NOTE).count(why) == 2, (
        "the operator was not told why his line did not run, both times"
    )


def test_a_line_that_is_refused_stays_in_the_bar():
    """A line that was taken and refused would have to be typed again."""
    shell = a_shell()
    shell.enter()
    shell.submit("sleep 30")
    shell.state.insert("echo second")

    shell.submit_typed_line()

    assert shell.state.input_buffer == "echo second", (
        "the line the operator typed was lost when it was refused"
    )


def test_a_command_that_was_not_started_says_so():
    shell = a_shell(started=False)
    shell.enter()

    shell.submit("ls")

    assert not shell.state.running
    assert "not started" in shell.state.problem
    assert any("not started" in note for note in the_lines(shell, LINE_NOTE))


def test_the_interrupt_stops_the_command_that_runs():
    shell = a_shell(interrupt=True)
    shell.enter()
    shell.submit("sleep 30")

    assert shell.handle_key("CTRL_C") is True
    assert shell.runner.interrupts == 1


def test_the_interrupt_clears_the_line_when_nothing_runs():
    shell = a_shell(interrupt=False)
    shell.enter()
    shell.state.insert("echo half a line")

    assert shell.interrupt() is True
    assert shell.state.input_buffer == ""
    assert shell.interrupt() is False, "an empty shell swallowed the key"


def test_the_close_lets_go_of_what_still_runs():
    shell = a_shell()

    shell.close()

    assert shell.runner.closed


# ---------------------------------------------------------------------------
# The keys
# ---------------------------------------------------------------------------


def test_a_character_goes_into_the_line():
    shell = a_shell()
    shell.enter()

    shell.handle_key("l")
    shell.handle_key("s")

    assert shell.state.input_buffer == "ls"


def test_the_enter_runs_the_line():
    shell = a_shell()
    shell.enter()
    for character in "echo KEYED":
        shell.handle_key(character)

    assert shell.handle_key("ENTER") is True

    assert shell.state.input_buffer == "", "the line stayed in the bar after it ran"
    assert shell.runner.lines == ["echo KEYED"]


def test_the_history_is_walked_with_the_arrows():
    shell = a_shell()
    shell.enter()
    shell.submit("first")
    shell.runner.finish()
    shell.submit("second")
    shell.runner.finish()

    shell.handle_key("UP")
    assert shell.state.input_buffer == "second"
    shell.handle_key("UP")
    assert shell.state.input_buffer == "first"
    shell.handle_key("DOWN")
    assert shell.state.input_buffer == "second"


def test_the_keys_of_the_line_are_the_shells():
    shell = a_shell()
    shell.enter()
    shell.state.insert("abc")

    assert shell.handle_key("BACKSPACE") is True
    assert shell.state.input_buffer == "ab"

    assert shell.handle_key("LEFT") is True
    assert shell.state.cursor_pos == 1

    assert shell.handle_key("HOME") is True
    assert shell.state.cursor_pos == 0

    assert shell.handle_key("END") is True
    assert shell.state.cursor_pos == 2

    assert shell.handle_key("HOME") is True
    assert shell.handle_key("DELETE") is True
    assert shell.state.input_buffer == "b"


def test_an_alt_chord_is_a_character():
    shell = a_shell()
    shell.enter()

    assert shell.handle_key("ALT_SPACE") is True
    assert shell.handle_key("ALT_x") is True

    assert shell.state.input_buffer == " x"


def test_ctrl_d_does_not_leave_the_shell():
    shell = a_shell()
    shell.enter()

    assert shell.handle_key("CTRL_D") is True

    assert shell.active, "Ctrl+D left the shell: the way out is a word, not a key"
    assert any("Ctrl+D" in note for note in the_lines(shell, LINE_NOTE))


def test_a_key_that_is_not_the_shells_is_left_to_the_caller():
    shell = a_shell()
    shell.enter()

    assert shell.handle_key("F1") is False
    assert shell.handle_key("CTRL_T") is False, "a chord of the console was eaten"


def test_the_page_keys_are_not_the_shells():
    """The window over the transcript belongs to whatever draws it."""
    shell = a_shell()
    shell.enter()

    assert shell.handle_key("PGUP") is False
    assert shell.handle_key("PGDN") is False


def test_a_paste_is_text_and_not_a_key():
    """The interface hands the text over cleaned; the shell only puts it in."""
    shell = a_shell()
    shell.enter()
    shell.state.insert("echo ")

    shell.insert_text("one two")

    assert shell.state.input_buffer == "echo one two"
    assert shell.state.input_buffer.endswith("two")


# ---------------------------------------------------------------------------
# The switch again: the shell is left with the line empty
# ---------------------------------------------------------------------------


def test_the_line_and_the_history_are_forgotten_when_the_shell_is_left():
    shell = a_shell()
    shell.enter()
    shell.submit("ls")
    shell.runner.finish()
    shell.handle_key("UP")
    assert shell.state.input_buffer == "ls"

    shell.leave()

    assert shell.state.input_buffer == ""
    assert shell.state.history_index == -1
    assert shell.state.history == ["ls"], "the history of the shell was thrown away"


# ---------------------------------------------------------------------------
# The line of sudo (#177 - the privilege route)
# ---------------------------------------------------------------------------


def a_pkexec_of_the_shape(tmp_path):
    """A ``pkexec`` that has the two flags and starts nothing."""
    path = tmp_path / "pkexec"
    path.write_text(
        "#!/bin/sh\n"
        "echo 'pkexec --disable-internal-agent [--keep-cwd] "
        "[--user username] [PROGRAM]'\n"
    )
    path.chmod(0o755)
    return str(path)


def test_a_sudo_line_reaches_the_runner_as_a_program(tmp_path, monkeypatch):
    """The line is not given to the runner as a line; it is given as a program."""
    monkeypatch.setattr(
        "core.shell.privilege.find_pkexec",
        lambda: a_pkexec_of_the_shape(tmp_path),
    )
    shell = a_shell()

    assert shell.submit("sudo id -u")

    plan_argv = shell.runner.argvs[0]
    assert plan_argv is not None, "the elevated line was run as a shell line"
    assert plan_argv[0].endswith("pkexec")
    assert plan_argv[-2:] == ("id", "-u")
    assert "--disable-internal-agent" in plan_argv
    assert "--keep-cwd" in plan_argv
    # The line as typed is in the transcript, and so is what will run.
    assert the_lines(shell, LINE_COMMAND) == ["sudo id -u"]
    assert "polkit · root · id -u" in the_lines(shell, LINE_NOTE)


def test_a_plain_line_reaches_the_runner_without_a_program(tmp_path):
    shell = a_shell()

    assert shell.submit("ls -la")

    assert shell.runner.argvs == [None], "a plain line was given an argv"


def test_a_refused_line_is_neither_run_nor_faked():
    """``sudo`` with a pipe is not run plain: the reason is the answer."""
    shell = a_shell()

    assert shell.submit("sudo dmesg | tail")

    assert shell.runner.lines == [], "a refused line was run"
    notes = the_lines(shell, LINE_NOTE)
    assert any("pipeline" in note for note in notes), notes
    assert shell.state.running is False


def test_a_refused_line_says_why_and_keeps_the_shell_alive():
    shell = a_shell()
    shell.enter()

    shell.submit("sudo -E make install")

    assert any("-E" in note for note in the_lines(shell, LINE_NOTE))
    assert shell.active is True


def test_polkit_refusing_the_command_is_explained(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "core.shell.privilege.find_pkexec",
        lambda: a_pkexec_of_the_shape(tmp_path),
    )
    shell = a_shell()

    assert shell.submit("sudo id -u")
    shell.runner.finish(exit_code=126)

    assert any("polkit did not authorise" in note for note in the_lines(shell, LINE_NOTE))


def test_a_program_pkexec_could_not_run_is_explained(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "core.shell.privilege.find_pkexec",
        lambda: a_pkexec_of_the_shape(tmp_path),
    )
    shell = a_shell()

    assert shell.submit("sudo no-such-program")
    shell.runner.finish(exit_code=127)

    assert any("was not found" in note for note in the_lines(shell, LINE_NOTE))


def test_a_plain_command_is_not_explained_with_pkexec_codes():
    """Exit 127 of a plain line is a missing program of the shell's own."""
    shell = a_shell()

    assert shell.submit("no-such-program")
    shell.runner.finish(exit_code=127)

    assert not any("pkexec" in note for note in the_lines(shell, LINE_NOTE))


def test_the_end_of_an_elevated_line_is_written_even_having_ended_well(
    tmp_path, monkeypatch
):
    """The window of polkit is not in the transcript: its outcome is."""
    monkeypatch.setattr(
        "core.shell.privilege.find_pkexec",
        lambda: a_pkexec_of_the_shape(tmp_path),
    )
    shell = a_shell()

    assert shell.submit("sudo id -u")
    shell.runner.finish(exit_code=0, duration_ms=1200.0)

    notes = the_lines(shell, LINE_NOTE)
    assert any(note.startswith("root · exit 0") for note in notes), notes


def test_a_plain_line_that_ended_well_says_nothing_about_its_end():
    shell = a_shell()

    assert shell.submit("true")
    shell.runner.finish(exit_code=0, duration_ms=1200.0)

    assert not any("exit 0" in note for note in the_lines(shell, LINE_NOTE))


def test_the_end_of_an_elevated_line_leaves_no_plan_behind(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "core.shell.privilege.find_pkexec",
        lambda: a_pkexec_of_the_shape(tmp_path),
    )
    shell = a_shell()

    shell.submit("sudo id -u")
    shell.runner.finish(exit_code=0)

    assert shell._privilege is None


# ---------------------------------------------------------------------------
# The chain, with a real shell
# ---------------------------------------------------------------------------


def wait_for_the_end(shell: ShellMode, seconds: float = PATIENCE) -> None:
    """Wait for the command that runs to be over, and fail when it is not."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not shell.state.running:
            return
        time.sleep(0.01)
    raise AssertionError("the command of the shell did not end")


def wait_for_the_question(shell: ShellMode) -> None:
    """Wait for the command that runs to stop on the question it asked."""
    end = time.monotonic() + PATIENCE
    while time.monotonic() < end:
        if shell.state.awaiting_answer:
            return
        time.sleep(0.01)
    raise AssertionError(
        f"the question was not seen: pending={shell.state.pending!r}"
    )


def test_the_chain_end_to_end_a_command_that_asks_is_answered():
    """The shape of ``apt``: a prompt, the operator's line, and what it read.

    The prompt is written with ``printf`` and not with ``read -p``: bash
    writes the prompt of its own ``read`` only when the input is a terminal,
    and the input of a command of the shell is a pipe.
    """
    shell = ShellMode(start_dir="/tmp", runner=ShellRunner())
    try:
        shell.submit("printf 'Continue? [Y/n] '; read -r answer; "
                     "printf 'answer=%s\\n' \"$answer\"")

        wait_for_the_question(shell)
        assert shell.state.pending == "Continue? [Y/n] ", (
            "the question the command stopped on is not the open line"
        )

        shell.state.insert("y")
        assert shell.submit_typed_line() is True, "the answer of the operator was refused"

        wait_for_the_end(shell)
    finally:
        shell.close()

    assert the_lines(shell, LINE_ANSWER) == ["y"], "the answer is not in the transcript"
    assert any(
        "answer=y" in text for text in the_lines(shell, LINE_OUTPUT)
    ), "the command did not read the line the operator wrote"
    assert all(
        text != UNANSWERED_QUESTION for text in the_lines(shell, LINE_NOTE)
    ), "a command that was answered was explained as one that was not"


def test_a_command_that_closed_its_own_input_is_explained():
    """The pipe can be closed by the command itself, and the question reopens."""
    shell = ShellMode(start_dir="/tmp", runner=ShellRunner())
    try:
        shell.submit("exec 0<&-; printf 'Continue? [Y/n] '; read -r answer")
        wait_for_the_end(shell)
    finally:
        shell.close()

    notes = the_lines(shell, LINE_NOTE)
    assert any(note == UNANSWERED_QUESTION for note in notes), notes
    assert any(note.startswith("exit ") for note in notes), notes


# ---------------------------------------------------------------------------
# The answer to a command that waits
# ---------------------------------------------------------------------------


def test_a_line_given_to_a_command_that_waits_is_its_answer(tmp_path, monkeypatch):
    """The tool asked, and the line on the screen is what it asked for.

    The line is a ``sudo`` one, because the command that waits is the one
    polkit runs as root.  Whether **this machine** can elevate a line is not
    the question here: a runner with no ``pkexec`` refuses the line before
    anything runs, no question is ever asked, and the answer of the operator
    is left to be run as a command of its own -- which is what the CI runner
    did with this test.  The shell is given a ``pkexec`` of the shape, so
    that the test proves the answer of a command that waits, and not the
    polkit of the machine it runs on.
    """
    monkeypatch.setattr(
        "core.shell.privilege.find_pkexec",
        lambda: a_pkexec_of_the_shape(tmp_path),
    )
    shell = a_shell()
    shell.enter()
    shell.submit("sudo apt remove jq")
    shell.state.open_line("Do you want to continue? [Y/n] ")
    shell.state.insert("y")

    assert shell.submit_typed_line() is True, "the answer of the operator was refused"

    assert shell.runner.answers == ["y"], "the answer did not reach the command"
    assert shell.runner.lines == ["sudo apt remove jq"], (
        "the answer was run as a command of its own"
    )
    assert the_lines(shell, LINE_ANSWER) == ["y"], "the answer is not in the transcript"
    assert shell.state.input_buffer == "", "the answer is still in the line"


def test_a_line_given_to_a_command_that_asked_nothing_is_still_refused():
    """Only a command that asked is given a line; the rest keeps the rule."""
    shell = a_shell()
    shell.enter()
    shell.submit("sleep 30")
    shell.state.insert("rm -rf /tmp/junk")

    assert shell.submit_typed_line() is False

    assert shell.runner.answers == [], "a command that asked nothing was answered"
    assert shell.state.input_buffer == "rm -rf /tmp/junk", (
        "a refused line was taken from the operator"
    )
    assert any("still runs" in note for note in the_lines(shell, LINE_NOTE))


def test_the_answer_is_not_given_twice():
    """The question stays on the screen until the tool writes past it."""
    shell = a_shell()
    shell.submit("apt remove jq")
    shell.state.open_line("Do you want to continue? [Y/n] ")
    shell.state.insert("y")
    shell.submit_typed_line()

    shell.state.insert("n")
    assert shell.submit_typed_line() is False, "the line was taken as the answer again"

    assert shell.runner.answers == ["y"]


def test_an_answer_the_command_did_not_take_is_a_note():
    """A command that closed its input takes no line, and the shell says so."""
    shell = a_shell(accepts_answer=False)
    shell.submit("apt remove jq")
    shell.state.open_line("Do you want to continue? [Y/n] ")
    shell.state.insert("y")

    assert shell.submit_typed_line() is False

    assert any(
        "did not reach" in note for note in the_lines(shell, LINE_NOTE)
    ), the_lines(shell, LINE_NOTE)
    assert the_lines(shell, LINE_ANSWER) == [], (
        "an answer that never reached the command is in the transcript as one that did"
    )


def test_an_empty_line_is_the_default_the_question_offers():
    """The line break is the answer when the tool's prompt carries a default."""
    shell = a_shell()
    shell.submit("apt remove jq")
    shell.state.open_line("Do you want to continue? [Y/n] ")

    assert shell.submit_typed_line() is True, "the empty answer was not taken"

    assert shell.runner.answers == [""], "the default of the tool was filled in here"
    assert the_lines(shell, LINE_ANSWER) == [""]


def test_the_word_that_gives_the_console_back_is_not_an_answer():
    """A question that waits does not swallow the way out of the shell."""
    shell = a_shell()
    shell.enter()
    shell.submit("apt remove jq")
    shell.state.open_line("Do you want to continue? [Y/n] ")
    shell.state.insert(EXIT_WORD)

    assert shell.submit_typed_line() is True

    assert shell.active is False, "the word was read as an answer to the tool"
    assert shell.runner.answers == []
