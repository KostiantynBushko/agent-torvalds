"""
The shell in the classic console: ``\\$`` in, ``\\exit`` out, the line in between.

The shell itself is the library of the core - ``core.shell`` - and its own
tests are ``core/shell/tests``.  What is tested here is the **classic
console**: that the two words switch it, that a line of the shell runs in
the shell and its output reaches the operator while the command runs, and
that ``Ctrl+C`` stops the command and not the agent.

Run with:
    pytest tests/test_cli_shell_mode.py -v
"""

from __future__ import annotations

import asyncio
import io
import signal
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock  # noqa: F401

from rich.console import Console

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.cli_shell_mode import (  # noqa: E402
    ENTER_BANNER,
    LEAVE_NOTE,
    SHELL_PROMPT,
    CliShellMode,
)
from core.shell import (  # noqa: E402
    ENTER_WORD,
    EXIT_WORD,
    LINE_ANSWER,
    LINE_OUTPUT,
)
from components.cli_shell_mode import ANSWER_PREFIX  # noqa: E402

#: The width of the console the transcript is printed to.
WIDTH = 100


def a_console():
    """A console whose screen is a string, and the string.

    Returns:
        The console and the stream it writes to.
    """
    stream = io.StringIO()
    console = Console(
        width=WIDTH,
        file=stream,
        color_system=None,
        highlight=False,
    )
    return console, stream


def a_shell(start_dir: str = "."):
    """A shell of the classic console, and the stream of its screen.

    Args:
        start_dir: The directory the first command runs in.

    Returns:
        The shell and the stream its console writes to.
    """
    console, stream = a_console()
    return CliShellMode(console, start_dir=start_dir), stream


def type_a_line(shell: CliShellMode, line: str) -> None:
    """Give a line to the shell, and wait for what it does.

    Args:
        shell: The shell of the console.
        line: The line the operator gave.
    """
    asyncio.run(shell.handle_line(line))


# ---------------------------------------------------------------------------
# The two words
# ---------------------------------------------------------------------------


class TestTheSwitch(unittest.TestCase):
    """``\\$`` takes the line, and ``\\exit`` at the console ends the run."""

    def test_the_word_alone_enters_the_shell(self):
        shell, stream = a_shell()

        self.assertTrue(
            shell.handle_console_line(ENTER_WORD),
            "the word of the shell was not taken",
        )

        self.assertTrue(shell.active, "the shell did not open")
        self.assertIn("shell mode", stream.getvalue())

    def test_the_word_with_a_command_is_a_request_to_the_model(self):
        """``\\$ ls -la`` is a request, as it always was: the word is the line."""
        shell, _ = a_shell()

        self.assertFalse(
            shell.handle_console_line(ENTER_WORD + " ls -la"),
            "a line that merely begins with the word opened the shell",
        )
        self.assertFalse(shell.active, "the shell was opened by a request")

    def test_the_exit_word_at_the_console_is_left_to_the_console(self):
        """One word, two purposes: at the console it still ends the run."""
        shell, _ = a_shell()

        self.assertFalse(
            shell.handle_console_line(EXIT_WORD),
            "the console's own word was taken by the shell",
        )
        self.assertFalse(shell.active)

    def test_the_prompt_is_the_shell_s_and_not_the_console_s(self):
        """The operator sees which of the two lines he is typing into."""
        shell, _ = a_shell()
        self.assertEqual(shell.prompt, SHELL_PROMPT)
        self.assertNotIn(">>>", shell.prompt, "the prompt is the console's own")
        self.assertIn("$", shell.prompt)

    def test_the_line_of_the_console_is_not_run_by_a_closed_shell(self):
        """A line that reaches a shell that is not on the screen does nothing."""
        shell, stream = a_shell()

        type_a_line(shell, "echo NOT-RUN")

        self.assertNotIn("NOT-RUN", stream.getvalue())


# ---------------------------------------------------------------------------
# The line of the shell
# ---------------------------------------------------------------------------


