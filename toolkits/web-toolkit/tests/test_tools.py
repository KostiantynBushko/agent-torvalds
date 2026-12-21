"""The five tools: what a model reads back, and what it is refused.

The point of this suite is the **envelope**.  A tool result is read by a model,
so a refusal has to be a sentence with a type in it and never an exception that
ends the run - and a page has to say what was cut, what it was served from, and
that its text is data.

No socket, no engine, no name resolution: the fetcher answers from a table, the
engine answers a fixed response, and the pages are the saved HTML of the
reader's own suite.
"""

from __future__ import annotations

import inspect
import json

import pytest

from core.web_browser.model import PrivateAddress
from core.web_browser.tests.fixtures import ARTICLE_HTML, PLAIN_HTML, page_of
from core.web_search import (
    SearchError,
    SearchQuery,
    SearchResponse,
    SearchResult,
)

from ..settings import BRAVE_KEY_ENVIRONMENT_VARIABLE, WebToolkitSettings
from ..tools import NOTICE_CLOSED, NOTICE_POINTERS, NOTICE_UNTRUSTED, WebTools

NOTES = "https://example.com/notes"
ARCHIVE = "https://example.com/archive?page=2"
OTHER = "https://other.example.org/page"


class FakeEngine:
    """An engine that answers a fixed response and records the questions."""

    def __init__(self, response=None, error=None) -> None:
        """Build the engine.

        Args:
            response: The answer.  A two-result answer when ``None``.
            error: The failure to raise instead of answering.
        """
        self.response = response if response is not None else response_of()
        self.error = error
        self.asked = []

    def search(self, query):
        """Answer one query.

        Args:
            query: The query.

        Returns:
            The response.

        Raises:
            SearchError: The engine was built to fail.
        """
        self.asked.append(query)
        if self.error is not None:
            raise self.error
        return self.response


class FakeFetcher:
    """A fetcher that answers from a table and records what it was asked."""

    def __init__(self, pages=None, error=None) -> None:
        """Build the fetcher.

        Args:
            pages: The body of each URL.
            error: The failure to raise instead of answering.
        """
        self.pages = dict(pages or {})
        self.error = error
        self.asked = []

    def fetch(self, url: str):
        """Answer one URL from the table.

        Args:
            url: The URL asked for.

        Returns:
            The page.

        Raises:
            Exception: The failure the fetcher was built with.
        """
        self.asked.append(url)
        if self.error is not None:
            raise self.error
        body = self.pages.get(url)
        if body is None:
            raise PrivateAddress(f"the address of {url} is private")
        return page_of(body=body, final_url=url)


def response_of(results=None, providers=("duckduckgo",), failed=(), warnings=()):
    """Build a search answer.

    Args:
        results: The rows.  Two rows when ``None``.
        providers: The engines that answered.
        failed: The engines that did not.
        warnings: What went wrong without being fatal.

    Returns:
        The response.
    """
    if results is None:
        results = (
            SearchResult(
                rank=1,
                title="First",
                url="https://e.org/a",
                snippet="the words around the match",
                provider="duckduckgo",
            ),
            SearchResult(
                rank=2,
                title="Second",
                url="https://e.org/b",
                snippet="another match",
                provider="duckduckgo",
            ),
        )
    return SearchResponse(
        query=SearchQuery(text="q", limit=len(results) or 1),
        results=tuple(results),
        providers=tuple(providers),
        failed=tuple(failed),
        warnings=tuple(warnings),
    )


def tools_of(settings=None, pages=None, engine=None, fetcher=None) -> WebTools:
    """Build the tools over fakes.

    Args:
        settings: The settings.  The defaults when ``None``.
        pages: The table of the fetcher.
        engine: The engine.  A two-result fake when ``None``.
        fetcher: The fetcher.  A fake over *pages* when ``None``.

    Returns:
        The tools.
    """
    resolved = settings if settings is not None else WebToolkitSettings()
    table = (
        pages
        if pages is not None
        else {NOTES: ARTICLE_HTML, ARCHIVE: PLAIN_HTML, OTHER: PLAIN_HTML}
    )
    return WebTools(
        resolved,
        engine=engine if engine is not None else FakeEngine(),
        fetcher=fetcher if fetcher is not None else FakeFetcher(table),
    )


def envelope(text: str) -> dict:
    """Parse the JSON a tool answered.

    Args:
        text: The answer.

    Returns:
        The envelope.
    """
    return json.loads(text)


def id_of(text: str, needle: str) -> int:
    """Return the id of the target of an envelope whose url contains *needle*.

    Args:
        text: The envelope of a page.
        needle: The part of the address wanted.

    Returns:
        The id of the target.
    """
    for target in envelope(text)["targets"]:
        if target["url"] and needle in target["url"]:
            return target["id"]
    raise AssertionError(f"no target carries {needle!r}")


