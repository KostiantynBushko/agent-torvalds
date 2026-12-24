"""
The request of the run, as the first block of the document.

The operator asks a question, and the answer is written while he
watches it.  The question is the **first block of the document**: it is
scrolled with the answer, exactly as the answer is, and it is never
truncated -- a long request is wrapped to the width of the pane and
taken in full, however many lines it needs.

What the tests hold together (#159):

* **the request is the first block of the document** -- it stands above
  the first paragraph of the answer, in the same window;
* **it is scrolled with the answer** -- the window that follows the end
  of a long answer carries it off the top of the pane, and the operator
  who scrolls back to the top of the document finds it there, whole;
* **it is not part of the document of the state** -- `state.markdown_content`
  is the answer and nothing else, so the artifact of `Ctrl+A` cannot
  carry the request twice;
* **a long prompt is whole** -- wrapped over as many lines as it needs,
  never truncated, and the pane keeps no line for it that the answer
  cannot use;
* **a document that is not the answer of a run carries no request** --
  the output of a command is a document of its own.

Run with:
    pytest tests/test_tui_request_pin.py -v
"""

from __future__ import annotations

import sys
from pathlib import Path

from rich.console import Console

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.tui.markdown_view import MarkdownView  # noqa: E402
from components.tui.state_bridge import TuiState  # noqa: E402

#: The width of the terminal that is measured.
WIDTH = 120

#: The height of the terminal that is measured.
HEIGHT = 40

#: The number of lines the document pane shows.
PANE_HEIGHT = 14

#: The request of the run.  It is short enough to be one line, and it is
#: unique in the pane -- the tests look for it.
PROMPT = "how does the document pane scroll?"

#: The label the block carries in front of the request.
LABEL = "Operator request"

#: The mark of the separator between the request and the answer.
SEPARATOR = "─"

#: The marker of the newest line of the answer.
NEWEST_MARKER = "THE-NEWEST-LINE-OF-THE-ANSWER"

#: The last word of the long request, and the only proof that the whole
#: of it is in the pane.
LAST_WORD = "word119"


def a_console() -> Console:
    """A console of the size of a terminal.

    Returns:
        The console.
    """
    return Console(width=WIDTH, height=HEIGHT, color_system=None)


def a_state(document_height: int = PANE_HEIGHT) -> TuiState:
    """A state whose document pane has the height that is measured.

    Args:
        document_height: The number of lines the pane shows.

    Returns:
        The state.
    """
    state = TuiState()
    state.document_height = document_height
    return state


def the_window(state: TuiState) -> list:
    """The lines the document pane shows.

    The pane is drawn by the **real** view, and the lines that come out
    of it are the lines the operator sees.

    Args:
        state: The state of the TUI.

    Returns:
        The lines of the window.
    """
    view = MarkdownView(a_console())
    panel = view.render(state, max_height=state.document_height, width=WIDTH)
    return panel.renderable.plain.split("\n")


def an_answer(paragraphs: int = 20) -> str:
    """An answer that is longer than the pane.

    Args:
        paragraphs: The number of paragraphs of the answer.

    Returns:
        The answer.
    """
    parts = [
        f"Paragraph {index}. The answer of the agent is written while the "
        f"operator watches it, and the pane carries it."
        for index in range(paragraphs * 2)
    ]
    parts.append(NEWEST_MARKER)
    return "\n\n".join(parts)


def the_pieces_of(answer: str) -> list:
    """The answer in the pieces the workflow streams it in.

    Args:
        answer: The answer.

    Returns:
        The pieces of the answer.
    """
    return [piece + "\n\n" for piece in answer.split("\n\n")]


def a_run_that_is_written(state: TuiState, answer: str = "") -> None:
    """The operator asks a question, and the answer is written.

    The pane is drawn after every piece -- the TUI draws the pane on
    every frame -- so the follow of the end happens in the draw.

    Args:
        state: The state of the TUI.
        answer: The answer of the run.
    """
    state.set_busy(True, PROMPT)
    state.markdown_content = ""
    the_window(state)
    for piece in the_pieces_of(answer or an_answer()):
        state.append_stream_token(piece)
        the_window(state)


def a_complete_answer(state: TuiState, answer: str = "") -> None:
    """The operator asks a question, and the answer is complete.

    Args:
        state: The state of the TUI.
        answer: The answer of the run.
    """
    state.set_busy(True, PROMPT)
    state.set_markdown_content(answer or an_answer(), answer_is_complete=True)
    state.set_busy(False)


def the_block_of(window: list) -> list:
    """The lines of the request, the separator included.

    Args:
        window: The lines of the window.

    Returns:
        The lines of the block, and an empty list when there is none.
    """
    for index, line in enumerate(window):
        if line.strip() and set(line.strip()) == {SEPARATOR}:
            return window[: index + 1]
    return []


def a_line_that_carries(window: list, needle: str) -> int:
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