class TestTheLine(unittest.TestCase):
    """A line given in the shell is a command, and its output arrives."""

    def test_the_output_of_the_command_reaches_the_console(self):
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)

        type_a_line(shell, "echo FROM-THE-SHELL")

        self.assertIn("FROM-THE-SHELL", stream.getvalue())

    def test_the_line_is_shown_under_its_prompt(self):
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)

        type_a_line(shell, "echo one; echo two")

        screen = stream.getvalue()
        self.assertIn("❯ echo one; echo two", screen)
        self.assertIn("one", screen)
        self.assertIn("two", screen)
        self.assertLess(
            screen.index("❯ echo one; echo two"),
            screen.index("one"),
            "the output stands above the command that wrote it",
        )

    def test_a_command_that_prints_nothing_is_still_a_line(self):
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)

        type_a_line(shell, "true")

        self.assertIn("❯ true", stream.getvalue())

    def test_a_command_that_ended_badly_says_so(self):
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)

        type_a_line(shell, "exit 7")

        self.assertIn("exit 7", stream.getvalue())

    def test_the_exit_word_gives_the_console_back(self):
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)

        type_a_line(shell, EXIT_WORD)

        self.assertFalse(shell.active, "the shell did not give the console back")
        self.assertIn(LEAVE_NOTE, stream.getvalue())

    def test_a_line_that_carries_the_word_is_run(self):
        """``echo '\\exit'`` is a line the shell runs (R6)."""
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)

        type_a_line(shell, "echo '" + EXIT_WORD + "'")

        self.assertTrue(shell.active, "the shell was left by a line it ran")
        self.assertIn(
            EXIT_WORD,
            stream.getvalue(),
            "the word inside a line was taken instead of run",
        )

    def test_the_working_directory_is_kept(self):
        """A ``cd`` on one line is in force on the next one."""
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as somewhere:
            there = os.path.realpath(somewhere)
            shell, stream = a_shell()
            shell.handle_console_line(ENTER_WORD)

            type_a_line(shell, "cd " + there)
            type_a_line(shell, "pwd")

            self.assertEqual(shell.mode.state.cwd, there)
            self.assertIn(
                there,
                stream.getvalue(),
                "the second line ran where the first one started",
            )

    def test_the_output_of_a_command_is_not_markup(self):
        """A command that prints ``[red]`` prints those five characters."""
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)

        type_a_line(shell, "echo '[red]not markup[/red]'")

        self.assertIn(
            "[red]not markup[/red]",
            stream.getvalue(),
            "Rich read the output of the command as markup and ate it",
        )

    def test_the_history_of_the_shell_is_its_own(self):
        shell, _ = a_shell()
        shell.handle_console_line(ENTER_WORD)

        type_a_line(shell, "true")
        type_a_line(shell, "echo second")
        shell.mode.handle_key("UP")

        self.assertEqual(shell.mode.state.input_buffer, "echo second")

    def test_the_transcript_is_not_printed_twice(self):
        """The operator who leaves and comes back is not shown the old lines."""
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)
        type_a_line(shell, "echo ONCE")
        before = stream.getvalue().count("ONCE")

        type_a_line(shell, EXIT_WORD)
        shell.handle_console_line(ENTER_WORD)
        type_a_line(shell, "true")

        self.assertEqual(
            stream.getvalue().count("ONCE"),
            before,
            "the transcript was printed again on the second visit",
        )


# ---------------------------------------------------------------------------
# The interrupt
# ---------------------------------------------------------------------------


class TestTheInterrupt(unittest.TestCase):
    """``Ctrl+C`` belongs to the command, and not to the agent."""

    def test_ctrl_c_is_given_to_the_shell(self):
        class AShell:
            """A shell that only remembers the interrupt."""

            def __init__(self):
                self.interrupted = 0

            def interrupt(self):
                self.interrupted += 1
                return True

        mode = AShell()
        console, _ = a_console()
        shell = CliShellMode(console, mode=mode)

        shell._interrupted()

        self.assertEqual(
            mode.interrupted, 1, "Ctrl+C did not reach the command of the shell"
        )

    def test_the_handler_of_the_agent_is_given_back(self):
        """The signal is the command's only while the command runs."""
        shell, _ = a_shell()
        shell.handle_console_line(ENTER_WORD)
        before = signal.getsignal(signal.SIGINT)

        type_a_line(shell, "true")

        self.assertIs(
            signal.getsignal(signal.SIGINT),
            before,
            "the handler of the agent was not given back after the command",
        )

    def test_a_running_command_is_stopped(self):
        """A long command ends when ``Ctrl+C`` is given, and not the agent."""
        import time

        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)
        shell.mode.submit("sleep 30")

        end = time.monotonic() + 5.0
        while not shell.mode.state.running and time.monotonic() < end:
            time.sleep(0.01)

        started = time.monotonic()
        shell._interrupted()
        asyncio.run(shell._until_the_command_is_over())

        self.assertLess(
            time.monotonic() - started,
            5.0,
            "the command kept running after the interrupt",
        )
        self.assertIn("stopped", stream.getvalue())


# ---------------------------------------------------------------------------
# The answer of a command that waits
# ---------------------------------------------------------------------------


#: A command that asks a question, reads the answer and prints what it read.
ASKING = (
    "printf 'Continue? [Y/n] '; read -r answer; printf 'answer=%s\\n' \"$answer\""
)


