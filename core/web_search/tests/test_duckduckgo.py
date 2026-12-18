"""
The tests of the DuckDuckGo provider - the page, and what it means.

The rules under test: a result page is read into raw facts, a page that
says *no results* is an empty answer, a page that is neither is a
failure, and a failure of the wire is reported by the provider.
"""

import pytest

from ..model import SearchQuery
from ..provider import ProviderError
from ..providers.duckduckgo import (
    DEFAULT_ENDPOINT,
    DuckDuckGoProvider,
    is_a_challenge,
    parse_results,
)
from ..transport import HttpResponse, TransportError
from .fixtures import (
    DUCKDUCKGO_CHALLENGE,
    DUCKDUCKGO_NO_RESULTS,
    DUCKDUCKGO_PAGE,
    DUCKDUCKGO_WALL,
    StubTransport,
    html_answer,
)


def a_provider(transport) -> DuckDuckGoProvider:
    """Build a provider over a transport.

    Args:
        transport: The transport.

    Returns:
        The provider.
    """
    return DuckDuckGoProvider(transport=transport)


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


def test_the_title_and_the_link_of_a_result_are_read():
    """A result is a title, a link and the words around it."""
    results = parse_results(DUCKDUCKGO_PAGE, DEFAULT_ENDPOINT)

    assert results is not None
    assert len(results) == 4
    assert results[0].title == "Settings \u2014 SearXNG"
    assert results[0].url.startswith("https://duckduckgo.com/l/?")


def test_the_entities_of_a_title_are_read():
    """The engine escapes what it shows."""
    results = parse_results(DUCKDUCKGO_PAGE, DEFAULT_ENDPOINT)

    assert "\u2014" in results[0].title
    assert "&mdash;" not in results[0].title


def test_a_snippet_is_read_and_its_markup_is_gone():
    """The highlight of the engine is markup, and it is not text."""
    results = parse_results(DUCKDUCKGO_PAGE, DEFAULT_ENDPOINT)

    assert results[0].snippet == "The format of the answer & the engines."
    assert results[1].snippet == "Second snippet."


def test_a_result_without_a_snippet_borrows_the_one_below_it():
    """A missing snippet is missing, not the next result's."""
    results = parse_results(DUCKDUCKGO_PAGE, DEFAULT_ENDPOINT)

    assert results[2].title == "No snippet here"
    assert results[2].snippet == ""
    assert results[3].snippet == "Fourth snippet."


def test_a_relative_link_is_resolved_against_the_page():
    """The wrapper of the engine is a protocol-relative URL."""
    results = parse_results(DUCKDUCKGO_PAGE, "https://html.duckduckgo.com/html/")

    assert results[0].url.startswith("https://duckduckgo.com/l/?uddg=")


def test_a_page_that_says_no_results_is_an_empty_answer():
    """The engine answered, and the answer is *nothing matched*."""
    assert parse_results(DUCKDUCKGO_NO_RESULTS, DEFAULT_ENDPOINT) == []


def test_a_page_that_is_not_a_result_page_is_not_an_empty_answer():
    """A challenge served with 200 is a failure, not a search."""
    assert parse_results(DUCKDUCKGO_CHALLENGE, DEFAULT_ENDPOINT) is None


def test_the_challenge_of_the_engine_is_recognised():
    """A puzzle is the engine refusing a machine, and it is named as one."""
    assert is_a_challenge(DUCKDUCKGO_WALL) is True


def test_a_result_page_is_not_a_challenge():
    """A page of results is an answer."""
    assert is_a_challenge(DUCKDUCKGO_PAGE) is False


def test_a_page_that_says_no_results_is_not_a_challenge():
    """An empty answer is an answer, and not a refusal."""
    assert is_a_challenge(DUCKDUCKGO_NO_RESULTS) is False


# ---------------------------------------------------------------------------
# The provider
# ---------------------------------------------------------------------------


def test_the_question_reaches_the_engine():
    """The provider asks what it was asked."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_PAGE))

    a_provider(transport).search(SearchQuery(text="a question"))

    assert transport.requests[0]["url"] == DEFAULT_ENDPOINT
    assert transport.last_params["q"] == "a question"


def test_the_safe_search_of_the_query_reaches_the_engine():
    """The filter is the one the query asked for."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_PAGE))
    provider = a_provider(transport)

    provider.search(SearchQuery(text="a question", safe_search=True))
    provider.search(SearchQuery(text="a question", safe_search=False))

    assert transport.requests[0]["params"]["kp"] == "1"
    assert transport.requests[1]["params"]["kp"] == "-2"


def test_the_region_of_the_query_reaches_the_engine():
    """A region is a preference of the engine, and it is passed on."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_PAGE))

    a_provider(transport).search(
        SearchQuery(text="a question", region="DE-de")
    )

    assert transport.last_params["kl"] == "de-de"


def test_a_query_without_a_region_does_not_send_one():
    """A preference nobody stated is not stated to the engine."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_PAGE))

    a_provider(transport).search(SearchQuery(text="a question"))

    assert "kl" not in transport.last_params


def test_the_provider_reports_the_results_of_the_page():
    """The provider is the page, read."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_PAGE))

    results = a_provider(transport).search(SearchQuery(text="a question"))

    assert len(results) == 4


def test_an_error_status_is_a_failure_of_the_provider():
    """The engine did not answer the question."""
    transport = StubTransport(
        default=HttpResponse(url=DEFAULT_ENDPOINT, status=503, body="")
    )

    with pytest.raises(ProviderError, match="HTTP 503"):
        a_provider(transport).search(SearchQuery(text="a question"))


def test_a_challenge_page_is_a_failure_of_the_provider():
    """A page that is not a result page is not a search that found nothing."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_CHALLENGE))

    with pytest.raises(ProviderError, match="bot challenge"):
        a_provider(transport).search(SearchQuery(text="a question"))


def test_a_page_that_cannot_be_read_at_all_is_a_failure_of_the_provider():
    """A page that names no challenge is reported as the page it is.

    The challenge is recognised by the markup of today; a page that
    carries neither results nor that markup is a page this provider does
    not understand, and it says so rather than reporting no results.
    """
    transport = StubTransport(
        default=html_answer(
            "<html><body><p>Something we do not understand</p></body></html>"
        )
    )

    with pytest.raises(ProviderError, match="not a result page"):
        a_provider(transport).search(SearchQuery(text="a question"))


def test_the_challenge_is_reported_as_a_refusal():
    """A search that was refused is not a search that found nothing.

    The endpoint answers HTTP 202 with a puzzle when it decides the
    caller is a bot.  The provider reports the refusal, with the status
    of the answer, so that a caller can see why the engine is silent
    instead of reading an empty list.
    """
    transport = StubTransport(
        default=HttpResponse(url=DEFAULT_ENDPOINT, status=202,
                             body=DUCKDUCKGO_WALL)
    )

    with pytest.raises(ProviderError) as raised:
        a_provider(transport).search(SearchQuery(text="a question"))

    assert "bot challenge" in raised.value.reason
    assert "202" in raised.value.reason
    assert "refused" in raised.value.reason


def test_a_failure_of_the_wire_is_a_failure_of_the_provider():
    """The provider names itself in the failure."""
    transport = StubTransport(
        default=TransportError("connection refused")
    )

    with pytest.raises(ProviderError) as raised:
        a_provider(transport).search(SearchQuery(text="a question"))

    assert raised.value.provider == "duckduckgo"
    assert "connection refused" in raised.value.reason