class TestTheRequestInTheDocument:
    """The request is the first block of the document."""

    def test_the_request_is_the_first_block_of_the_document(self):
        """The block is the first thing the operator reads."""
        state = a_state()
        state.set_busy(True, PROMPT)

        window = the_window(state)

        assert LABEL in window[0]
        assert PROMPT in window[1]

    def test_the_request_is_above_the_complete_answer(self):
        """The request stands above the first paragraph of the answer."""
        state = a_state()
        a_complete_answer(state)
        # The pane is drawn once before the keys arrive: a scroll that
        # has never had a frame has no lines to go home to.
        the_window(state)
        state.document_scroll.scroll_home()

        window = the_window(state)

        assert LABEL in window[0]
        assert a_line_that_carries(window, "Paragraph 0.") > a_line_that_carries(
            window, PROMPT
        )

    def test_the_request_is_scrolled_with_the_answer(self):
        """The window that follows the end carries the request off the top."""
        state = a_state()
        a_run_that_is_written(state)

        window = the_window(state)

        assert LABEL not in "\n".join(window)
        assert a_line_that_carries(window, NEWEST_MARKER) != -1

    def test_the_operator_finds_the_request_at_the_top_of_the_document(self):
        """The operator who scrolls back to the top reads the request."""
        state = a_state()
        a_run_that_is_written(state)

        state.document_scroll.scroll_home()
        window = the_window(state)

        assert LABEL in window[0]
        assert PROMPT in window[1]

    def test_the_request_comes_back_at_every_offset(self):
        """The block is where the document has it, and nowhere else."""
        state = a_state()
        a_run_that_is_written(state)

        state.document_scroll.hold_the_place()
        for offset in (0, 0, 2, 0):
            state.scroll_offset = offset
            window = the_window(state)
            if offset == 0:
                assert LABEL in window[0]
            else:
                assert LABEL not in "\n".join(window)

    def test_the_block_is_not_on_the_screen_of_a_short_pane_at_the_end(self):
        """A pane of six lines at the end of the answer carries no request."""
        state = a_state(document_height=6)
        a_run_that_is_written(state)

        window = the_window(state)

        assert LABEL not in "\n".join(window)
        assert len(window) == 6


class TestTheRequestIsNotTheDocument:
    """The block is drawn, and the state of the document is untouched."""

    def test_the_request_is_not_part_of_the_document_of_the_state(self):
        """`markdown_content` carries the answer, and not the request."""
        state = a_state()
        a_run_that_is_written(state)

        the_window(state)

        assert PROMPT not in state.markdown_content
        assert LABEL not in state.markdown_content

    def test_the_window_does_not_write_the_request_into_the_state(self):
        """The draw puts nothing into the state the artifact reads."""
        state = a_state()
        a_run_that_is_written(state)
        before = state.markdown_content

        the_window(state)

        assert state.markdown_content == before

    def test_the_request_is_not_repeated_under_the_spinner(self):
        """The waiting screen carries it once -- as the first block."""
        state = a_state()
        state.set_busy(True, PROMPT)

        window = the_window(state)

        carrying = [line for line in window if PROMPT in line]
        assert len(carrying) == 1
        assert "Current Query" not in "\n".join(window)


class TestTheLongRequest:
    """The prompt is whole in the pane, and whole in the state."""

    def a_long_run(self) -> TuiState:
        """A run whose request does not fit on one line of the pane.

        Returns:
            The state.
        """
        state = a_state()
        long_prompt = " ".join(f"word{index}" for index in range(120))
        state.set_busy(True, long_prompt)
        state.set_markdown_content(an_answer(), answer_is_complete=True)
        state.set_busy(False)
        the_window(state)
        state.document_scroll.scroll_home()
        return state

    def test_a_long_prompt_is_whole_in_the_pane(self):
        """The block wraps the request, and truncates nothing."""
        state = self.a_long_run()

        window = the_window(state)
        block = the_block_of(window)
        joined = "\n".join(window)

        assert a_line_that_carries(window, LAST_WORD) != -1
        assert "…" not in joined
        assert len(block) > 3

    def test_the_long_prompt_is_whole_in_the_state(self):
        """What the pane shows whole is what the artifact carries whole."""
        state = self.a_long_run()

        the_window(state)

        assert state.current_query.split()[-1] == LAST_WORD

    def test_the_line_breaks_of_a_typed_request_are_folded(self):
        """A request typed over several lines is one paragraph."""
        state = a_state()
        state.set_busy(True, "how does the\npane scroll?")

        window = the_window(state)

        assert a_line_that_carries(window, "how does the pane scroll?") != -1

    def test_the_block_costs_the_answer_its_lines(self):
        """The block is part of the document, so the answer keeps its own
        lines: the window of the pane is unchanged by the request."""
        state = a_state()
        a_run_that_is_written(state)
        assert len(the_window(state)) == PANE_HEIGHT

        state.document_scroll.scroll_home()
        assert len(the_window(state)) == PANE_HEIGHT

    def test_the_block_is_counted_in_the_lines_of_the_document(self):
        """The scroll counts the block: it is scrolled, not pinned."""
        short = a_state()
        short.set_busy(True, PROMPT)
        short.set_markdown_content(an_answer(), answer_is_complete=True)
        the_window(short)

        long = a_state()
        long.set_busy(True, " ".join(f"word{index}" for index in range(120)))
        long.set_markdown_content(an_answer(), answer_is_complete=True)
        the_window(long)

        assert long.total_rendered_lines > short.total_rendered_lines


class TestTheDocumentThatIsNotAnAnswer:
    """The request belongs to the run, not to every document."""

    def test_a_command_puts_the_request_out_of_the_pane(self):
        """The output of a command is a document of its own."""
        state = a_state()
        a_complete_answer(state)

        state.set_markdown_content("# Statistics\n\nSome numbers.")

        window = the_window(state)

        assert LABEL not in "\n".join(window)
        assert PROMPT not in "\n".join(window)

    def test_a_cleared_pane_carries_no_request(self):
        """The cleared pane is the welcome screen, with no run behind it."""
        state = a_state()
        a_complete_answer(state)

        state.clear_markdown()

        window = the_window(state)

        assert LABEL not in "\n".join(window)

    def test_a_run_with_no_request_carries_no_block(self):
        """A run that asked nothing has nothing to show."""
        state = a_state()
        state.set_busy(True, "")

        window = the_window(state)

        assert LABEL not in "\n".join(window)
