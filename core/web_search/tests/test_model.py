"""
The tests of the data - the contract of the module.

The rules under test: a query is normalised when it is built, a query
that asks nothing is refused, a rank is a position, a response says
what it could not do, and a cache key carries every field that changes
the answer.
"""

import dataclasses

import pytest

from ..model import MAX_LIMIT, SearchQuery, SearchResponse, SearchResult


def a_result(rank: int = 1, url: str = "https://example.org/") -> SearchResult:
    """Build a result.

    Args:
        rank: The position.
        url: The URL.

    Returns:
        The result.
    """
    return SearchResult(
        rank=rank,
        title="A page",
        url=url,
        snippet="Some words",
        provider="stub",
    )


def test_the_text_of_a_query_is_normalised():
    """The whitespace of a query is not part of the question."""
    query = SearchQuery(text="  the   search\t of the web \n")

    assert query.text == "the search of the web"


def test_an_empty_query_is_refused():
    """A query that asks nothing is an error, not an empty answer."""
    with pytest.raises(ValueError, match="never empty"):
        SearchQuery(text=" \t\n ")


def test_the_text_of_a_query_is_a_string():
    """A query is built from text."""
    with pytest.raises(ValueError, match="is a string"):
        SearchQuery(text=None)


@pytest.mark.parametrize("limit", [0, -1, MAX_LIMIT + 1, 1000])
def test_a_limit_outside_the_range_is_refused(limit):
    """The limit is between one and the ceiling of the module."""
    with pytest.raises(ValueError, match="the limit of a query is between"):
        SearchQuery(text="a question", limit=limit)


def test_a_limit_that_is_not_an_integer_is_refused():
    """A slice is not a limit."""
    with pytest.raises(ValueError, match="is an integer"):
        SearchQuery(text="a question", limit="5")

    with pytest.raises(ValueError, match="is an integer"):
        SearchQuery(text="a question", limit=True)


def test_the_ceiling_of_the_limit_is_accepted():
    """The largest limit of the module is a limit."""
    assert SearchQuery(text="a question", limit=MAX_LIMIT).limit == MAX_LIMIT


def test_with_limit_keeps_the_question_and_changes_the_number():
    """Asking for another number of results is still the same question."""
    query = SearchQuery(
        text="a question", limit=5, language="de", region="de-de",
        safe_search=False,
    )

    wider = query.with_limit(20)

    assert wider.text == query.text
    assert wider.limit == 20
    assert wider.language == "de"
    assert wider.region == "de-de"
    assert wider.safe_search is False


def test_the_cache_key_carries_every_field_that_changes_the_answer():
    """A key that ignored a field would answer another question."""
    query = SearchQuery(text="a question")

    assert query.cache_key != query.with_limit(3).cache_key
    assert query.cache_key != dataclasses.replace(query, language="de").cache_key
    assert query.cache_key != dataclasses.replace(query, region="de-de").cache_key
    assert query.cache_key != dataclasses.replace(
        query, safe_search=False
    ).cache_key


def test_the_cache_key_ignores_the_case_and_the_whitespace_of_the_text():
    """Two queries that ask the same thing share one answer."""
    assert (
        SearchQuery(text="A  Question").cache_key
        == SearchQuery(text="a question").cache_key
    )


def test_a_rank_starts_at_one():
    """A position below the first one does not exist."""
    with pytest.raises(ValueError, match="a rank is 1 or more"):
        a_result(rank=0)


def test_a_result_carries_a_url():
    """A result that cannot be followed is not a result."""
    with pytest.raises(ValueError, match="a result carries a URL"):
        a_result(url="")


def test_a_result_is_frozen():
    """A caller may read a result, and never rewrite one."""
    result = a_result()

    with pytest.raises(dataclasses.FrozenInstanceError):
        result.title = "Another page"


def test_a_result_invents_no_score():
    """The score of a result is the one its provider gave, or nothing."""
    assert a_result().score is None


def test_a_response_reads_as_a_list_of_results():
    """A response is iterated and counted, not reached into."""
    response = SearchResponse(
        query=SearchQuery(text="a question"),
        results=(a_result(1), a_result(2, "https://example.org/b")),
        providers=("stub",),
    )

    assert len(response) == 2
    assert [result.rank for result in response] == [1, 2]


def test_a_response_says_what_it_could_not_do():
    """A failure is carried by the response, not hidden in it."""
    response = SearchResponse(
        query=SearchQuery(text="a question"),
        results=(a_result(),),
        providers=("stub",),
        failed=("other",),
        warnings=("other: HTTP 503",),
        duplicates_removed=2,
        truncated=True,
    )

    assert response.failed == ("other",)
    assert response.warnings == ("other: HTTP 503",)
    assert response.duplicates_removed == 2
    assert response.truncated is True
    assert response.cached is False
    assert response.ok is True


def test_a_response_without_a_provider_is_not_ok():
    """A response that no engine filled is not an answer."""
    assert SearchResponse(query=SearchQuery(text="a question")).ok is False
