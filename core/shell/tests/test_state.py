"""
The tests of the state of the shell - the transcript, the line and the words.

The state is the half of the shell that draws nothing: the lines of the
transcript, the line being typed, the history of that line and the
directory the commands run in.  What is proved here is that it carries
them and only them - there is no window in it, no width, and no scroll -
and that the one thing it asks of whatever draws it is a **request to
follow the end of the transcript**, taken once.
"""

import pytest

from ..state import (
    ENTER_WORD,
    EXIT_WORD,
    LINE_COMMAND,
    LINE_NOTE,
    LINE_OUTPUT,
    MAX_OUTPUT_LINES,
    ShellState,
    _duration,
)


# ---------------------------------------------------------------------------
# The words
# ---------------------------------------------------------------------------


def test_the_words_of_the_shell_carry_the_backslash():
    """The way in and the way out are words of the console, not a character."""
    assert ENTER_WORD == "\\$"
    assert EXIT_WORD == "\\exit"


def test_the_word_that_gives_the_console_back_is_the_whole_line():
    """``\\exit`` is the line, trimmed and in any case; ``\\exiting`` is not."""
    state = ShellState()

    assert state.is_reserved("\\exit")
    assert state.is_reserved("  \\exit  ")
    assert state.is_reserved("\\EXIT")

    assert not state.is_reserved("\\exiting")
    assert not state.is_reserved("echo '\\exit'")
    assert not state.is_reserved("")


# ---------------------------------------------------------------------------
# The transcript
# ---------------------------------------------------------------------------


def test_a_command_is_written_before_its_output():
    """The line of the command is in the transcript before the command runs."""
    state = ShellState(cwd="/tmp")

    state.begin("ls")

    assert [line.kind for line in state.lines] == [LINE_COMMAND]
    assert state.lines[0].text == "ls"
    assert state.running, "the command that began does not hold the shell"
    assert state.cwd == "/tmp"


def test_a_second_command_is_separated_from_the_first():
    """The blank line between two commands is what makes them readable."""
    state = ShellState()

    state.begin("first")
    state.end(0)
    state.begin("second")

    assert [(line.kind, line.text) for line in state.lines] == [
        (LINE_COMMAND, "first"),
        (LINE_OUTPUT, ""),
        (LINE_COMMAND, "second"),
    ]


def test_the_output_of_a_command_is_kept_in_order():
    state = ShellState()
    state.begin("echo one; echo two")

    state.output("one")
    state.output("two")

    assert [line.text for line in state.lines if line.kind == LINE_OUTPUT] == [
        "one",
        "two",
    ]


def test_the_output_of_a_command_is_cut_at_the_limit():
    """A command nobody reads on a screen does not make the pane unscrollable."""
    state = ShellState()
    state.begin("yes")

    for index in range(MAX_OUTPUT_LINES):
        state.output(f"line {index}")
    state.output("one line too many")

    assert state.lines_left_out == 1
    assert len(state.lines) == MAX_OUTPUT_LINES + 1
    assert state.lines[-1].kind == LINE_NOTE
    assert "left out" in state.lines[-1].text
    assert "one line too many" not in [line.text for line in state.lines]


def test_a_command_that_ended_well_says_nothing():
    """A line under every command is a line nobody reads."""
    state = ShellState()
    state.begin("true")

    state.end(0)

    assert not state.running
    assert all(line.kind != LINE_NOTE for line in state.lines)


def test_a_command_that_did_not_end_well_says_what_it_returned():
    state = ShellState()
    state.begin("false")

    state.end(7, duration_ms=1290.0)

    assert state.lines[-1].kind == LINE_NOTE
    assert state.lines[-1].text == "exit 7 · 1.3 s"


def test_a_command_that_was_stopped_says_so():
    state = ShellState()
    state.begin("sleep 30")

    state.end(130, duration_ms=900.0, interrupted=True)

    assert state.lines[-1].text == "the command was stopped"


