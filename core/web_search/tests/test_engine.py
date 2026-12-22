"""
The tests of the engine - the order, the merge, the failure and the cost.

The rules under test: the order of the providers is the order of the
answer, a page that two engines found is one result, one engine failing
is a search with fewer results, an empty answer is an answer, and the
engine raises only when no engine spoke.
"""

import pytest

from ..cache import ResultCache
from ..engine import SearchError, WebSearchEngine
from ..model import SearchQuery
from ..provider import ProviderError, RawResult
from .fixtures import Clock, Recorder, StubProvider


def a_result(title: str, url: str, snippet: str = "", score: float = None):
    """Build a raw result.

    Args:
        title: The title.
        url: The URL.
        snippet: The words around the match.
        score: The score the provider gave.

    Returns:
        The result.
    """
    return RawResult(title=title, url=url, snippet=snippet, score=score)


def an_engine(*providers, **kwargs) -> WebSearchEngine:
    """Build an engine over the providers.

    Args:
        *providers: The providers.
        **kwargs: The arguments of the engine.

    Returns:
        The engine.
    """
    return WebSearchEngine(list(providers), **kwargs)


# ---------------------------------------------------------------------------
# The order, the merge and the limit
# ---------------------------------------------------------------------------


def test_the_order_of_the_providers_is_the_order_of_the_answer():
    """The first provider of the list fills the top of the list."""
    first = StubProvider("first", [a_result("One", "https://example.org/1")])
    second = StubProvider("second", [a_result("Two", "https://example.org/2")])

    response = an_engine(first, second).search("a question")

    assert [result.title for result in response] == ["One", "Two"]
    assert [result.provider for result in response] == ["first", "second"]


def test_the_results_are_ranked_from_one_without_a_gap():
    """A rank is a position, and positions follow each other."""
    provider = StubProvider(
        "stub",
        [
            a_result("One", "https://example.org/1"),
            a_result("Two", "https://example.org/2"),
            a_result("Three", "https://example.org/3"),
        ],
    )

    response = an_engine(provider).search("a question")

    assert [result.rank for result in response] == [1, 2, 3]


def test_a_page_that_two_engines_found_is_one_result():
    """The tracking parameters of two engines do not make two pages."""
    first = StubProvider(
        "first", [a_result("One", "https://example.org/page?utm_source=a")]
    )
    second = StubProvider(
        "second", [a_result("One again", "https://example.org/page")]
    )

    response = an_engine(first, second).search("a question")

    assert len(response) == 1
    assert response.results[0].title == "One"
    assert response.results[0].provider == "first"
    assert response.duplicates_removed == 1


def test_a_page_is_not_repeated_within_one_engine():
    """One engine may report the same page twice."""
    provider = StubProvider(
        "stub",
        [
            a_result("One", "https://example.org/page"),
            a_result("One", "https://example.org/page#top"),
        ],
    )

    response = an_engine(provider).search("a question")

    assert len(response) == 1
    assert response.duplicates_removed == 1


def test_the_limit_cuts_the_list_and_says_so():
    """A caller that asked for two results gets two results."""
    provider = StubProvider(
        "stub",
        [a_result(f"Page {index}", f"https://example.org/{index}") for index in range(5)],
    )

    response = an_engine(provider).search("a question", limit=2)

    assert len(response) == 2
    assert [result.rank for result in response] == [1, 2]
    assert response.truncated is True


def test_a_list_inside_the_limit_is_not_truncated():
    """Nothing was dropped, and the response does not say otherwise."""
    provider = StubProvider("stub", [a_result("One", "https://example.org/1")])

    response = an_engine(provider).search("a question", limit=5)

    assert response.truncated is False


def test_the_limit_of_the_query_is_the_one_asked_for():
    """The engine reports the question it actually asked."""
    provider = StubProvider("stub", [])

    response = an_engine(provider).search("a question", limit=7)

    assert response.query.limit == 7


def test_a_question_may_be_a_string():
    """The engine takes the text of a query as well as the query."""
    provider = StubProvider("stub", [])

    response = an_engine(provider).search("  a   question  ")

    assert response.query.text == "a question"
    assert provider.queries[0].text == "a question"


def test_a_result_that_does_not_point_at_the_web_is_dropped():
    """A mailto: in a result is not a page."""
    provider = StubProvider(
        "stub",
        [
            a_result("Mail", "mailto:someone@example.org"),
            a_result("Page", "https://example.org/1"),
        ],
    )

    response = an_engine(provider).search("a question")

    assert [result.title for result in response] == ["Page"]
    assert response.results[0].rank == 1


def test_the_markup_of_a_title_and_a_snippet_is_cleaned():
    """A caller renders text, not HTML."""
    provider = StubProvider(
        "stub",
        [
            a_result(
                "A <b>bold</b> title",
                "https://example.org/1",
                snippet="A <b>bold</b> snippet &amp; more",
            )
        ],
    )

    response = an_engine(provider).search("a question")

    assert response.results[0].title == "A bold title"
    assert response.results[0].snippet == "A bold snippet & more"


def test_a_result_without_a_title_is_named_by_its_url():
    """A result that cannot be named cannot be read, so the URL names it."""
    provider = StubProvider(
        "stub", [a_result("", "https://example.org/page")]
    )

    response = an_engine(provider).search("a question")

    assert response.results[0].title == "https://example.org/page"


