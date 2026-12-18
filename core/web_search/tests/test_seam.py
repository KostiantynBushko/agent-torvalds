"""
The tests of the seam - what an engine has to answer.

The rule under test: a provider is a shape, not a base class.  A class
with a name and a ``search`` is a provider, and the engine asks it
without knowing what it is.
"""

import dataclasses

import pytest

from ..model import SearchQuery
from ..provider import ProviderError, RawResult, SearchProvider
from .fixtures import StubProvider


def test_a_class_with_a_name_and_a_search_is_a_provider():
    """The seam is a protocol, and nothing has to inherit from it."""
    assert isinstance(StubProvider(), SearchProvider)


def test_a_class_without_a_search_is_not_a_provider():
    """Half of the seam is not the seam."""

    class NotAProvider:
        name = "not-a-provider"

    assert isinstance(NotAProvider(), SearchProvider) is False


def test_a_provider_answers_raw_facts():
    """The provider reports what the engine gave, and nothing else."""
    provider = StubProvider(
        name="raw",
        results=[RawResult(title="<b>A page</b>", url="https://example.org/")],
    )

    results = provider.search(SearchQuery(text="a question"))

    assert results[0].title == "<b>A page</b>"
    assert results[0].snippet == ""
    assert results[0].score is None
    assert results[0].published_at is None


def test_a_raw_result_is_frozen():
    """A fact off the wire is not rewritten on the way up."""
    result = RawResult(title="A page", url="https://example.org/")

    with pytest.raises(dataclasses.FrozenInstanceError):
        result.url = "https://example.org/other"


def test_a_provider_error_names_the_provider():
    """The engine reports a failure by the name of the provider."""
    error = ProviderError("duckduckgo", "the engine answered with HTTP 503")

    assert str(error) == "duckduckgo: the engine answered with HTTP 503"
    assert error.provider == "duckduckgo"
    assert error.reason == "the engine answered with HTTP 503"