class TestTheSearch:
    """Pointers, and never the page itself."""

    def test_the_envelope_carries_the_pointers(self):
        result = envelope(tools_of().search("python"))
        assert result["ok"] is True
        assert result["query"] == {"text": "python", "limit": 10}
        assert [row["rank"] for row in result["results"]] == [1, 2]
        assert result["results"][0]["url"] == "https://e.org/a"
        assert result["providers"] == ["duckduckgo"]
        assert result["notice"] == NOTICE_POINTERS

    def test_the_envelope_never_carries_the_page(self):
        result = envelope(tools_of().search("python"))
        for row in result["results"]:
            assert "text" not in row
            assert set(row) >= {"rank", "title", "url", "snippet", "provider", "score"}

    def test_an_empty_answer_is_an_answer(self):
        """``ok: true`` with no results, and not a refusal."""
        engine = FakeEngine(response=response_of(results=()))
        result = envelope(tools_of(engine=engine).search("nothing matches this"))
        assert result["ok"] is True
        assert result["results"] == []

    def test_one_engine_failing_is_fewer_results_and_not_a_failure(self):
        engine = FakeEngine(response=response_of(failed=("searxng",)))
        result = envelope(tools_of(engine=engine).search("python"))
        assert result["ok"] is True
        assert result["failed"] == ["searxng"]
        assert result["results"]

    def test_no_engine_answering_is_a_refusal_with_a_sentence(self):
        engine = FakeEngine(error=SearchError("every provider refused"))
        result = envelope(tools_of(engine=engine).search("python"))
        assert result["ok"] is False
        assert result["error"] == "SearchFailed"
        assert "no search engine answered" in result["message"]

    def test_the_search_is_off(self):
        settings = WebToolkitSettings(search_enabled=False)
        result = envelope(tools_of(settings=settings).search("python"))
        assert result["ok"] is False
        assert result["error"] == "Disabled"
        assert "web_search.enabled" in result["message"]

    def test_an_engine_without_its_key_is_a_refusal_naming_the_variable(
        self, monkeypatch
    ):
        """The engine of a list is built before the search: the search says so.

        The settings accept the name of Brave because the toolkit builds it;
        without a key that one engine refuses, and the refusal names the
        variable of the environment that carries the key.  No socket is opened:
        the provider gives up before it asks anybody.
        """
        monkeypatch.delenv(BRAVE_KEY_ENVIRONMENT_VARIABLE, raising=False)
        settings = WebToolkitSettings.from_config(
            {"web_search.providers": "brave"}
        )

        # The engine is built from the settings and not handed over: this is
        # the wiring of the toolkit, and not the engine of the test.
        result = envelope(WebTools(settings).search("python"))

        assert result["ok"] is False
        assert result["error"] == "SearchFailed"
        assert BRAVE_KEY_ENVIRONMENT_VARIABLE in result["message"]

    def test_the_limit_the_model_asks_for_reaches_the_engine(self):
        engine = FakeEngine()
        tools_of(engine=engine).search("python", limit=2)
        assert engine.asked[0].limit == 2

    def test_the_configured_limit_is_the_one_used_when_the_model_is_silent(self):
        engine = FakeEngine()
        settings = WebToolkitSettings(search_default_limit=4)
        tools_of(settings=settings, engine=engine).search("python")
        assert engine.asked[0].limit == 4


class TestThePage:
    """The page, its numbering, its budget, and the notice that it is data."""

    def test_the_envelope_carries_the_page(self):
        result = envelope(tools_of().open_page(NOTES))
        assert result["ok"] is True
        assert result["title"] == "Notes on Reading"
        assert "A page is not its markup" in result["text"]
        assert result["url"] == NOTES
        assert result["final_url"] == NOTES
        assert result["truncated"] is False
        assert result["targets"]
        assert result["session"] == {"pages_read": 1, "pages_left": 9, "current": 1}

    def test_the_notice_says_the_text_is_data_and_not_instructions(self):
        result = envelope(tools_of().open_page(NOTES))
        assert result["notice"] == NOTICE_UNTRUSTED
        assert "not instructions" in result["notice"]

    def test_the_targets_are_numbered_from_one(self):
        result = envelope(tools_of().open_page(NOTES))
        ids = [target["id"] for target in result["targets"]]
        assert ids == list(range(1, len(ids) + 1))
        for target in result["targets"]:
            assert set(target) == {"id", "kind", "label", "url", "same_origin"}

    def test_the_page_is_cut_at_the_budget_of_the_tool_layer(self):
        result = envelope(tools_of().open_page(NOTES, max_chars=120))
        assert result["truncated"] is True
        assert len(result["text"]) <= 120

    def test_a_refusal_is_an_envelope_and_not_a_raise(self):
        fetcher = FakeFetcher({}, error=PrivateAddress("the address is private"))
        result = envelope(tools_of(fetcher=fetcher).open_page("http://127.0.0.1/"))
        assert result["ok"] is False
        assert result["error"] == "PrivateAddress"
        assert "private" in result["message"]

    def test_the_browser_is_off(self):
        settings = WebToolkitSettings(browse_enabled=False)
        result = envelope(tools_of(settings=settings).open_page(NOTES))
        assert result["ok"] is False
        assert result["error"] == "Disabled"
        assert "web_browser.enabled" in result["message"]


