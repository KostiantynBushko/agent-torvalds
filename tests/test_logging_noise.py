"""
The log is not filled with the debug entries of the parser.

The operator asked for it on 2026-12-04 (issue #130): the log file was
almost nothing but the same line, over and over.

    entering fence: StateBlock(line=15,level=2,tokens=18), 15, 52, False
    entering blockquote: StateBlock(line=15,level=2,tokens=18), 15, 52, False

``markdown-it-py`` writes a DEBUG line for every block rule it tries,
and the TUI renders the document pane on every frame — so the count of
those lines grew with the count of the frames, and not with the amount
of work the agent did.  Across the live log and its five generations,
759,598 of 776,554 lines were ``entering`` lines, and the log rotated
every minute.

What is pinned here:

- the level of the ``markdown_it`` tree is lowered to ``WARNING``;
- the children of that tree inherit it — the parent covers them all;
- the level of the **root** logger is untouched: the debug of the agent
  is still written;
- the parser writes no ``entering`` line any more, at the DEBUG level;
- the third-party level is **capped by the root level** — a library
  that was set to WARNING must not print a warning under
  ``--log-level ERROR``;
- the level is a **setting of the configuration file**, so the operator
  can turn the trace of a library back on when that library is the
  thing being debugged;
- **both** orchestrators apply the fix in ``configure_logging()`` — the
  function is called twice in each of them, and the second call must
  not undo the first.

Run with:
    pytest tests/test_logging_noise.py -v
"""
import importlib.util
import io
import logging
import sys
import unittest
from pathlib import Path

# Ensure the repository root is on the path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.third_party_logging import (  # noqa: E402
    THIRD_PARTY_LOGGERS,
    quiet_third_party_loggers,
)


#: The logger of the parser, and the children that carry the noise.
PARSER_LOGGER = "markdown_it"
PARSER_CHILDREN = (
    "markdown_it.rules_block.paragraph",
    "markdown_it.rules_block.fence",
    "markdown_it.rules_block.list",
    "markdown_it.rules_block.blockquote",
)

#: The HTTP client under the model server.  It writes one INFO line for
#: every request, so it is in the log at the **default** level.
HTTP_LOGGER = "httpx"


def _load_orchestrator(filename: str, module_name: str):
    """Load an orchestrator as a module — its filename is not importable."""
    path = ROOT / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class LoggingNoiseTestCase(unittest.TestCase):
    """The base that restores the logging state it touches."""

    def setUp(self):
        self._root = logging.getLogger()
        self._root_handlers = self._root.handlers[:]
        self._root_level = self._root.level
        self._levels = {
            name: logging.getLogger(name).level
            for name in (PARSER_LOGGER, HTTP_LOGGER, *PARSER_CHILDREN)
        }

    def tearDown(self):
        self._root.handlers = self._root_handlers
        self._root.setLevel(self._root_level)
        for name, level in self._levels.items():
            logging.getLogger(name).setLevel(level)


class TestTheParserIsLowered(LoggingNoiseTestCase):
    """The level of the parser is lowered, and the root keeps its own."""

    def test_the_parser_is_in_the_list_of_the_third_party_loggers(self):
        self.assertIn(PARSER_LOGGER, THIRD_PARTY_LOGGERS)

    def test_the_parser_is_lowered_to_warning(self):
        quiet_third_party_loggers()
        self.assertEqual(
            logging.getLogger(PARSER_LOGGER).level,
            logging.WARNING,
        )

    def test_the_children_of_the_parser_inherit_the_level(self):
        """The parent covers every child — the rules of the blocks."""
        quiet_third_party_loggers()
        for name in PARSER_CHILDREN:
            with self.subTest(logger=name):
                self.assertEqual(
                    logging.getLogger(name).getEffectiveLevel(),
                    logging.WARNING,
                )

    def test_the_root_logger_keeps_its_level(self):
        """The debug of the agent is still what the operator asked for."""
        self._root.setLevel(logging.DEBUG)
        quiet_third_party_loggers()
        self.assertEqual(self._root.level, logging.DEBUG)

    def test_the_debug_of_the_agent_still_flows(self):
        """The fix takes the parser away, not the agent."""
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        self._root.handlers = [handler]
        self._root.setLevel(logging.DEBUG)
        try:
            quiet_third_party_loggers()
            logging.getLogger("agent-torvalds").debug("the agent is alive")
            self.assertIn("the agent is alive", stream.getvalue())
        finally:
            self._root.handlers = []

    def test_the_call_is_idempotent(self):
        """It is made by every call of configure_logging()."""
        quiet_third_party_loggers()
        quiet_third_party_loggers()
        self.assertEqual(
            logging.getLogger(PARSER_LOGGER).level,
            logging.WARNING,
        )


