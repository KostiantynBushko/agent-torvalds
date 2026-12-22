"""The report of a request, at the end of the answer.

The CLI prints the report of the request as a Rich panel under the rule of
the answer.  The TUI showed the counters of the run in the telemetry pane
and never the report of the request: a run of the multi-window agent ended
with the answer and nothing that said what it had cost.

These tests pin the report to one list of rows, read by both windows, and
they prove that the document pane of the TUI carries it.

The form of the pane is a list and not a table, and three of the tests hold
that: a table of ``rich.markdown`` has no vertical borders, it needs a
header the report does not have, and the icons of the panel are narrow code
points that a terminal may draw one cell narrower than Rich counts them.
"""
import asyncio
import os
import sys
import unittest
from unittest.mock import MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from components.stats_handler import (  # noqa: E402
    REQUEST_REPORT_SEPARATOR,
    RequestStats,
    RequestStatsHandler,
    ToolCallRecord,
    format_answer_with_report,
    format_request_report,
    request_report_markdown_rows,
    request_report_rows,
)


def _stats(**overrides) -> RequestStats:
    stats = RequestStats(
        request_id="711f84f4",
        user_query="show me current working directory",
        start_time=0.0,
    )
    stats.total_duration_ms = 32000.0
    stats.llm_call_count = 2
    stats.total_prompt_tokens = 81486
    stats.total_completion_tokens = 256
    stats.total_tokens = 81742
    stats.tool_calls = [
        ToolCallRecord(tool_name="pwd", start_time=0.0, duration_ms=12.0),
    ]
    for name, value in overrides.items():
        setattr(stats, name, value)
    return stats


class TestTheReportOfARequest(unittest.TestCase):
    def test_it_names_the_request_and_every_cost_of_it(self):
        report = format_request_report(_stats())

        self.assertIn("Request `711f84f4`", report)
        self.assertIn("- **Duration** — 32.00s (32000ms)", report)
        self.assertIn("- **LLM Calls** — 2", report)
        self.assertIn("- **Tokens** — total=81742 (📥81486 📤256)", report)

    def test_it_names_the_tools_of_the_run(self):
        report = format_request_report(_stats())

        self.assertIn("- **Tools** — pwd", report)
        self.assertIn("- **Tool Calls** — 1 invocation", report)

    def test_one_call_is_one_invocation(self):
        """The panel says "1 invocation", and the pane reads the same row."""
        stats = _stats()
        report = format_request_report(stats)

        self.assertIn("1 invocation", report)
        self.assertNotIn("1 invocations", report)
        self.assertEqual(
            dict(request_report_rows(stats))["🛠️ Tool Calls"], "1 invocation"
        )

    def test_a_run_without_tools_carries_no_tool_rows(self):
        report = format_request_report(_stats(tool_calls=[]))

        self.assertNotIn("**Tool Calls**", report)
        self.assertNotIn("**Tools**", report)
        # the report is still the report
        self.assertIn("- **LLM Calls** — 2", report)

    def test_the_errors_of_the_run_are_counted(self):
        report = format_request_report(_stats(errors=["connection refused"]))

        self.assertIn("- **Errors** — 1", report)

    def test_the_panel_and_the_pane_read_the_same_rows(self):
        """One list of rows, so the two windows cannot drift."""
        stats = _stats()
        report = format_request_report(stats)

        rows = request_report_markdown_rows(stats)
        self.assertTrue(rows)
        for name, value, _nested in rows:
            self.assertIn(f"**{name}** — {value}", report)

        # the values are the values of the panel, character for character
        panel_values = [
            value for _label, value in request_report_rows(stats) if value is not None
        ]
        self.assertEqual([value for _name, value, _nested in rows], panel_values)

    def test_a_nested_row_of_the_panel_is_an_indented_bullet(self):
        import components.stats_handler as stats_handler

        original = stats_handler.STATS_VERBOSE
        stats_handler.STATS_VERBOSE = True
        try:
            report = format_request_report(_stats())
        finally:
            stats_handler.STATS_VERBOSE = original

        self.assertIn("\n  - **Avg per call** — ", report)
        self.assertIn("\n  - **Prompt** — 81486", report)


