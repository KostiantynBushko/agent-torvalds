"""
The console's side of the shell: ``\\$`` in, ``\\exit`` out, the two panes.

The shell itself is a library of the core - ``core.shell`` - and its tests
are ``core/shell/tests``.  What is tested here is the **console**: that the
word turns the document pane and the command bar of the console into the
shell's, that the console is untouched underneath, that the keys reach the
shell and not the line of the console, and that a question of the agent
takes the bar back.

The operator asked for a shell command **without a request to the model**,
and for the way out to be a word he types (#177):

> By typing ``$`` in the command line view, the command line view and the
> Markdown Document Viewer are switched into the shell mode.  All commands
> typed in the command line view go directly to shell execution.

> to enter the shell mode the operator types ``$``, and to exit the shell
> mode the operator types ``\\exit``.

The word that opens the mode here is ``\\$`` -- the words of the console
carry the backslash, and a bare ``$`` is what a request to the model begins
with.

What the tests hold together:

* **the switch is two places at once** -- the document pane and the
  command bar are the shell's while the mode is on, and the console's
  document is not in the screen (R2);
* **nothing of the console is edited** -- the document, the line being
  typed and the registry are what they were (R4);
* **the console comes back whole** -- the document and the line are the
  ones that were underneath (R5);
* **the keys of the shell are the shell's** -- a character, a page key and
  a paste go to it, and not to the line the console keeps underneath;
* **a question of the agent takes the bar back** -- a run that waits for
  an answer is not left waiting behind a shell nobody can type into.

Run with:
    pytest tests/test_tui_shell_mode.py -v
"""

from __future__ import annotations

import asyncio
import io
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from rich.console import Console
from rich.live import Live

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.tui.input_reader import PastedText  # noqa: E402
from components.tui.shell_input import (  # noqa: E402
    ANSWER_INVITATION,
    EXIT_SIGN,
    SHELL_PROMPT,
)
from components.tui.state_bridge import TuiState  # noqa: E402
from components.tui.tui_app import TuiApp  # noqa: E402
from core.shell import ENTER_WORD, EXIT_WORD, LINE_OUTPUT  # noqa: E402

#: The size of the terminal the layout is drawn on.
WIDTH = 120
HEIGHT = 40

#: The answer the console is carrying while the shell is entered, and the
#: line the operator was writing.
THE_ANSWER = "THE ANSWER OF THE RUN, WHICH THE SHELL MUST NOT TOUCH"

#: The seconds a test waits for a command of the shell to be over.
PATIENCE = 15.0


def a_console() -> Console:
    """A console of the size of a terminal."""
    return Console(width=WIDTH, height=HEIGHT, color_system=None)


def an_app() -> TuiApp:
    """A TUI application that is not running."""
    return TuiApp(
        agent=MagicMock(),
        prompt_handler_fn=MagicMock(),
        state=TuiState(),
        console=a_console(),
    )


def screen_of(app: TuiApp) -> str:
    """The screen the application draws, as text.

    Args:
        app: The application.

    Returns:
        What is on the screen.
    """
    app._update_layout_panes()
    stream = io.StringIO()
    console = Console(width=WIDTH, height=HEIGHT, file=stream, color_system=None)
    with Live(app.layout, console=console, screen=False, auto_refresh=False) as live:
        live.update(app.layout, refresh=True)
    return stream.getvalue()


def wait_until_over(app: TuiApp, patience: float = PATIENCE) -> None:
    """Wait for the command of the shell to be over.

    Args:
        app: The application.
        patience: The seconds to wait before the test gives up.
    """
    end = time.monotonic() + patience
    while app.shell_mode.state.running and time.monotonic() < end:
        time.sleep(0.01)
    assert not app.shell_mode.state.running, "the command of the shell never ended"


def the_lines(app: TuiApp, kind: str = "") -> list:
    """The text of the lines of the transcript, of one kind or of all."""
    return [
        line.text for line in app.shell_mode.state.lines if not kind or line.kind == kind
    ]


# ---------------------------------------------------------------------------
# The switch: two places at once, and the console underneath
# ---------------------------------------------------------------------------


