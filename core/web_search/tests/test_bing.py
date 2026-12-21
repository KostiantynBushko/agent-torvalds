"""
The tests of the Bing provider - the page, and what it means.

The rules under test: a result page is read into raw facts, a page whose
list says *no results* is an empty answer, a page that carries neither is
a failure, the link is left wrapped for the engine to unwrap, and the
limit is not asked of an engine that ignores it.
"""

import pytest

from ..engine import WebSearchEngine
from ..model import SearchQuery
from ..provider import ProviderError
from ..providers.bing import (
    DEFAULT_ENDPOINT,
    BingProvider,
    parse_results,
    says_no_results,
)
from ..transport import HttpResponse, TransportError
from .fixtures import (
    BING_NO_RESULTS,
    BING_PAGE,
    BING_UNREADABLE,
    StubTransport,
    html_answer,
)


def a_provider(transport) -> BingProvider:
    """Build a provider over a transport.

    Args:
        transport: The transport.

    Returns:
        The provider.
    """
    return BingProvider(transport=transport)


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


def test_the_title_and_the_link_of_a_result_are_read():
    """A result is a title, a link and the words around it."""
    results = parse_results(BING_PAGE, DEFAULT_ENDPOINT)

    assert results is not None
    assert len(results) == 4
    assert results[0].title == "Welcome to Python.org"
    assert results[0].url.startswith("https://www.bing.com/ck/a?")


def test_the_highlight_of_the_match_is_text():
    """The engine marks the match with markup, and the title is text."""
    results = parse_results(BING_PAGE, DEFAULT_ENDPOINT)

    assert "<strong>" not in results[0].title
    assert results[0].title == "Welcome to Python.org"
    assert results[1].title == "A plain result"


def test_a_snippet_is_read_and_its_entities_are_decoded():
    """The words around the match are the engine's, and they are text."""
    results = parse_results(BING_PAGE, DEFAULT_ENDPOINT)

    assert results[0].snippet == (
        "The mission of the Python Software Foundation & its work."
    )


def test_a_result_without_a_snippet_does_not_borrow_the_one_below_it():
    """A missing paragraph is missing, not the next result's."""
    results = parse_results(BING_PAGE, DEFAULT_ENDPOINT)

    assert results[2].title == "No snippet here"
    assert results[2].snippet == ""
    assert results[3].snippet == "Fourth snippet."


def test_the_list_inside_a_result_does_not_end_the_result():
    """A block nests, and the ``li`` that ends it is the one it opened at."""
    results = parse_results(BING_PAGE, DEFAULT_ENDPOINT)

    assert results[3].title == "The fourth"
    titles = [result.title for result in results]
    assert "A link inside the result" not in titles


def test_the_favicon_anchor_above_a_title_is_not_a_result():
    """The anchor of the site is not the anchor of the page."""
    results = parse_results(BING_PAGE, DEFAULT_ENDPOINT)

    assert len(results) == 4
    assert all(result.title for result in results)


def test_a_page_whose_list_says_no_results_is_an_empty_answer():
    """The engine answered, and the answer is *nothing matched*."""
    assert parse_results(BING_NO_RESULTS, DEFAULT_ENDPOINT) == []


def test_the_letters_of_the_block_of_an_empty_answer_are_not_the_block():
    """Every result page carries ``b_no`` in its script, meaning nothing."""
    assert says_no_results(BING_UNREADABLE) is False
    assert says_no_results(BING_NO_RESULTS) is True
    assert parse_results(BING_UNREADABLE, DEFAULT_ENDPOINT) is None


def test_a_page_that_is_not_a_result_page_is_not_an_empty_answer():
    """A refusal served with 200 is a failure, not a search."""
    assert parse_results(BING_UNREADABLE, DEFAULT_ENDPOINT) is None


# ---------------------------------------------------------------------------
# The provider
# ---------------------------------------------------------------------------


def test_the_question_reaches_the_engine():
    """The provider asks what it was asked."""
    transport = StubTransport(default=html_answer(BING_PAGE))

    a_provider(transport).search(SearchQuery(text="a question"))

    assert transport.requests[0]["url"] == DEFAULT_ENDPOINT
    assert transport.last_params["q"] == "a question"


