"""
The tests of the Wikipedia provider - the documented API, read.

The rules under test: the JSON of the API becomes articles with URLs
that can be followed, the markup of a snippet is removed, an entry
without a title is left out, and an answer that is not the JSON the API
documents is a failure.
"""

import json

import pytest

from ..model import SearchQuery
from ..provider import ProviderError
from ..providers.wikipedia import DEFAULT_LANGUAGE, WikipediaProvider
from ..transport import HttpResponse, TransportError
from .fixtures import WIKIPEDIA_PAYLOAD, StubTransport, json_answer


def a_provider(transport, language: str = DEFAULT_LANGUAGE) -> WikipediaProvider:
    """Build a provider over a transport.

    Args:
        transport: The transport.
        language: The language of the encyclopedia.

    Returns:
        The provider.
    """
    return WikipediaProvider(transport=transport, language=language)


def test_the_articles_of_the_answer_are_read():
    """The API answers with articles, and the provider reports them."""
    transport = StubTransport(default=json_answer(WIKIPEDIA_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="search engine"))

    assert [result.title for result in results] == ["SearXNG", "Web search engine"]


def test_the_url_of_an_article_can_be_followed():
    """A title becomes the URL of the article."""
    transport = StubTransport(default=json_answer(WIKIPEDIA_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="search engine"))

    assert results[0].url == "https://en.wikipedia.org/wiki/SearXNG"
    assert results[1].url == (
        "https://en.wikipedia.org/wiki/Web_search_engine"
    )


def test_the_language_of_the_encyclopedia_is_the_one_it_was_built_with():
    """One endpoint searches one language."""
    transport = StubTransport(default=json_answer(WIKIPEDIA_PAYLOAD))

    results = a_provider(transport, language="de").search(
        SearchQuery(text="suchmaschine")
    )

    assert transport.requests[0]["url"] == (
        "https://de.wikipedia.org/w/api.php"
    )
    assert results[0].url.startswith("https://de.wikipedia.org/wiki/")


def test_the_markup_of_a_snippet_is_removed():
    """The API highlights the match with a span, which is not text."""
    transport = StubTransport(default=json_answer(WIKIPEDIA_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="search engine"))

    assert results[0].snippet == "A metasearch engine."
    assert results[1].snippet == "A search engine & more."


def test_the_date_of_an_article_is_carried():
    """The API dates its articles, and the date is the API's own."""
    transport = StubTransport(default=json_answer(WIKIPEDIA_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="search engine"))

    assert results[0].published_at == "2026-11-20T10:00:00Z"


def test_an_entry_without_a_title_is_left_out():
    """An article that cannot be named cannot be linked to."""
    transport = StubTransport(default=json_answer(WIKIPEDIA_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="search engine"))

    assert len(results) == 2


def test_the_question_and_the_limit_reach_the_api():
    """The API takes the limit of the query, and the provider passes it."""
    transport = StubTransport(default=json_answer(WIKIPEDIA_PAYLOAD))

    a_provider(transport).search(SearchQuery(text="a question", limit=3))

    params = transport.last_params
    assert params["srsearch"] == "a question"
    assert params["srlimit"] == "3"
    assert params["action"] == "query"
    assert params["list"] == "search"
    assert params["format"] == "json"


def test_an_answer_without_articles_is_an_empty_answer():
    """The API answered, and nothing matched."""
    transport = StubTransport(default=json_answer({"batchcomplete": ""}))

    assert a_provider(transport).search(SearchQuery(text="nothing")) == []


def test_an_answer_that_is_not_json_is_a_failure():
    """The API documents JSON, and anything else is a failure."""
    transport = StubTransport(
        default=HttpResponse(
            url="https://en.wikipedia.org/w/api.php", status=200, body="<html>"
        )
    )

    with pytest.raises(ProviderError, match="not JSON"):
        a_provider(transport).search(SearchQuery(text="a question"))


def test_an_error_status_is_a_failure():
    """The API did not answer."""
    transport = StubTransport(
        default=HttpResponse(
            url="https://en.wikipedia.org/w/api.php", status=500, body=""
        )
    )

    with pytest.raises(ProviderError, match="HTTP 500"):
        a_provider(transport).search(SearchQuery(text="a question"))


def test_a_failure_of_the_wire_is_a_failure_of_the_provider():
    """The provider names itself in the failure."""
    transport = StubTransport(default=TransportError("timed out"))

    with pytest.raises(ProviderError) as raised:
        a_provider(transport).search(SearchQuery(text="a question"))

    assert raised.value.provider == "wikipedia"
    assert "timed out" in raised.value.reason


def test_a_score_is_never_invented():
    """The API ranks its articles and gives no score."""
    transport = StubTransport(default=json_answer(WIKIPEDIA_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="search engine"))

    assert all(result.score is None for result in results)


def test_a_payload_that_is_not_an_object_is_an_empty_answer():
    """An answer of the wrong shape holds no article."""
    transport = StubTransport(default=json_answer(["not", "an", "object"]))

    assert a_provider(transport).search(SearchQuery(text="a question")) == []


def test_a_payload_with_a_query_that_is_not_an_object_is_empty():
    """The shape is checked, not assumed."""
    payload = json.dumps({"query": "a string"})
    transport = StubTransport(
        default=HttpResponse(
            url="https://en.wikipedia.org/w/api.php", status=200, body=payload
        )
    )

    assert a_provider(transport).search(SearchQuery(text="a question")) == []