class TestTheHttpClientIsLowered(LoggingNoiseTestCase):
    """The HTTP client writes a line for every request — at INFO."""

    def test_the_http_client_is_in_the_list(self):
        self.assertIn(HTTP_LOGGER, THIRD_PARTY_LOGGERS)

    def test_the_http_client_is_lowered_to_warning(self):
        quiet_third_party_loggers()
        self.assertEqual(
            logging.getLogger(HTTP_LOGGER).level,
            logging.WARNING,
        )

    def test_the_http_client_writes_no_line_at_the_default_level(self):
        """One line per model call, with no flag asked for."""
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter("%(name)s: %(message)s"))
        self._root.handlers = [handler]
        self._root.setLevel(logging.INFO)
        try:
            quiet_third_party_loggers()
            logging.getLogger(HTTP_LOGGER).info(
                'HTTP Request: POST http://localhost:11434/api/chat "200 OK"'
            )
            self.assertEqual(stream.getvalue(), "")
        finally:
            self._root.handlers = []


class TestTheLevelIsCappedByTheRoot(LoggingNoiseTestCase):
    """The libraries never speak louder than the agent itself."""

    def test_the_level_of_the_root_is_not_undermined(self):
        """A library set to WARNING must not print under --log-level ERROR.

        The level of a parent does not filter the records that reach it:
        a record is filtered by the level of the logger that **emitted**
        it.  Without the cap, the operator asks for ERROR and gets a
        warning.
        """
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter("%(name)s:%(levelname)s"))
        self._root.handlers = [handler]
        self._root.setLevel(logging.ERROR)
        try:
            quiet_third_party_loggers()
            logging.getLogger(HTTP_LOGGER).warning("a warning from httpx")
            self.assertEqual(stream.getvalue(), "")
        finally:
            self._root.handlers = []

    def test_the_cap_does_not_lower_the_level_below_the_root(self):
        """The third-party level is never more verbose than the root."""
        self._root.setLevel(logging.DEBUG)
        quiet_third_party_loggers()
        self.assertEqual(
            logging.getLogger(PARSER_LOGGER).level,
            logging.WARNING,
        )

    def test_a_root_at_error_wins_over_the_configured_level(self):
        self._root.setLevel(logging.ERROR)
        quiet_third_party_loggers()
        self.assertEqual(
            logging.getLogger(PARSER_LOGGER).level,
            logging.ERROR,
        )


class TestTheLevelIsASetting(LoggingNoiseTestCase):
    """The operator can turn the trace of a library back on."""

    def test_the_setting_exists(self):
        from components.config import SETTINGS

        keys = [s.key for s in SETTINGS]
        self.assertIn("logging.third_party_level", keys)

    def test_the_default_is_warning(self):
        from components.config import SETTINGS

        setting = next(
            s for s in SETTINGS if s.key == "logging.third_party_level"
        )
        self.assertEqual(setting.default, "WARNING")

    def test_the_environment_variable_turns_the_trace_back_on(self):
        """The operator debugs a library with the variable alone."""
        import os

        from components.config import Config

        saved = os.environ.get("TORVALDS_LOG_THIRD_PARTY_LEVEL")
        os.environ["TORVALDS_LOG_THIRD_PARTY_LEVEL"] = "DEBUG"
        try:
            config = Config(
                path=Path(os.devnull),
                environ=dict(os.environ),
            )
            self.assertEqual(config.get("logging.third_party_level"), "DEBUG")
        finally:
            if saved is None:
                os.environ.pop("TORVALDS_LOG_THIRD_PARTY_LEVEL", None)
            else:
                os.environ["TORVALDS_LOG_THIRD_PARTY_LEVEL"] = saved

    def test_an_explicit_level_is_honoured(self):
        """The caller may pass the level instead of the file."""
        self._root.setLevel(logging.DEBUG)
        quiet_third_party_loggers(logging.INFO)
        self.assertEqual(
            logging.getLogger(PARSER_LOGGER).level,
            logging.INFO,
        )