def test_the_score_of_a_provider_is_carried_and_never_invented():
    """A score is the one the engine gave, and it orders nothing."""
    provider = StubProvider(
        "stub",
        [
            a_result("One", "https://example.org/1", score=0.4),
            a_result("Two", "https://example.org/2"),
        ],
    )

    response = an_engine(provider).search("a question")

    assert response.results[0].score == 0.4
    assert response.results[1].score is None
    assert [result.title for result in response] == ["One", "Two"]


# ---------------------------------------------------------------------------
# The failure
# ---------------------------------------------------------------------------


def test_one_provider_failing_is_a_search_with_fewer_results():
    """The search goes on, and says who did not answer."""
    good = StubProvider("good", [a_result("One", "https://example.org/1")])
    bad = StubProvider("bad", error=ProviderError("bad", "HTTP 503"))

    response = an_engine(good, bad).search("a question")

    assert [result.provider for result in response] == ["good"]
    assert response.providers == ("good",)
    assert response.failed == ("bad",)
    assert response.warnings == ("bad: HTTP 503",)
    assert response.ok is True


def test_a_failure_that_is_not_a_provider_error_is_named_with_its_type():
    """An untyped failure is a defect, and it is reported as one."""
    good = StubProvider("good", [a_result("One", "https://example.org/1")])
    broken = StubProvider("broken", error=ValueError("a bug in the provider"))

    response = an_engine(good, broken).search("a question")

    assert response.failed == ("broken",)
    assert "ValueError" in response.warnings[0]
    assert "a bug in the provider" in response.warnings[0]


def test_the_engine_raises_when_no_provider_answered():
    """An empty list must never mean two different things."""
    first = StubProvider("first", error=ProviderError("first", "HTTP 500"))
    second = StubProvider("second", error=ProviderError("second", "no network"))

    with pytest.raises(SearchError) as raised:
        an_engine(first, second).search("a question")

    assert "first: HTTP 500" in str(raised.value)
    assert "second: no network" in str(raised.value)


def test_an_empty_answer_is_an_answer():
    """Every engine answering *nothing matched* is not a failure."""
    first = StubProvider("first", [])
    second = StubProvider("second", [])

    response = an_engine(first, second).search("a question")

    assert len(response) == 0
    assert response.failed == ()
    assert response.providers == ("first", "second")
    assert response.ok is True


# ---------------------------------------------------------------------------
# The configuration
# ---------------------------------------------------------------------------


def test_an_engine_needs_a_provider():
    """An engine with nothing to ask is a mistake, not an empty search."""
    with pytest.raises(ValueError, match="at least one provider"):
        WebSearchEngine([])


def test_two_providers_may_not_share_a_name():
    """A failure is reported by the name of its provider."""
    with pytest.raises(ValueError, match="share a name"):
        WebSearchEngine(
            [StubProvider("same", []), StubProvider("same", [])]
        )


def test_the_engine_reports_the_names_of_its_providers():
    """The order of the names is the order of the answer."""
    engine = WebSearchEngine([StubProvider("first"), StubProvider("second")])

    assert engine.providers == ("first", "second")


# ---------------------------------------------------------------------------
# The cache
# ---------------------------------------------------------------------------


def test_the_second_search_is_served_from_the_cache():
    """The engine is not asked twice for one question."""
    provider = StubProvider("stub", [a_result("One", "https://example.org/1")])
    engine = an_engine(provider, cache=ResultCache(clock=Clock()))

    first = engine.search("a question")
    second = engine.search("a question")

    assert len(provider.queries) == 1
    assert first.cached is False
    assert second.cached is True
    assert second.results == first.results


def test_a_question_asked_another_way_is_asked_again():
    """The limit is part of the question."""
    provider = StubProvider(
        "stub", [a_result(f"Page {index}", f"https://example.org/{index}") for index in range(5)]
    )
    engine = an_engine(provider, cache=ResultCache(clock=Clock()))

    engine.search("a question", limit=2)
    engine.search("a question", limit=3)

    assert len(provider.queries) == 2


# ---------------------------------------------------------------------------
# The rate limit
# ---------------------------------------------------------------------------


def test_the_requests_of_one_provider_are_spaced():
    """An engine asked too fast answers with a challenge."""
    clock = Clock()
    sleep = Recorder(clock)
    provider = StubProvider("stub", [])
    engine = an_engine(
        provider, min_interval=1.0, clock=clock, sleep=sleep
    )

    engine.search("first question")
    engine.search("second question")

    assert sleep.waits == [1.0]


def test_the_rate_limit_is_off_by_default():
    """A library does not wait unless it was told to."""
    sleep = Recorder()
    provider = StubProvider("stub", [])
    engine = an_engine(provider, sleep=sleep)

    engine.search("first question")
    engine.search("second question")

    assert sleep.waits == []


def test_the_rate_limit_is_per_provider():
    """The engines are independent, and so are their limits."""
    clock = Clock()
    sleep = Recorder(clock)
    first = StubProvider("first", [])
    second = StubProvider("second", [])
    engine = an_engine(
        first, second, min_interval=1.0, clock=clock, sleep=sleep
    )

    engine.search("a question")

    assert sleep.waits == []