def wait_for_the_question(shell: CliShellMode, patience: float = 15.0) -> None:
    """Wait for the command that runs to stop on the question it asked."""
    import time

    end = time.monotonic() + patience
    while time.monotonic() < end:
        if shell.mode.state.awaiting_answer:
            return
        time.sleep(0.01)
    raise AssertionError(
        f"the question was not seen: pending={shell.mode.state.pending!r}"
    )


def an_operator_that_answers(console, answer: str = "y"):
    """What the answer of the console looks like: the prompt, and the line.

    The console of a terminal echoes the line the operator typed; this one
    prints the prompt and hands the line over, which is the half the console
    owes the shell.
    """

    def _input(prompt="", **kwargs):
        console.print(prompt, end="")
        return answer

    return _input


class TestTheAnswer(unittest.TestCase):
    """A command that stops on a question is answered from the console."""

    def test_the_question_is_the_prompt_of_the_answer(self):
        """The tool asks and stops on a line it did not end: it is the prompt."""
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)
        shell.console.input = an_operator_that_answers(shell.console, "y")

        shell.mode.submit(ASKING)
        asyncio.run(shell._until_the_command_is_over())

        printed = stream.getvalue()
        self.assertLess(
            printed.rindex("Continue? [Y/n]"),
            printed.index(ANSWER_PREFIX),
            "the answer was printed before the question it answers",
        )
        self.assertIn(
            ANSWER_PREFIX + "y",
            printed,
            "the answer the operator gave is not in the transcript",
        )
        self.assertIn("answer=y", printed, "the command did not read the answer")
        self.assertNotIn(
            "[Y/n] answer=y",
            printed,
            "the question was printed a second time, in the line that closes it",
        )

    def test_the_answer_reaches_the_command_and_not_the_shell(self):
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)
        shell.console.input = an_operator_that_answers(shell.console, "y")

        shell.mode.submit(ASKING)
        asyncio.run(shell._until_the_command_is_over())

        self.assertFalse(shell.mode.state.running)
        self.assertEqual(
            [line.text for line in shell.mode.state.lines if line.kind == LINE_ANSWER],
            ["y"],
        )
        self.assertNotIn(
            "a command still runs",
            stream.getvalue(),
            "the answer was refused as a second command",
        )

    def test_a_command_that_asked_nothing_is_not_answered(self):
        """The console does not hand a line to a command that said nothing."""
        shell, stream = a_shell()
        shell.handle_console_line(ENTER_WORD)
        shell.console.input = MagicMock(return_value="y")

        shell.mode.submit("sleep 0.2")
        asyncio.run(shell._until_the_command_is_over())

        self.assertFalse(
            shell.console.input.called,
            "the console asked for an answer nobody asked it for",
        )
        self.assertNotIn(ANSWER_PREFIX, stream.getvalue())


# ---------------------------------------------------------------------------
# The wiring of the console
# ---------------------------------------------------------------------------


class TestTheWiringOfTheConsole(unittest.TestCase):
    """The loop of the classic console asks the shell before the console."""

    def _main(self):
        """The source of ``main`` of the classic orchestrator."""
        import ast

        source = (ROOT / "agent-torvalds-cli.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(
            (
                n
                for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == "main"
            ),
            None,
        )
        self.assertIsNotNone(node, "the classic console has no main()")
        return ast.get_source_segment(source, node) or ""

    def test_the_console_builds_the_shell(self):
        self.assertIn(
            "CliShellMode(",
            self._main(),
            "the classic console does not build the shell",
        )

    def test_the_console_gives_the_line_to_the_shell(self):
        main = self._main()
        self.assertIn(
            "shell.handle_line(",
            main,
            "the classic console does not give the line to the shell",
        )
        self.assertIn(
            "shell.handle_console_line(",
            main,
            "the classic console does not take the word that enters the shell",
        )

    def test_the_shell_is_asked_before_the_word_that_ends_the_run(self):
        """``\\exit`` in the shell must not be read as the end of the run."""
        main = self._main()
        shell = main.find("if shell.active:")
        ending = main.find('in ("\\\\exit", "\\\\quit")')

        self.assertNotEqual(shell, -1, "the loop never asks whether the shell is on")
        self.assertNotEqual(ending, -1, "the loop lost the word that ends the run")
        self.assertLess(
            shell,
            ending,
            "the word of the console is asked before the line of the shell, so "
            "\\exit in the shell would end the run instead of giving the console back",
        )

    def test_the_prompt_follows_the_shell(self):
        main = self._main()
        self.assertIn(
            "shell.prompt",
            main,
            "the prompt of the console does not say which line is being typed",
        )


if __name__ == "__main__":
    unittest.main()