class TestTheParserIsSilent(LoggingNoiseTestCase):
    """The parser writes no ``entering`` line any more."""

    def _render_and_count(self) -> int:
        """Render a document through rich and count the ``entering`` lines."""
        from rich.console import Console
        from rich.markdown import Markdown

        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter("%(name)s: %(message)s"))

        self._root.handlers = [handler]
        self._root.setLevel(logging.DEBUG)
        try:
            console = Console(file=io.StringIO(), width=80)
            console.print(
                Markdown(
                    "# The answer\n\nSome **bold** text.\n\n"
                    "- one\n- two\n\n> a quote\n"
                )
            )
        finally:
            self._root.handlers = []

        return sum(
            1 for line in stream.getvalue().splitlines() if ": entering " in line
        )

    def test_the_parser_writes_no_entering_line(self):
        quiet_third_party_loggers()
        self.assertEqual(self._render_and_count(), 0)

    def test_the_parser_wrote_entering_lines_before_the_fix(self):
        """The check is tested against the defect it holds.

        A check that has never failed proves nothing, so the parser is
        put back the way it was, and the noise must come back.
        """
        logging.getLogger(PARSER_LOGGER).setLevel(logging.NOTSET)
        for name in PARSER_CHILDREN:
            logging.getLogger(name).setLevel(logging.NOTSET)
        self.assertGreater(
            self._render_and_count(),
            0,
            "the parser writes no 'entering' line at all — the defect this "
            "test holds is not the one that was reported",
        )


class TestTheOrchestratorsApplyTheFix(LoggingNoiseTestCase):
    """Both orchestrators lower the third-party loggers in ``configure_logging()``."""

    ORCHESTRATORS = (
        ("agent-torvalds.py", "agent_torvalds_under_test"),
        ("agent-torvalds-mw.py", "agent_torvalds_mw_under_test"),
    )

    def _orchestrator(self, filename: str, module_name: str):
        return _load_orchestrator(filename, module_name)

    def test_the_classic_orchestrator_lowers_the_parser(self):
        module = self._orchestrator(*self.ORCHESTRATORS[0])
        logging.getLogger(PARSER_LOGGER).setLevel(logging.NOTSET)
        module.configure_logging("DEBUG")
        self.assertEqual(
            logging.getLogger(PARSER_LOGGER).level,
            logging.WARNING,
        )

    def test_the_multi_window_orchestrator_lowers_the_parser(self):
        module = self._orchestrator(*self.ORCHESTRATORS[1])
        logging.getLogger(PARSER_LOGGER).setLevel(logging.NOTSET)
        module.configure_logging("DEBUG")
        self.assertEqual(
            logging.getLogger(PARSER_LOGGER).level,
            logging.WARNING,
        )

    def test_the_second_call_keeps_the_parser_lowered(self):
        """configure_logging() is called twice — the second call must not undo it."""
        module = self._orchestrator(*self.ORCHESTRATORS[0])
        module.configure_logging("DEBUG")
        module.configure_logging("DEBUG")
        self.assertEqual(
            logging.getLogger(PARSER_LOGGER).level,
            logging.WARNING,
        )

    def test_the_root_logger_still_takes_the_level_of_the_operator(self):
        module = self._orchestrator(*self.ORCHESTRATORS[0])
        module.configure_logging("DEBUG")
        self.assertEqual(self._root.level, logging.DEBUG)


if __name__ == "__main__":
    unittest.main()
