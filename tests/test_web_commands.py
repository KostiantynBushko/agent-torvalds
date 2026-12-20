"""
The console commands: the search and the session, without the model.

A console command is a test of the plumbing.  These hold the two of the web to
what a console command has to be: it never raises, a failure is a sentence the
operator can read, and the command that takes a query takes **the rest of the
line** and not its first word.

No network: the search of the toolkit is replaced through its own module, which
is the seam the handler imports it from.

Run with:
    pytest tests/test_web_commands.py -v
"""

from __future__ import annotations

import asyncio
import json

import pytest

from components.web_commands import WEB_COMMANDS, handle_web_command, is_web_command


def run(cmd: str) -> str:
    """Run a web command to completion.

    Args:
        cmd: The command line.

    Returns:
        The Markdown the console would print.
    """
    return asyncio.run(handle_web_command(cmd))


@pytest.fixture
def search_at(monkeypatch):
    """Replace the search of the toolkit, and answer an envelope.

    Returns:
        A function that installs the envelope to answer.
    """
    from toolkits.web_toolkit import tools as tools_module

    def _install(envelope: dict):
        monkeypatch.setattr(
            tools_module, "web_search", lambda *a, **k: json.dumps(envelope)
        )

    return _install


@pytest.fixture
def settings_at(monkeypatch):
    """Replace the settings and the tools the status command reads.

    Returns:
        A function that installs the settings and the tools.
    """
    from toolkits.web_toolkit import tools as tools_module

    def _install(settings, tools=None):
        monkeypatch.setattr(tools_module, "get_web_tools_settings", lambda: settings)
        if tools is not None:
            monkeypatch.setattr(tools_module, "current_web_tools", lambda: tools)

    return _install


class TestTheRecognition:
    """Which strings are the commands of this module."""

    @pytest.mark.parametrize(
        "cmd", ["\\web python 3.13", "\\web", "\\web-status", "\\WEB-STATUS"]
    )
    def test_the_two_commands_are_recognised(self, cmd):
        assert is_web_command(cmd) is True

    @pytest.mark.parametrize(
        "cmd", ["\\routers", "\\projects", "web python", "", "\\web-statusx"]
    )
    def test_nothing_else_is(self, cmd):
        assert is_web_command(cmd) is False

    def test_the_command_table_names_the_two(self):
        assert set(WEB_COMMANDS) == {"\\web", "\\web-status"}


class TestTheSearchCommand:
    """``\\web <query>`` - the pointers, as a table a human reads."""

    def test_the_results_are_rendered(self, search_at):
        search_at(
            {
                "ok": True,
                "query": {"text": "python", "limit": 5},
                "results": [
                    {
                        "rank": 1,
                        "title": "What's New In Python 3.13",
                        "url": "https://docs.python.org/3/whatsnew/3.13.html",
                        "snippet": "the words around the match",
                        "provider": "duckduckgo",
                        "score": None,
                    }
                ],
                "providers": ["duckduckgo"],
                "failed": [],
                "warnings": [],
                "duplicates_removed": 0,
                "elapsed_ms": 812.4,
                "cached": False,
                "truncated": False,
                "notice": "The results are pointers.",
            }
        )
        text = run("\\web python 3.13")
        assert "Web search - python 3.13" in text
        assert "What's New In Python 3.13" in text
        assert "https://docs.python.org/3/whatsnew/3.13.html" in text
        assert "duckduckgo" in text

    def test_the_query_is_the_whole_line_and_not_its_first_word(self, monkeypatch):
        seen = {}

        from toolkits.web_toolkit import tools as tools_module

        def capture(query, **kwargs):
            seen["query"] = query
            return json.dumps({"ok": True, "results": [], "providers": ["x"]})

        monkeypatch.setattr(tools_module, "web_search", capture)
        run("\\web the release date of python 3.13")
        assert seen["query"] == "the release date of python 3.13"

    def test_a_refusal_is_a_sentence_and_not_a_traceback(self, search_at):
        search_at(
            {
                "ok": False,
                "error": "SearchFailed",
                "message": "no search engine answered",
            }
        )
        text = run("\\web python")
        assert "did not answer" in text
        assert "SearchFailed" in text

    def test_an_empty_answer_says_it_is_an_answer(self, search_at):
        search_at({"ok": True, "results": [], "providers": ["duckduckgo"]})
        text = run("\\web nothing at all matches this")
        assert "No page matched" in text

    def test_no_query_prints_the_usage(self):
        assert "Usage:" in run("\\web")

    def test_a_broken_search_does_not_raise(self, monkeypatch):
        from toolkits.web_toolkit import tools as tools_module

        def explode(*args, **kwargs):
            raise RuntimeError("the engine died")

        monkeypatch.setattr(tools_module, "web_search", explode)
        text = run("\\web python")
        assert "failed" in text.lower()