def test_the_language_of_the_query_reaches_the_engine():
    """The language is passed as the engine spells it."""
    transport = StubTransport(default=html_answer(BING_PAGE))

    a_provider(transport).search(
        SearchQuery(text="a question", language="DE")
    )

    assert transport.last_params["setlang"] == "de"


def test_a_query_without_a_language_does_not_send_one():
    """A preference nobody stated is not stated to the engine."""
    transport = StubTransport(default=html_answer(BING_PAGE))

    a_provider(transport).search(SearchQuery(text="a question"))

    assert "setlang" not in transport.last_params


def test_the_safe_search_of_the_query_reaches_the_engine():
    """The filter is the one the query asked for."""
    transport = StubTransport(default=html_answer(BING_PAGE))
    provider = a_provider(transport)

    provider.search(SearchQuery(text="a question", safe_search=True))
    provider.search(SearchQuery(text="a question", safe_search=False))

    assert transport.requests[0]["params"]["adlt"] == "strict"
    assert transport.requests[1]["params"]["adlt"] == "off"


def test_the_limit_is_not_asked_of_an_engine_that_ignores_it():
    """The page is the answer, and the engine of the module cuts the list.

    Measured: ``count=5`` is answered with ten blocks.  A parameter the
    engine ignores is a parameter this provider does not send.
    """
    transport = StubTransport(default=html_answer(BING_PAGE))

    a_provider(transport).search(SearchQuery(text="a question", limit=3))

    assert "count" not in transport.last_params


def test_the_region_is_not_asked_of_an_engine_that_stops_finding():
    """A market the caller only half states turns results into *no results*.

    Measured: ``mkt=de-DE`` was answered with a page that says there are
    no results for a query that has ten of them without it.  A region is
    therefore not sent at all, and the module docstring says so.
    """
    transport = StubTransport(default=html_answer(BING_PAGE))

    a_provider(transport).search(
        SearchQuery(text="a question", region="de-de")
    )

    assert "mkt" not in transport.last_params


def test_the_provider_reports_the_results_of_the_page():
    """The provider is the page, read."""
    transport = StubTransport(default=html_answer(BING_PAGE))

    results = a_provider(transport).search(SearchQuery(text="a question"))

    assert len(results) == 4


def test_an_error_status_is_a_failure_of_the_provider():
    """The engine did not answer the question."""
    transport = StubTransport(
        default=HttpResponse(url=DEFAULT_ENDPOINT, status=429, body="")
    )

    with pytest.raises(ProviderError, match="HTTP 429"):
        a_provider(transport).search(SearchQuery(text="a question"))


def test_a_page_that_cannot_be_read_at_all_is_a_failure_of_the_provider():
    """A page that is neither results nor an empty answer is a failure."""
    transport = StubTransport(default=html_answer(BING_UNREADABLE))

    with pytest.raises(ProviderError, match="not a result page"):
        a_provider(transport).search(SearchQuery(text="a question"))


def test_a_failure_of_the_wire_is_a_failure_of_the_provider():
    """The provider names itself in the failure."""
    transport = StubTransport(default=TransportError("connection refused"))

    with pytest.raises(ProviderError) as raised:
        a_provider(transport).search(SearchQuery(text="a question"))

    assert raised.value.provider == "bing"
    assert "connection refused" in raised.value.reason


# ---------------------------------------------------------------------------
# The whole path
# ---------------------------------------------------------------------------


def test_the_engine_unwraps_the_wrapper_of_the_engine():
    """The provider hands over what the engine gave; the engine unwraps it.

    The wrapper is a fact about the engine and not about the result, so
    it is :func:`core.web_search.normalize.unwrap_redirect` that takes
    the target out of it - and that is what a caller of the search sees.
    """
    transport = StubTransport(default=html_answer(BING_PAGE))
    engine = WebSearchEngine([BingProvider(transport=transport)], cache=None)

    response = engine.search("a question")

    assert response.providers == ("bing",)
    assert response.results[0].url == "https://www.python.org/"
    assert response.results[0].provider == "bing"
    assert all("bing.com" not in result.url for result in response.results)