class TestTheFormOfTheReportInThePane(unittest.TestCase):
    """The three defects of the first form of the report, one test each."""

    def test_the_pane_shows_a_list_and_not_a_table(self):
        """A table of ``rich.markdown`` has no vertical borders.

        The pipes were gone from the screen and a row was a name, a run of
        spaces and a value -- which the operator read as one torn line.
        """
        report = format_request_report(_stats())

        for line in report.splitlines():
            self.assertNotIn("|", line)

    def test_the_report_opens_with_the_title_and_a_bullet(self):
        """The empty header of the table drew three blank lines and a rule."""
        lines = format_request_report(_stats()).splitlines()

        self.assertEqual(lines[0], "**Request `711f84f4`**")
        self.assertEqual(lines[1], "")
        self.assertTrue(lines[2].startswith("- **Duration**"), lines[2])
        for line in lines:
            self.assertNotEqual(line.strip(), "---")

    def test_the_pane_carries_no_icon_that_a_terminal_may_draw_narrow(self):
        """``⏱️`` is ``U+23F1 U+FE0F``: two cells for Rich, one for a font.

        A line that is a cell short draws the border of the pane a cell
        early, and the frame of the pane is torn -- the defect the
        information sign of the telemetry pane had on 2026-11-19.  The
        pane carries no variation selector at all, so no line of it can
        be a cell off.
        """
        report = format_request_report(_stats())

        self.assertNotIn("\ufe0f", report)
        # the icons of the panel stay in the panel
        self.assertNotIn("⏱️", report)
        self.assertNotIn("🛠️", report)
        self.assertNotIn("⚠️", report)


class TestTheRuleBetweenTheAnswerAndTheReport(unittest.TestCase):
    """The report follows the answer under a rule, and the rule has padding.

    A blank line alone was the whole of the separation, and the report of
    the request read as the last paragraph of the answer: the operator
    asked for a line between the two, with a little air around it.
    """

    ANSWER = "You are in the repository root."

    def test_the_rule_stands_between_the_answer_and_the_report(self):
        document = format_answer_with_report(self.ANSWER, _stats())

        self.assertTrue(document.startswith(self.ANSWER))
        self.assertIn(REQUEST_REPORT_SEPARATOR, document)
        self.assertLess(
            document.index(self.ANSWER), document.index(REQUEST_REPORT_SEPARATOR)
        )
        self.assertLess(
            document.index(REQUEST_REPORT_SEPARATOR),
            document.index("**Request `711f84f4`**"),
        )

    def test_the_padding_of_the_rule_is_one_blank_line_on_either_side(self):
        document = format_answer_with_report(self.ANSWER, _stats())

        self.assertIn(
            f"{self.ANSWER}\n\n{REQUEST_REPORT_SEPARATOR}\n\n**Request `711f84f4`**",
            document,
        )
        self.assertNotIn(f"{self.ANSWER}\n\n\n", document)

    def test_the_trailing_blanks_of_the_answer_do_not_lengthen_the_padding(self):
        document = format_answer_with_report(self.ANSWER + "\n\n\n", _stats())

        self.assertTrue(document.startswith(f"{self.ANSWER}\n\n-"), document[:40])

    def test_the_report_itself_still_carries_no_rule(self):
        """The rule is the separator of the document, not a row of the report."""
        report = format_request_report(_stats())

        for line in report.splitlines():
            self.assertNotEqual(line.strip(), REQUEST_REPORT_SEPARATOR)


class TestTheReportInTheDocumentPane(unittest.TestCase):
    def _app(self, response, stats):
        from components.tui.state_bridge import TuiState
        from components.tui.tui_app import TuiApp

        async def prompt_handler(**kwargs):
            return response, stats

        state = TuiState()
        app = TuiApp(
            agent=MagicMock(),
            prompt_handler_fn=prompt_handler,
            state=state,
            console=MagicMock(),
        )
        return app, state

    def test_the_answer_ends_with_the_report_of_the_request(self):
        app, state = self._app("You are in the repository root.", _stats())

        asyncio.run(app._execute_agent_query("show me current working directory"))

        self.assertTrue(state.markdown_content.startswith("You are in the repository root."))
        self.assertIn("Request `711f84f4`", state.markdown_content)
        self.assertIn("- **Duration** — 32.00s (32000ms)", state.markdown_content)
        # the answer comes first, the report after it
        self.assertLess(
            state.markdown_content.index("You are in the repository root."),
            state.markdown_content.index("Request `711f84f4`"),
        )
        # and a rule with a blank line on either side of it between them
        self.assertIn(
            "You are in the repository root.\n\n---\n\n**Request `711f84f4`**",
            state.markdown_content,
        )

    def test_a_run_without_stats_shows_the_answer_alone(self):
        app, state = self._app("You are in the repository root.", None)

        asyncio.run(app._execute_agent_query("show me current working directory"))

        self.assertEqual(state.markdown_content, "You are in the repository root.")


if __name__ == "__main__":
    unittest.main()
