"""
The run as a transcript: request, questions, answers, answer.

The operator asked on 2026-12-23 that one run be readable as what it is:

    operator request -> agent question -> operator answer -> agent response

with the record **per run** and the default answer of a question *"written
into view as well"*.  This file holds the three layers of it together:

* the record -- :class:`components.tui.turns.RunTranscript`, pure data;
* the seam -- :class:`components.tui.state_bridge.TuiInputModule`, the one
  function every question and every answer passes through;
* the pane -- the blocks the operator reads, and the question that waits
  in the title where it cannot scroll away.

Run with:
    pytest tests/test_tui_run_transcript.py -v
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from rich.console import Console

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.tui.markdown_view import MarkdownView  # noqa: E402
from components.tui.state_bridge import TuiInputModule, TuiState  # noqa: E402
from components.tui.turns import (  # noqa: E402
    MASK,
    TURN_ANSWER,
    TURN_QUESTION,
    TURN_REQUEST,
    RunTranscript,
)

#: The width of the terminal that is measured.
WIDTH = 120

#: The height of the document pane that is measured.
PANE_HEIGHT = 14

#: The request of the run.
PROMPT = "install nginx on the box"

#: The question the agent asks.
QUESTION = "Should I install nginx first?"

#: The answer of the operator.
ANSWER = "yes"

#: The default of the question, which stands when nobody answers.
DEFAULT = "yes"

#: The separator between the record and the answer.
SEPARATOR = "─"


def a_console() -> Console:
    """A console of the size of a terminal.

    Returns:
        The console.
    """
    return Console(width=WIDTH, height=40, color_system=None)


def a_state() -> TuiState:
    """A state whose document pane has the height that is measured.

    Returns:
        The state.
    """
    state = TuiState()
    state.document_height = PANE_HEIGHT
    return state


def a_run_in_the_pane() -> TuiState:
    """A run that asked a question, was answered, and has an answer.

    The record is built the way the seam builds it: the request with
    ``set_busy``, then one question and one answer.

    Returns:
        The state.
    """
    state = a_state()
    state.set_busy(True, PROMPT)
    state.transcript.asked(QUESTION, input_type="yesno", default=DEFAULT)
    state.transcript.answered(ANSWER, was_timeout=False)
    state.set_markdown_content(
        "Paragraph 0. The package is installed.\n\nParagraph 1. Done.",
        answer_is_complete=True,
    )
    state.set_busy(False)
    return state


def the_window(state: TuiState) -> list:
    """The lines the document pane shows.

    Args:
        state: The state of the TUI.

    Returns:
        The lines of the window.
    """
    view = MarkdownView(a_console())
    panel = view.render(state, max_height=state.document_height, width=WIDTH)
    return panel.renderable.plain.split("\n")


def the_line_of(window: list, needle: str) -> int:
    """The number of the first line of the window that carries the text.

    Args:
        window: The lines of the window.
        needle: The text to look for.

    Returns:
        The number of the line, and -1 when there is none.
    """
    for index, line in enumerate(window):
        if needle in line:
            return index
    return -1


class TestTheRecord:
    """The record of one run, without a terminal."""

    def test_a_run_begins_with_the_request(self):
        """The request is the first beat of the record."""
        transcript = RunTranscript()

        transcript.begin(PROMPT)

        assert [turn.kind for turn in transcript] == [TURN_REQUEST]
        assert transcript.turns[0].text == PROMPT

    def test_a_new_run_throws_the_previous_one_away(self):
        """The record is per run and not per session."""
        transcript = RunTranscript()
        transcript.begin(PROMPT)
        transcript.asked(QUESTION, default=DEFAULT)
        transcript.answered(ANSWER)

        transcript.begin("a different request")

        assert [turn.kind for turn in transcript] == [TURN_REQUEST]
        assert transcript.turns[0].text == "a different request"

    def test_the_question_and_the_answer_are_in_order(self):
        """The exchange reads in the order it happened."""
        transcript = RunTranscript()
        transcript.begin(PROMPT)
        transcript.asked(QUESTION, input_type="yesno", default=DEFAULT)
        transcript.answered(ANSWER)

        assert [turn.kind for turn in transcript] == [
            TURN_REQUEST,
            TURN_QUESTION,
            TURN_ANSWER,
        ]
        assert transcript.turns[2].text == ANSWER

    def test_a_password_is_masked_and_never_stored(self):
        """A password does not enter the record that becomes a file."""
        transcript = RunTranscript()
        transcript.begin(PROMPT)
        transcript.asked("The password?", input_type="password")
        transcript.answered("s3cret-value")

        assert transcript.turns[-1].text == MASK
        assert "s3cret-value" not in repr(transcript.turns)

    def test_the_default_is_named_on_both_sides_of_the_exchange(self):
        """The question says what stands, the answer says it was taken."""
        transcript = RunTranscript()
        transcript.begin(PROMPT)
        transcript.asked(QUESTION, input_type="yesno", default=DEFAULT)
        transcript.answered(DEFAULT, was_timeout=True)

        assert transcript.turns[-2].label == (
            "Agent question · yes/no · default: yes"
        )
        assert transcript.turns[-1].label == "Your answer · the default was taken"

    def test_an_answer_without_a_question_is_not_a_beat(self):
        """A stray return path records nothing."""
        transcript = RunTranscript()
        transcript.begin(PROMPT)

        transcript.answered("an answer to nothing")

        assert [turn.kind for turn in transcript] == [TURN_REQUEST]


class TestTheSeam:
    """The one function every question and answer passes through."""

    def test_the_timeout_records_the_default(self):
        """An unanswered question records the default, and says so."""
        state = a_state()
        state.set_busy(True, PROMPT)
        module = TuiInputModule(state)
        module.set_input_type("yesno")

        answer, was_timeout = asyncio.run(
            module.prompt_with_status(QUESTION, default=DEFAULT, timeout=0)
        )

        assert (answer, was_timeout) == (DEFAULT, True)
        assert [turn.kind for turn in state.transcript] == [
            TURN_REQUEST,
            TURN_QUESTION,
            TURN_ANSWER,
        ]
        assert state.transcript.turns[1].text == QUESTION
        assert state.transcript.turns[2].text == DEFAULT
        assert state.transcript.turns[2].was_timeout is True

    def test_a_typed_answer_is_recorded(self):
        """The answer the operator types is the beat that is recorded."""
        state = a_state()
        state.set_busy(True, PROMPT)
        module = TuiInputModule(state)

        async def scenario():
            task = asyncio.create_task(
                module.prompt_with_status(QUESTION, default=DEFAULT, timeout=-1)
            )
            while state.hitl_future is None:
                await asyncio.sleep(0)
            state.hitl_future.set_result("no, not yet")
            return await task

        answer, was_timeout = asyncio.run(scenario())

        assert (answer, was_timeout) == ("no, not yet", False)
        assert state.transcript.turns[2].text == "no, not yet"
        assert state.transcript.turns[2].was_timeout is False

    def test_a_password_answer_is_masked_at_the_seam(self):
        """The seam masks, so no caller can forget to."""
        state = a_state()
        state.set_busy(True, PROMPT)
        module = TuiInputModule(state)
        module.set_input_type("password")

        asyncio.run(
            module.prompt_with_status("The password?", default="s3cret", timeout=0)
        )

        assert state.transcript.turns[-1].text == MASK
        assert "s3cret" not in repr(state.transcript.turns)


class TestThePane:
    """The blocks the operator reads."""

    def test_the_exchange_stands_between_the_request_and_the_answer(self):
        """Request, question, answer, then the answer of the agent."""
        state = a_run_in_the_pane()
        the_window(state)
        state.document_scroll.scroll_home()

        window = the_window(state)

        request = the_line_of(window, "Operator request")
        question = the_line_of(window, "Agent question")
        answer = the_line_of(window, "Your answer")
        document = the_line_of(window, "Paragraph 0.")

        assert request == 0
        assert request < question < answer < document

    def test_the_default_that_was_taken_is_written_into_the_view(self):
        """The operator sees the default he did not type."""
        state = a_state()
        state.set_busy(True, PROMPT)
        state.transcript.asked(QUESTION, input_type="yesno", default=DEFAULT)
        state.transcript.answered(DEFAULT, was_timeout=True)
        state.set_markdown_content("The package is installed.", answer_is_complete=True)
        state.set_busy(False)
        the_window(state)
        state.document_scroll.scroll_home()

        window = the_window(state)

        label = the_line_of(window, "the default was taken")
        assert label != -1
        # The answer itself is the line under its label -- the word
        # "yes" also stands in "default: yes" of the question above.
        assert window[label + 1].strip().endswith(DEFAULT)

    def test_a_password_never_reaches_the_pane(self):
        """What the record masks, the pane cannot leak."""
        state = a_state()
        state.set_busy(True, PROMPT)
        state.transcript.asked("The password?", input_type="password")
        state.transcript.answered("s3cret-value")

        window = the_window(state)

        assert MASK in "\n".join(window)
        assert "s3cret-value" not in "\n".join(window)

    def test_the_pending_question_is_in_the_title(self):
        """The question that waits is where scrolling cannot take it."""
        state = a_state()
        state.set_busy(True, PROMPT)
        state.hitl_active = True
        state.hitl_prompt = QUESTION

        panel = MarkdownView(a_console()).render(
            state, max_height=PANE_HEIGHT, width=WIDTH
        )

        assert "Waiting for you" in panel.title.plain
        assert QUESTION in panel.title.plain

    def test_the_title_is_the_plain_title_when_nothing_is_asked(self):
        """A pane with no question pending carries the name of the pane."""
        state = a_state()

        panel = MarkdownView(a_console()).render(
            state, max_height=PANE_HEIGHT, width=WIDTH
        )

        title = getattr(panel.title, "plain", panel.title)
        assert "Markdown Document Viewer" in title
        assert "Waiting for you" not in title

    def test_a_second_run_starts_a_new_record_in_the_pane(self):
        """The pane of the new run does not carry the old exchange."""
        state = a_run_in_the_pane()

        state.set_busy(True, "a different request")
        the_window(state)

        window = the_window(state)

        assert "a different request" in "\n".join(window)
        assert PROMPT not in "\n".join(window)
        assert "Agent question" not in "\n".join(window)

    def test_the_exchange_is_not_part_of_the_document_of_the_state(self):
        """`markdown_content` is the answer, and the answer only."""
        state = a_run_in_the_pane()

        the_window(state)

        assert QUESTION not in state.markdown_content
        assert "Agent question" not in state.markdown_content

    def test_a_command_puts_the_exchange_out_of_the_pane(self):
        """The output of a command is a document of its own."""
        state = a_run_in_the_pane()

        state.set_markdown_content("# Statistics\n\nSome numbers.")

        window = the_window(state)

        assert "Agent question" not in "\n".join(window)
        assert "Statistics" in "\n".join(window)