class TestTheStatusCommand:
    """``\\web-status`` - what it is configured to do, and what the session holds."""

    def test_the_two_switches_and_the_budgets_are_reported(self, settings_at):
        from toolkits.web_toolkit import WebToolkitSettings

        settings_at(WebToolkitSettings(max_pages=7, max_chars=1234))
        text = run("\\web-status")
        assert "**Search:** on" in text
        assert "**Browser:** on" in text
        assert "1234 characters a page" in text
        assert "7 pages a session" in text

    def test_the_switches_when_they_are_off(self, settings_at):
        from toolkits.web_toolkit import WebToolkitSettings

        settings_at(WebToolkitSettings(search_enabled=False, browse_enabled=False))
        text = run("\\web-status")
        assert "**Search:** off" in text
        assert "**Browser:** off" in text
        assert "no web tool" in text

    def test_no_session_is_said_plainly(self, settings_at):
        from toolkits.web_toolkit import WebTools, WebToolkitSettings

        settings = WebToolkitSettings()
        settings_at(settings, WebTools(settings))
        text = run("\\web-status")
        assert "No session is open" in text

    def test_the_session_is_reported_when_one_is_open(self, settings_at):
        from core.web_browser.tests.fixtures import ARTICLE_HTML, page_of
        from toolkits.web_toolkit import WebTools, WebToolkitSettings

        class FakeFetcher:
            def fetch(self, url: str):
                return page_of(body=ARTICLE_HTML, final_url=url)

        settings = WebToolkitSettings()
        tools = WebTools(settings, fetcher=FakeFetcher())
        tools.open_page("https://example.com/notes")
        settings_at(settings, tools)

        text = run("\\web-status")
        assert "1 of 10 page(s) read, 9 left" in text
        assert "Notes on Reading" in text

    def test_the_pause_on_a_link_off_the_host_is_reported(self, settings_at):
        from toolkits.web_toolkit import WebToolkitSettings

        settings_at(WebToolkitSettings(follow_same_origin=False))
        assert "allowed by number" in run("\\web-status")


class TestTheRegistry:
    """The two commands are in the console's own table."""

    def test_the_specs_are_registered_under_the_web_category(self):
        from components.command_registry import COMMAND_SPECS

        web = {spec.name for spec in COMMAND_SPECS if spec.category == "Web"}
        assert web == {"\\web", "\\web-status"}

    def test_the_help_lists_them_under_a_heading_of_their_own(self):
        """A command the help does not list is a command nobody types."""
        from components.command_registry import HelpOptions, build_help_markdown

        md = build_help_markdown(HelpOptions(tui=True))
        assert "### Web" in md
        assert "\\web <query>" in md
        assert "\\web-status" in md

    def test_they_carry_a_feature_flag_that_is_allowed_by_default(self):
        from components.command_registry import COMMAND_SPECS, HelpOptions

        for spec in COMMAND_SPECS:
            if spec.category != "Web":
                continue
            assert spec.feature == "web"
            assert HelpOptions().allows(spec.feature) is True
            assert HelpOptions(web=False).allows(spec.feature) is False
