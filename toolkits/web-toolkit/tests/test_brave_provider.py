"""
The Brave provider - the one engine of this toolkit that needs a key.

The rules under test are the rules of the seam, plus the one this engine
adds: the key is the environment's and a provider built without one fails
when it is asked and names the variable, the key travels in the header and
nowhere else, the count of the request is the limit of the query up to the
ceiling of the API, and a refusal of Brave is reported as the failure it is
rather than as a search that found nothing.

No socket, no key, no network: the transport answers from a table.
"""

from __future__ import annotations

import pytest

from core.web_search.model import MAX_LIMIT, SearchQuery
from core.web_search.provider import ProviderError
from core.web_search.tests.fixtures import StubTransport, json_answer
from core.web_search.transport import HttpResponse, TransportError

from ..brave_provider import (
    ENDPOINT,
    KEY_ENVIRONMENT_VARIABLE,
    KEY_HEADER,
    MAX_COUNT,
    BraveProvider,
    engine_builders,
)

#: A key of a plan that is not anybody's: it may travel with the test.
A_KEY = "test-key-not-a-real-one"

#: An answer of Brave, cut down to the fields the provider reads - with an
#: entry that has no URL, one that has no age, and a top-level block that is
#: not a list of results at all.
BRAVE_PAYLOAD = {
    "type": "search",
    "web": {
        "type": "search",
        "results": [
            {
                "title": "Brave Search API",
                "url": "https://api.search.brave.com/documentation",
                "description": "The documentation of the API.",
                "page_age": "2026-01-02T00:00:00",
            },
            {
                "title": "An entry without a URL",
                "description": "dropped",
            },
            {
                "title": "No age here",
                "url": "https://example.org/x",
                "description": "A result the engine gave no age for.",
            },
        ],
    },
}


def a_provider(transport, api_key: str = A_KEY) -> BraveProvider:
    """Build a provider over a transport.

    Args:
        transport: The transport.
        api_key: The key it carries.

    Returns:
        The provider.
    """
    return BraveProvider(api_key=api_key, transport=transport)


def a_search(**query) -> SearchQuery:
    """A query of the test, with what the caller did not say left alone.

    Args:
        **query: The fields of the query.

    Returns:
        The query.
    """
    return SearchQuery(**{"text": "brave api", **query})


# ---------------------------------------------------------------------------
# The answer is read
# ---------------------------------------------------------------------------


def test_the_results_of_brave_are_read():
    """Brave answers with a web block, and the provider reports it."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    results = a_provider(transport).search(a_search())

    assert [result.title for result in results] == [
        "Brave Search API",
        "No age here",
    ]


def test_a_result_without_a_url_is_left_out():
    """A result that cannot be followed is not a result."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    results = a_provider(transport).search(a_search())

    assert all(result.url for result in results)
    assert len(results) == 2


def test_the_age_of_the_page_is_carried_when_brave_gives_one():
    """The age reaches the caller, and a result without one has none."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    results = a_provider(transport).search(a_search())

    assert results[0].published_at == "2026-01-02T00:00:00"
    assert results[1].published_at is None


def test_no_score_is_invented():
    """Brave reports no relevance number, so there is none."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    results = a_provider(transport).search(a_search())

    assert all(result.score is None for result in results)


def test_an_answer_without_a_web_block_is_no_results():
    """An empty answer is an answer, and not a failure."""
    transport = StubTransport(default=json_answer({"type": "search"}))

    assert a_provider(transport).search(a_search()) == []


# ---------------------------------------------------------------------------
# The key
# ---------------------------------------------------------------------------


def test_the_key_travels_in_the_header_of_the_request():
    """The key is the header of Brave, and it is in no parameter."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    a_provider(transport).search(a_search())

    request = transport.requests[-1]
    assert request["url"] == ENDPOINT
    assert request["headers"][KEY_HEADER] == A_KEY
    assert A_KEY not in str(request["params"])


def test_a_provider_without_a_key_fails_and_names_the_variable():
    """The engine of a list is built before the search: it fails when asked."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    with pytest.raises(ProviderError) as failure:
        a_provider(transport, api_key="").search(a_search())

    assert KEY_ENVIRONMENT_VARIABLE in str(failure.value)
    assert failure.value.provider == "brave"


