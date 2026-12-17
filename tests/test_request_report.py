"""The report of a request, at the end of the answer.

The CLI prints the report of the request as a Rich panel under the rule of
the answer.  The TUI showed the counters of the run in the telemetry pane
and never the report of the request: a run of the multi-window agent ended
with the answer and nothing that said what it had cost.

These tests pin the report to one list of rows, read by both windows, and
they prove that the document pane of the TUI carries it.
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
    RequestStats,
    ToolCallRecord,
    format_request_report,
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
        self.assertIn("⏱️ Duration", report)
        self.assertIn("32.00s (32000ms)", report)
        self.assertIn("🔁 LLM Calls", report)
        self.assertIn("| 🔁 LLM Calls | 2 |", report)
        self.assertIn("🔢 Tokens", report)
        self.assertIn("total=81742 (📥81486 📤256)", report)

    def test_it_names_the_tools_of_the_run(self):
        report = format_request_report(_stats())

        self.assertIn("🔧 Tools", report)
        self.assertIn("pwd", report)
        self.assertIn("🛠️ Tool Calls", report)
        self.assertIn("1 invocations", report)

    def test_a_run_without_tools_carries_no_tool_rows(self):
        report = format_request_report(_stats(tool_calls=[]))

        self.assertNotIn("🛠️ Tool Calls", report)
        # the report is still the report
        self.assertIn("🔁 LLM Calls", report)

    def test_the_errors_of_the_run_are_counted(self):
        report = format_request_report(_stats(errors=["connection refused"]))

        self.assertIn("⚠️ Errors", report)

    def test_the_panel_and_the_pane_read_the_same_rows(self):
        """One list of rows, so the two windows cannot drift."""
        stats = _stats()
        report = format_request_report(stats)

        rows = [row for row in request_report_rows(stats) if row[1] is not None]
        self.assertTrue(rows)
        for label, value in rows:
            self.assertIn(f"| {label} | {value} |", report)

    def test_the_blank_separator_of_the_panel_is_no_row_of_the_table(self):
        report = format_request_report(_stats())

        self.assertNotIn("|  |  |", report)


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
        self.assertIn("⏱️ Duration", state.markdown_content)
        # the answer comes first, the report after it
        self.assertLess(
            state.markdown_content.index("You are in the repository root."),
            state.markdown_content.index("Request `711f84f4`"),
        )

    def test_a_run_without_stats_shows_the_answer_alone(self):
        app, state = self._app("You are in the repository root.", None)

        asyncio.run(app._execute_agent_query("show me current working directory"))

        self.assertEqual(state.markdown_content, "You are in the repository root.")


if __name__ == "__main__":
    unittest.main()