class TestTheSwitch(unittest.TestCase):
    """``\\$`` + Enter turns the two places of the console into the shell's."""

    def test_the_word_enters_the_mode(self):
        app = an_app()
        app.state.input_buffer = ENTER_WORD
        app.state.cursor_pos = len(ENTER_WORD)

        app._handle_enter_pressed()

        self.assertTrue(app.shell_mode.active, "the shell did not open")
        self.assertEqual(
            app.state.input_buffer,
            "",
            "the bar of the console still carries the word that opened the "
            "shell -- the first command would begin with the word of the "
            "switch",
        )

    def test_both_places_switch(self):
        """The document pane *and* the command bar are the shell's (R2)."""
        app = an_app()
        app.shell_mode.enter()
        app.shell_mode.submit("echo SHELL-IS-HERE")
        wait_until_over(app)

        screen = screen_of(app)

        self.assertIn(
            "SHELL-IS-HERE",
            screen,
            "the output of the shell is not in the pane of the document",
        )
        self.assertIn(
            SHELL_PROMPT,
            screen,
            "the command bar of the console is still on the screen: the "
            "line of the shell is not there",
        )
        self.assertNotIn(
            "Markdown Document Viewer",
            screen,
            "the title of the document pane is still on the screen: the "
            "shell did not take its place",
        )
        self.assertNotIn(
            "[Enter to send]",
            screen,
            "the invitation of the command bar of the console is still on "
            "the screen",
        )

    def test_the_console_is_underneath_and_untouched(self):
        """The document and the line of the console are not edited (R4)."""
        app = an_app()
        app.state.set_markdown_content(THE_ANSWER)
        app.state.input_buffer = ENTER_WORD
        app.state.cursor_pos = len(ENTER_WORD)

        app._handle_enter_pressed()
        app.shell_mode.submit("echo a command of the shell")
        wait_until_over(app)
        screen_of(app)

        self.assertEqual(
            app.state.markdown_content,
            THE_ANSWER,
            "the shell wrote over the document of the console",
        )

        app.shell_mode.leave()
        screen = screen_of(app)

        self.assertIn(
            THE_ANSWER[:30],
            screen,
            "the document of the console did not come back when the shell "
            "was left (R5)",
        )

    def test_a_line_with_the_word_on_it_is_not_the_switch(self):
        """``\\$ ls`` is what it always was: a request to the model."""
        app = an_app()

        async def press() -> None:
            app.state.input_buffer = "\\$ ls -la"
            app.state.cursor_pos = 8
            app._handle_enter_pressed()
            # A request is a task of the loop, and it is given its turn.
            await asyncio.sleep(0.05)

        asyncio.run(press())

        self.assertFalse(
            app.shell_mode.active,
            "'\\$ ls -la' opened the shell: the word is the line, and "
            "nothing else on it (R1)",
        )
        self.assertTrue(
            app.state.transcript.has_turns(),
            "the line did not become a run: a request that begins with a "
            "dollar sign was taken from the model",
        )

    def test_the_bare_dollar_is_a_request_again(self):
        """``$`` alone is the model's: the word of the shell is a backslash word."""
        app = an_app()

        async def press() -> None:
            app.state.input_buffer = "$"
            app.state.cursor_pos = 1
            app._handle_enter_pressed()
            # A request is a task of the loop, and it is given its turn.
            await asyncio.sleep(0.05)

        asyncio.run(press())

        self.assertFalse(
            app.shell_mode.active,
            "'$' alone opened the shell: the word of the mode is a backslash "
            "word, and a dollar sign is a character of a request to the model",
        )
        self.assertTrue(
            app.state.transcript.has_turns(),
            "the line went nowhere: a bare dollar sign is a request to the "
            "model, as it always was",
        )


# ---------------------------------------------------------------------------
# The way out
# ---------------------------------------------------------------------------


class TestTheWayOut(unittest.TestCase):
    """``\\exit`` + Enter gives the console back."""

    def test_the_word_leaves_the_mode(self):
        app = an_app()
        app.shell_mode.enter()
        app.shell_mode.state.insert(EXIT_WORD)

        app.shell_mode.submit_typed_line()

        self.assertFalse(app.shell_mode.active, "the console did not come back")

    def test_the_second_word_ends_the_run(self):
        """One word, two purposes: the console keeps its own ``\\exit``."""
        app = an_app()
        app.shell_mode.enter()
        app.shell_mode.state.insert(EXIT_WORD)
        app.shell_mode.submit_typed_line()

        app.state.input_buffer = EXIT_WORD
        app.state.cursor_pos = len(EXIT_WORD)
        app._handle_enter_pressed()

        self.assertTrue(
            app.state.exit_requested,
            "the second '\\exit' did not end the run: the word the console "
            "always had was taken from it",
        )


# ---------------------------------------------------------------------------
# The keys reach the shell, and not the line of the console
# ---------------------------------------------------------------------------