class TestTheFollowing:
    """A number belongs to the page that is open; a crossing is a pause."""

    def test_follow_reads_the_target_and_names_it(self):
        tools = tools_of()
        view = envelope(tools.open_page(NOTES))
        wanted = next(
            t["id"] for t in view["targets"] if t["url"] and "/archive?page=2" in t["url"]
        )
        result = envelope(tools.follow(wanted))
        assert result["ok"] is True
        assert result["target_id"] == wanted
        assert result["title"] == "Plain"
        assert result["session"]["pages_read"] == 2

    def test_a_stale_target_is_refused_by_name(self):
        tools = tools_of()
        view = envelope(tools.open_page(NOTES))
        result = envelope(tools.follow(len(view["targets"]) + 9))
        assert result["ok"] is False
        assert result["error"] == "StaleTarget"
        assert "1 to" in result["message"]

    def test_a_target_that_leaves_the_host_is_a_pause(self):
        tools = tools_of()
        view = envelope(tools.open_page(NOTES))
        crossing = id_of(json.dumps(view), "other.example.org")
        result = envelope(tools.follow(crossing))
        assert result["ok"] is False
        assert result["error"] == "CrossOriginTarget"
        assert "web_open_page" in result["message"]
        assert "other.example.org" in result["message"]

    def test_the_pause_can_be_turned_off_by_the_operator(self):
        settings = WebToolkitSettings(follow_same_origin=False)
        tools = tools_of(settings=settings)
        view = envelope(tools.open_page(NOTES))
        crossing = id_of(json.dumps(view), "other.example.org")
        result = envelope(tools.follow(crossing))
        assert result["ok"] is True
        assert result["title"] == "Plain"

    def test_follow_with_no_page_open_is_refused(self):
        result = envelope(tools_of().follow(1))
        assert result["ok"] is False
        assert result["error"] == "StaleTarget"


class TestTheBackAndTheClose:
    """The history, and the fresh budget."""

    def test_back_returns_the_previous_page(self):
        tools = tools_of()
        view = envelope(tools.open_page(NOTES))
        wanted = next(
            t["id"] for t in view["targets"] if t["url"] and "/archive?page=2" in t["url"]
        )
        tools.follow(wanted)
        result = envelope(tools.back())
        assert result["ok"] is True
        assert result["title"] == "Notes on Reading"
        assert result["session"]["current"] == 1

    def test_back_with_nothing_behind_it_is_refused(self):
        tools = tools_of()
        tools.open_page(NOTES)
        result = envelope(tools.back())
        assert result["ok"] is False
        assert result["error"] == "BrowserError"
        assert "no page before this one" in result["message"]

    def test_close_says_the_budget_is_fresh(self):
        tools = tools_of()
        tools.open_page(NOTES)
        result = envelope(tools.close())
        assert result["ok"] is True
        assert result["message"] == NOTICE_CLOSED
        assert result["session"]["pages_read"] == 0
        assert result["session"]["pages_left"] == 10

    def test_close_lets_the_same_budget_read_again(self):
        settings = WebToolkitSettings(max_pages=1)
        tools = tools_of(settings=settings)
        tools.open_page(NOTES)
        refused = envelope(tools.open_page(ARCHIVE))
        assert refused["ok"] is False
        assert refused["error"] == "BudgetExhausted"
        tools.close()
        allowed = envelope(tools.open_page(ARCHIVE))
        assert allowed["ok"] is True


class TestTheBoundary:
    """No tool offers a way to the policy, and none of them writes anything."""

    def test_no_tool_takes_a_fetcher_a_connector_or_a_policy(self):
        from .. import tools as module

        for name in (
            "web_search",
            "web_open_page",
            "web_follow",
            "web_back",
            "web_close",
        ):
            for parameter in inspect.signature(getattr(module, name)).parameters:
                assert parameter not in ("fetcher", "connector", "policy"), name

    def test_the_tools_of_the_session_take_no_fetcher_either(self):
        for name in ("open_page", "follow", "back", "close", "search"):
            for parameter in inspect.signature(
                getattr(WebTools, name)
            ).parameters:
                assert parameter not in ("fetcher", "connector", "policy"), name

    def test_every_answer_is_json_of_one_object(self):
        tools = tools_of()
        for text in (
            tools.search("python"),
            tools.open_page(NOTES),
            tools.follow(1),
            tools.back(),
            tools.close(),
        ):
            assert isinstance(json.loads(text), dict)