def test_a_provider_without_a_key_asks_nobody():
    """A refusal that spends a request is a request the operator pays for."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    with pytest.raises(ProviderError):
        a_provider(transport, api_key="").search(a_search())

    assert transport.requests == []


def test_a_key_of_whitespace_is_no_key():
    """A line of a file that carries spaces carries nothing."""
    assert BraveProvider(api_key="   ").has_key is False


# ---------------------------------------------------------------------------
# The query
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("limit", "expected"),
    [
        (5, "5"),
        (MAX_COUNT, str(MAX_COUNT)),
        # A query may ask for more than Brave gives in one request; the
        # provider passes the ceiling of the API and reports what came.
        (MAX_LIMIT, str(MAX_COUNT)),
    ],
)
def test_the_count_is_the_limit_of_the_query_up_to_the_ceiling(limit, expected):
    """A limit above the ceiling of the API is the ceiling, not an error."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    a_provider(transport).search(a_search(limit=limit))

    assert transport.last_params["count"] == expected


@pytest.mark.parametrize(("safe", "expected"), [(True, "strict"), (False, "off")])
def test_the_safe_search_flag_is_the_filter_of_the_request(safe, expected):
    """A search that does not ask for adult results does not get them."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    a_provider(transport).search(a_search(safe_search=safe))

    assert transport.last_params["safesearch"] == expected


def test_the_language_of_the_query_is_the_language_of_the_results():
    """A preference the engine understands is passed to it."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    a_provider(transport).search(a_search(language="de"))

    assert transport.last_params["search_lang"] == "de"


def test_a_query_without_a_language_asks_for_none():
    """A preference nobody stated is not stated to the engine either."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    a_provider(transport).search(a_search())

    assert "search_lang" not in transport.last_params


def test_the_words_of_the_query_are_the_words_of_the_request():
    """The text is passed as it was normalised, and not decorated."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    a_provider(transport).search(a_search(text="  brave   search api "))

    assert transport.last_params["q"] == "brave search api"


# ---------------------------------------------------------------------------
# The failures
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_key_is_reported_with_the_variable_in_it(status):
    """A key that is refused is the failure of the engine, and it says why."""
    transport = StubTransport(
        default=HttpResponse(url=ENDPOINT, status=status, body="{}")
    )

    with pytest.raises(ProviderError) as failure:
        a_provider(transport).search(a_search())

    assert "refused" in str(failure.value)
    assert KEY_ENVIRONMENT_VARIABLE in str(failure.value)


def test_a_spent_quota_is_reported_as_the_rate_limit_it_is():
    """A plan that is spent is not a search that found nothing."""
    transport = StubTransport(
        default=HttpResponse(url=ENDPOINT, status=429, body="{}")
    )

    with pytest.raises(ProviderError) as failure:
        a_provider(transport).search(a_search())

    assert "rate limit" in str(failure.value)


def test_an_answer_that_is_not_json_is_a_failure():
    """A 200 that is not an answer of the API is not an empty result list."""
    transport = StubTransport(
        default=HttpResponse(url=ENDPOINT, status=200, body="<html>no</html>")
    )

    with pytest.raises(ProviderError) as failure:
        a_provider(transport).search(a_search())

    assert "not JSON" in str(failure.value)


def test_the_wire_failing_is_the_failure_of_the_provider():
    """The error of the transport reaches the caller under the engine's name."""
    transport = StubTransport(default=TransportError("connection refused"))

    with pytest.raises(ProviderError) as failure:
        a_provider(transport).search(a_search())

    assert "connection refused" in str(failure.value)


# ---------------------------------------------------------------------------
# The builder of the engine
# ---------------------------------------------------------------------------


def test_the_builders_of_the_toolkit_are_the_name_and_a_function():
    """The shape ``engine_from_config`` expects of a caller's engine."""
    builders = engine_builders(A_KEY, timeout=3.0)

    assert list(builders) == ["brave"]
    assert callable(builders["brave"])


def test_the_built_provider_reads_the_shared_transport():
    """The search of three engines is one client and not four."""
    transport = StubTransport(default=json_answer(BRAVE_PAYLOAD))

    provider = engine_builders(A_KEY)["brave"](transport)

    assert provider.search(a_search())
    assert transport.requests[-1]["url"] == ENDPOINT