class TestTheKeys(unittest.TestCase):
    """The keys of the shell edit the line of the shell, not the console's."""

    def test_a_character_goes_into_the_line_of_the_shell(self):
        app = an_app()
        app.shell_mode.enter()

        app._handle_key("l")
        app._handle_key("s")

        self.assertEqual(app.shell_mode.state.input_buffer, "ls")
        self.assertEqual(
            app.state.input_buffer,
            "",
            "a character typed in the shell went into the line of the console",
        )

    def test_the_enter_of_the_shell_runs_the_line(self):
        app = an_app()
        app.shell_mode.enter()
        for character in "echo KEYED":
            app._handle_key(character)

        app._handle_key("ENTER")
        wait_until_over(app)

        self.assertEqual(
            app.shell_mode.state.input_buffer,
            "",
            "the line stayed in the bar after it was run",
        )
        self.assertIn("KEYED", the_lines(app, LINE_OUTPUT))

    def test_a_paste_is_text_in_the_line_of_the_shell(self):
        """A paste is not a key: the console cleans it, and the shell takes the text."""
        app = an_app()
        app.shell_mode.enter()

        app._handle_key(PastedText("echo pa\x1bsted\r\n"))

        self.assertEqual(
            app.shell_mode.state.input_buffer,
            "echo pasted\n",
            "the paste did not reach the line of the shell cleaned -- the "
            "control characters of a clipboard are the terminal's",
        )
        self.assertEqual(app.state.input_buffer, "", "the paste went into the console")

    def test_the_page_keys_walk_the_transcript(self):
        """The window over the transcript is the view's, and the page keys reach it."""
        app = an_app()
        app.shell_mode.enter()
        app.shell_mode.submit("for number in $(seq 1 40); do echo line-$number; done")
        wait_until_over(app)
        screen_of(app)

        self.assertEqual(
            app.shell_transcript_view.scroll.offset,
            app.shell_transcript_view.scroll.maximum_offset,
            "the transcript did not follow the end of the command that was given",
        )

        app._handle_key("PGUP")

        self.assertGreater(
            app.shell_transcript_view.scroll.offset,
            -1,
            "the page key was not taken",
        )
        screen = screen_of(app)
        self.assertNotEqual(
            app.shell_transcript_view.scroll.offset,
            app.shell_transcript_view.scroll.maximum_offset,
            "PgUp did not walk the transcript back",
        )
        self.assertIn(
            "▲",
            screen,
            "the pane does not say that the window has left the end",
        )


# ---------------------------------------------------------------------------
# The views
# ---------------------------------------------------------------------------


class TestTheViews(unittest.TestCase):
    """The two views say what the operator needs to see."""

    def test_the_input_view_names_the_way_out(self):
        """The view says which purpose of the word is in front of him (R5)."""
        app = an_app()
        app.shell_mode.enter()
        app.shell_mode.state.insert("echo hi")

        screen = screen_of(app)

        self.assertIn(
            EXIT_SIGN,
            screen,
            "the line of the shell does not say how to leave it -- the one "
            "word that also ends the run is a trap without the sign",
        )
        self.assertIn("echo hi", screen, "the line being typed is not on the screen")

    def test_the_transcript_wraps_to_the_width_of_the_pane(self):
        """A line of the output is no wider than the pane that carries it."""
        app = an_app()
        app.shell_mode.enter()
        long_word = "x" * 400
        app.shell_mode.submit(f"echo {long_word}")
        wait_until_over(app)

        screen = screen_of(app)

        self.assertIn("xxx", screen, "the output of the long line is not on the screen")
        self.assertNotIn(
            "x" * (WIDTH + 1),
            screen,
            "a line of the output is wider than the screen: the pane does "
            "not wrap it, and the scroll counts lines the operator cannot see",
        )

    def test_the_question_a_command_waits_on_is_on_the_screen(self):
        """A tool asks and stops on the line it has not ended: it is drawn."""
        app = an_app()
        app.shell_mode.enter()
        app.shell_mode.state.begin("sudo apt remove jq")
        app.shell_mode.state.open_line("Do you want to continue? [Y/n] ")

        screen = screen_of(app)

        self.assertIn(
            "Do you want to continue? [Y/n]",
            screen,
            "the question the command stopped on is not on the screen: the "
            "operator is asked and cannot see it",
        )
        self.assertIn(
            ANSWER_INVITATION,
            screen,
            "the line does not say that Enter hands the line to the command",
        )

    def test_the_welcome_says_what_the_mode_is(self):
        app = an_app()
        app.shell_mode.enter()

        screen = screen_of(app)

        self.assertIn("shell mode", screen.lower())
        self.assertIn(EXIT_WORD, screen)


# ---------------------------------------------------------------------------
# The console keeps its ground
# ---------------------------------------------------------------------------


class TestTheQuestionWins(unittest.TestCase):
    """A question of the agent takes the bar back."""

    def test_the_shell_is_left_when_a_question_arrives(self):
        app = an_app()
        app.shell_mode.enter()
        app.state.hitl_active = True
        app.state.hitl_prompt = "Which file should I read?"
        app.state.hitl_future = None

        screen = screen_of(app)

        self.assertFalse(
            app.shell_mode.active,
            "the shell kept the bar while a question of the agent waited: "
            "the run would wait for an answer nobody can type",
        )
        self.assertIn(
            "Which file should I read?",
            screen,
            "the question is not on the screen",
        )

    def test_the_shell_does_not_register_a_command(self):
        """``\\$`` and ``\\exit`` are switches, not ``\\commands`` (R4)."""
        from components.command_registry import HelpOptions, build_help_markdown

        help_text = build_help_markdown(HelpOptions(hitl=True, tui=True))

        self.assertNotIn(
            "$ ",
            help_text,
            "the shell mode was written into the registry of the commands",
        )
