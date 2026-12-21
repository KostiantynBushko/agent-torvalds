"""The adapter: five tools over one session, and the two switches that remove them.

The tools of this toolkit are not independent.  A page opened by ``web_open_page``
is the page ``web_follow`` numbers, and the budget ``web_close`` resets is the
budget all of them spend - so the object behind them is one object, and this
suite holds the adapter to it.

The switches are tested here too, because "off means off" is a promise of the
adapter and not of the settings: the list it returns is what the retriever
indexes and what the menu shows, so an empty list is the whole of "the agent
behaves exactly as it did before this toolkit existed".
"""

from __future__ import annotations

import json

import pytest

from core.web_browser.tests.fixtures import ARTICLE_HTML, PLAIN_HTML

from .. import tools as tools_module
from ..agent_web_toolkit import get_all_tools, get_web_tools
from ..settings import WebToolkitSettings
from ..tools import WebTools

NOTES = "https://example.com/notes"
ARCHIVE = "https://example.com/archive?page=2"

#: The five names, in the order the menu lists them.
EXPECTED_NAMES = ["web_search", "web_open_page", "web_follow", "web_back", "web_close"]


class FakeEngine:
    """An engine that answers one fixed response."""

    def search(self, query):
        """Answer one query.

        Args:
            query: The query.

        Returns:
            A response with no results.
        """
        from core.web_search import SearchQuery, SearchResponse

        return SearchResponse(query=SearchQuery(text=query.text, limit=query.limit))


class FakeFetcher:
    """A fetcher that answers from a table."""

    def __init__(self) -> None:
        """Build the fetcher."""
        from core.web_browser.tests.fixtures import page_of

        self._page_of = page_of

    def fetch(self, url: str):
        """Answer one URL.

        Args:
            url: The URL asked for.

        Returns:
            The page.
        """
        body = ARTICLE_HTML if "notes" in url else PLAIN_HTML
        return self._page_of(body=body, final_url=url)


@pytest.fixture
def installed():
    """Install settings and one set of tools for the process, and clean up after.

    The adapter reads the settings of the process once, so a test that wants
    another configuration has to say so through
    :func:`toolkits.web_toolkit.tools.reset_settings` - the seam the toolkit
    offers for exactly this.

    Returns:
        A function that installs a configuration and answers the tools.
    """

    def _install(settings: WebToolkitSettings) -> WebTools:
        tools_module.reset_settings()
        tools_module._SETTINGS = settings
        tools_module._TOOLS = WebTools(
            settings, engine=FakeEngine(), fetcher=FakeFetcher()
        )
        return tools_module._TOOLS

    try:
        yield _install
    finally:
        tools_module.reset_settings()


class TestTheSwitches:
    """Two switches, and the list the retriever gets is the whole of them."""

    def test_both_on_gives_the_five_tools(self, installed):
        installed(WebToolkitSettings())
        assert [tool.metadata.name for tool in get_all_tools()] == EXPECTED_NAMES

    def test_the_search_off_leaves_the_four_of_the_reader(self, installed):
        installed(WebToolkitSettings(search_enabled=False))
        names = [tool.metadata.name for tool in get_all_tools()]
        assert names == ["web_open_page", "web_follow", "web_back", "web_close"]

    def test_the_browser_off_leaves_the_search_alone(self, installed):
        installed(WebToolkitSettings(browse_enabled=False))
        assert [tool.metadata.name for tool in get_all_tools()] == ["web_search"]

    def test_both_off_gives_nothing_at_all(self, installed):
        """The contract the RAG toolkit keeps: off is the agent it was before."""
        installed(WebToolkitSettings(search_enabled=False, browse_enabled=False))
        assert get_all_tools() == []

    def test_the_two_names_of_the_adapter_answer_the_same_list(self, installed):
        installed(WebToolkitSettings())
        assert [t.metadata.name for t in get_web_tools()] == [
            t.metadata.name for t in get_all_tools()
        ]

    def test_every_tool_carries_the_web_category(self, installed):
        installed(WebToolkitSettings())
        for tool in get_all_tools():
            assert "Category: Web" in tool.metadata.description, tool.metadata.name

    def test_every_description_names_the_task(self, installed):
        """Each one opens with the task and not with the mechanism."""
        installed(WebToolkitSettings())
        for tool in get_all_tools():
            description = tool.metadata.description
            assert len(description) > 40, tool.metadata.name
            assert description.lower().startswith(
                ("search", "fetch", "follow", "return", "close")
            ), tool.metadata.name


class TestTheOneSession:
    """Five tools, one session: the page one opened is the page the other reads."""

    def test_open_then_follow_then_back_walks_one_session(self, installed):
        installed(WebToolkitSettings())
        opened = json.loads(tools_module.web_open_page(NOTES))
        assert opened["session"] == {"pages_read": 1, "pages_left": 9, "current": 1}

        wanted = next(
            t["id"] for t in opened["targets"] if t["url"] and "/archive?page=2" in t["url"]
        )
        followed = json.loads(tools_module.web_follow(wanted))
        assert followed["session"] == {"pages_read": 2, "pages_left": 8, "current": 2}

        back = json.loads(tools_module.web_back())
        assert back["session"] == {"pages_read": 2, "pages_left": 8, "current": 1}
        assert back["title"] == opened["title"]

    def test_close_resets_the_budget_all_of_them_spend(self, installed):
        installed(WebToolkitSettings(max_pages=1))
        tools_module.web_open_page(NOTES)
        refused = json.loads(tools_module.web_open_page(ARCHIVE))
        assert refused["error"] == "BudgetExhausted"

        closed = json.loads(tools_module.web_close())
        assert closed["ok"] is True
        assert closed["session"]["pages_left"] == 1

        allowed = json.loads(tools_module.web_open_page(ARCHIVE))
        assert allowed["ok"] is True

    def test_the_session_of_the_process_survives_between_calls(self, installed):
        tools = installed(WebToolkitSettings())
        tools_module.web_open_page(NOTES)
        tools_module.web_open_page(ARCHIVE)
        assert tools.session.pages_read == 2
        assert tools.session.history == (NOTES, ARCHIVE)

    def test_reset_settings_forgets_the_tools_and_the_session(self, installed):
        installed(WebToolkitSettings())
        tools_module.web_open_page(NOTES)
        tools_module.reset_settings()
        assert tools_module._TOOLS is None
        assert tools_module._SETTINGS is None
