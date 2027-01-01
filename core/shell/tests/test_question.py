"""
The tests of the question a command asks, and the shell never answers.

The reading is what the transcript explains a stopped command with, so what
is proved here is that it reads the questions the tools of a shell actually
write -- ``[Y/n]``, ``(yes/no)``, ``remove ...?`` -- and that it stays silent
about a line that merely carries a question mark, about the error of a
command that failed for another reason, and about a question that is further
back than the window of the last lines.
"""

import pytest

from ..question import LINES_READ_BACK, asked_in, is_question


# ---------------------------------------------------------------------------
# The markers of a question
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "Do you want to continue? [Y/n] ",
        "Do you want to continue? [Y/n] Abort.",
        "Continue? [y/N]",
        "Replace the file? [Y/n]",
        "Are you sure you want to continue connecting (yes/no)? ",
        "Overwrite it? (y/n)",
        "Proceed? (Y/n)",
        "rm: remove write-protected regular file 'notes.txt'? ",
        "Are you sure?",
    ],
)
def test_a_question_is_read(line):
    assert is_question(line)


@pytest.mark.parametrize(
    "line",
    [
        "",
        "   ",
        "Abort.",
        "Reading package lists...",
        "0 upgraded, 0 newly installed, 1 to remove and 50 not upgraded.",
        "ls: cannot access 'x': No such file or directory",
        "E: Unable to locate package foo",
        # A question mark of prose, and not a prompt that waits.
        "This is the 1.8.1-4ubuntu2.2 build?",
    ],
)
def test_a_line_that_is_not_a_question_is_left_alone(line):
    assert not is_question(line)


def test_the_case_of_the_answer_does_not_hide_the_marker():
    """``[Y/n]`` and ``[y/N]`` differ in the default, not in being a question."""
    assert is_question("Continue? [Y/n]")
    assert is_question("Continue? [y/N]")


def test_the_question_of_apt_is_read_through_the_abort_behind_it():
    """The prompt has no line break: the ``Abort.`` of the tool is on its line."""
    assert is_question("Do you want to continue? [Y/n] Abort.")


# ---------------------------------------------------------------------------
# The window of the last lines
# ---------------------------------------------------------------------------


def test_the_last_line_that_asks_is_the_one_that_is_read():
    lines = ["Reading package lists...", "Continue? [Y/n]", "Abort."]

    assert asked_in(lines) == "Continue? [Y/n]"


def test_a_question_that_is_not_on_the_last_line_is_still_read():
    """A tool writes its prompt, reads nothing, and writes its error under it."""
    lines = ["Proceed? [y/N]", "Abort."]

    assert asked_in(lines) == "Proceed? [y/N]"


def test_the_question_is_trimmed():
    """The prompt of a command has a space at its end, and a line has not."""
    assert asked_in(["Do you want to continue? [Y/n] "]) == (
        "Do you want to continue? [Y/n]"
    )


def test_a_question_further_back_than_the_window_is_not_read():
    lines = ["Continue? [Y/n]"] + [
        f"line {index}" for index in range(LINES_READ_BACK)
    ]

    assert asked_in(lines) == ""


def test_the_output_of_a_command_that_asked_nothing_is_silent():
    assert asked_in(["Reading package lists...", "Abort."]) == ""


def test_no_output_at_all_is_silent():
    assert asked_in([]) == ""