def test_a_command_that_moved_the_shell_says_where_it_stands():
    """The next command runs in the new directory, and the operator sees it."""
    state = ShellState(cwd="/tmp")
    state.begin("cd /var")

    state.end(0, cwd="/var")

    assert state.cwd == "/var"
    assert state.lines[-1].text == "now in /var"


def test_a_command_that_stands_still_says_nothing_about_the_directory():
    state = ShellState(cwd="/tmp")
    state.begin("ls")

    state.end(0, cwd="/tmp")

    assert [line.kind for line in state.lines] == [LINE_COMMAND]


def test_a_command_that_could_not_be_started_is_a_note():
    state = ShellState()
    state.begin("ls")

    state.failed("the command was not started - is the shell on this machine?")

    assert not state.running
    assert "not started" in state.problem
    assert state.lines[-1].kind == LINE_NOTE


def test_the_transcript_is_emptied_and_the_directory_is_kept():
    state = ShellState(cwd="/tmp")
    state.begin("ls")
    state.output("a file")
    state.end(0, cwd="/var")

    state.clear()

    assert state.lines == []
    assert state.cwd == "/var"


# ---------------------------------------------------------------------------
# The window: a request, and not a scroll
# ---------------------------------------------------------------------------


def test_a_new_state_asks_for_the_end_of_the_transcript():
    assert ShellState().take_follow_request() is True


def test_the_request_is_taken_once():
    """A pane that followed the end on every frame would undo a PgUp."""
    state = ShellState()
    state.take_follow_request()

    assert state.take_follow_request() is False


def test_a_command_asks_the_transcript_to_follow_its_output():
    state = ShellState()
    state.take_follow_request()

    state.begin("ls")

    assert state.take_follow_request() is True


def test_a_transcript_that_is_emptied_is_read_from_its_end():
    state = ShellState()
    state.take_follow_request()

    state.clear()

    assert state.take_follow_request() is True


# ---------------------------------------------------------------------------
# The line being typed
# ---------------------------------------------------------------------------


def test_the_text_goes_in_at_the_cursor():
    state = ShellState()
    state.insert("ac")
    state.move("LEFT")

    state.insert("b")

    assert state.input_buffer == "abc"
    assert state.cursor_pos == 2


def test_the_keys_of_the_line_edit_it():
    state = ShellState()
    state.insert("ls")

    state.backspace()
    assert state.input_buffer == "l"

    state.move("HOME")
    assert state.cursor_pos == 0

    state.delete()
    assert state.input_buffer == ""

    state.insert("abc")
    state.move("HOME")
    state.move("RIGHT")
    state.insert("X")
    assert state.input_buffer == "aXbc"

    state.delete()
    assert state.input_buffer == "aXc"

    state.move("END")
    assert state.cursor_pos == 3


def test_the_line_is_taken_without_its_line_break():
    state = ShellState()
    state.insert("ls -la\n")

    line = state.take_the_line()

    assert line == "ls -la"
    assert state.input_buffer == ""
    assert state.cursor_pos == 0


def test_the_history_of_the_shell_is_its_own():
    state = ShellState()
    state.remember("first")
    state.remember("second")
    state.insert("a line being typed")

    state.history_up()
    assert state.input_buffer == "second"
    state.history_up()
    assert state.input_buffer == "first"
    state.history_up()
    assert state.input_buffer == "first", "the history wrapped around"

    state.history_down()
    assert state.input_buffer == "second"
    state.history_down()
    assert state.input_buffer == "a line being typed", (
        "the line that was being typed was lost"
    )
    assert state.history_index == -1


def test_a_line_of_spaces_is_not_remembered():
    state = ShellState()

    state.remember("   ")

    assert state.history == []
    assert state.history_index == -1


# ---------------------------------------------------------------------------
# The duration, the way every interface says it
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "milliseconds, expected",
    [
        (0.0, "0 ms"),
        (999.0, "999 ms"),
        (1290.0, "1.3 s"),
        (59999.0, "60.0 s"),
        (90000.0, "1 m 30 s"),
    ],
)
def test_a_duration_is_written_the_way_the_transcript_writes_it(milliseconds, expected):
    assert _duration(milliseconds) == expected
