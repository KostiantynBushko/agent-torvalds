"""
The tests of the SearXNG provider - the instance of the operator's own.

The rules under test: an instance is a parameter and never a guess, the
JSON of the instance becomes results, a result without a URL is left
out, and a refusal of the JSON format is reported as the failure it is.
"""

import json

import pytest

from ..model import SearchQuery
from ..provider import ProviderError
from ..providers.searxng import ENDPOINT_ENVIRONMENT_VARIABLE, SearXNGProvider
from ..transport import HttpResponse, TransportError
from .fixtures import SEARXNG_PAYLOAD, StubTransport, json_answer

#: The address of the instance of the test - the loopback of the
#: machine, which is where a self-hosted instance listens.
ENDPOINT = "http://127.0.0.1:8080"


def a_provider(transport, endpoint: str = ENDPOINT) -> SearXNGProvider:
    """Build a provider over a transport.

    Args:
        transport: The transport.
        endpoint: The base URL of the instance.

    Returns:
        The provider.
    """
    return SearXNGProvider(endpoint=endpoint, transport=transport)


def test_the_results_of_the_instance_are_read():
    """The instance merges its engines, and the provider reports them."""
    transport = StubTransport(default=json_answer(SEARXNG_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="searxng json"))

    assert [result.title for result in results] == ["Search settings", "X"]


def test_a_result_without_a_url_is_left_out():
    """A result that cannot be followed is not a result."""
    transport = StubTransport(default=json_answer(SEARXNG_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="searxng json"))

    assert len(results) == 2
    assert all(result.url for result in results)


def test_the_score_of_the_instance_is_carried():
    """The instance scores its results, and the score is its own."""
    transport = StubTransport(default=json_answer(SEARXNG_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="searxng json"))

    assert results[0].score == 3.5
    assert results[1].score is None


def test_the_date_of_a_result_is_carried():
    """A date the instance reported is reported on."""
    transport = StubTransport(default=json_answer(SEARXNG_PAYLOAD))

    results = a_provider(transport).search(SearchQuery(text="searxng json"))

    assert results[0].published_at == "2026-01-02T00:00:00"


def test_the_question_reaches_the_instance_in_json():
    """The instance answers JSON only when it is asked for JSON."""
    transport = StubTransport(default=json_answer(SEARXNG_PAYLOAD))

    a_provider(transport).search(SearchQuery(text="searxng json"))

    assert transport.requests[0]["url"] == f"{ENDPOINT}/search"
    assert transport.last_params["q"] == "searxng json"
    assert transport.last_params["format"] == "json"


def test_the_safe_search_of_the_query_reaches_the_instance():
    """The filter is the one the query asked for."""
    transport = StubTransport(default=json_answer(SEARXNG_PAYLOAD))
    provider = a_provider(transport)

    provider.search(SearchQuery(text="a question", safe_search=True))
    provider.search(SearchQuery(text="a question", safe_search=False))

    assert transport.requests[0]["params"]["safesearch"] == "2"
    assert transport.requests[1]["params"]["safesearch"] == "0"


def test_the_language_of_the_query_reaches_the_instance():
    """A language is a preference of the instance, and it is passed on."""
    transport = StubTransport(default=json_answer(SEARXNG_PAYLOAD))

    a_provider(transport).search(SearchQuery(text="a question", language="de"))

    assert transport.last_params["language"] == "de"


def test_a_trailing_slash_of_the_endpoint_is_not_a_double_slash():
    """The address of an instance is copied with its slash, or without."""
    transport = StubTransport(default=json_answer(SEARXNG_PAYLOAD))

    a_provider(transport, endpoint=f"{ENDPOINT}/").search(
        SearchQuery(text="a question")
    )

    assert transport.requests[0]["url"] == f"{ENDPOINT}/search"


def test_an_instance_that_is_not_configured_is_a_failure_when_it_is_asked():
    """The provider exists without an address, and says so when asked."""
    provider = SearXNGProvider()

    assert provider.endpoint == ""

    with pytest.raises(ProviderError) as raised:
        provider.search(SearchQuery(text="a question"))

    assert ENDPOINT_ENVIRONMENT_VARIABLE in raised.value.reason


def test_an_answer_that_is_not_json_is_a_failure():
    """A page where JSON was asked for is a refusal, not an empty answer."""
    transport = StubTransport(
        default=HttpResponse(url=f"{ENDPOINT}/search", status=200, body="<html>")
    )

    with pytest.raises(ProviderError, match="not JSON"):
        a_provider(transport).search(SearchQuery(text="a question"))


def test_an_error_status_is_a_failure():
    """The instance did not answer."""
    transport = StubTransport(
        default=HttpResponse(url=f"{ENDPOINT}/search", status=403, body="")
    )

    with pytest.raises(ProviderError, match="HTTP 403"):
        a_provider(transport).search(SearchQuery(text="a question"))


def test_a_failure_of_the_wire_is_a_failure_of_the_provider():
    """The provider names itself in the failure."""
    transport = StubTransport(default=TransportError("connection refused"))

    with pytest.raises(ProviderError) as raised:
        a_provider(transport).search(SearchQuery(text="a question"))

    assert raised.value.provider == "searxng"
    assert "connection refused" in raised.value.reason


def test_a_payload_that_is_not_an_object_is_an_empty_answer():
    """An answer of the wrong shape holds no result."""
    transport = StubTransport(default=json_answer(["not", "an", "object"]))

    assert a_provider(transport).search(SearchQuery(text="a question")) == []


def test_a_result_that_is_not_an_object_is_left_out():
    """The shape of an entry is checked, not assumed."""
    payload = json.dumps({"results": ["a string", {"url": "https://example.org/"}]})
    transport = StubTransport(
        default=HttpResponse(url=f"{ENDPOINT}/search", status=200, body=payload)
    )

    results = a_provider(transport).search(SearchQuery(text="a question"))

    assert len(results) == 1
    assert results[0].url == "https://example.org/"
