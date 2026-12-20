"""The settings of the search: the defaults, the refusals, the engine.

The configuration is **optional**, and that is the first thing pinned
here: an installation with no file and no environment gets DuckDuckGo
and Wikipedia, in that order.  The rest is the contract of the three
values — what a string of the file means, what an order means, and what
is refused.

A refusal is as important as a default.  An engine that does not exist,
a list that is empty, a name that appears twice, an address that is not
one, a language that is not a code: every one of them is a
``WebSearchConfigError`` that names the key of the file, because a typo
that is repaired silently is a search of a different engine.

Run with:
    pytest core/web_search/tests/test_config.py -v
"""

import pytest

from .. import (
    DEFAULT_PROVIDERS,
    KNOWN_PROVIDERS,
    WebSearchConfig,
    WebSearchConfigError,
    default_engine,
    engine_from_config,
)
from ..model import SearchQuery
from .fixtures import (
    DUCKDUCKGO_PAGE,
    SEARXNG_PAYLOAD,
    WIKIPEDIA_PAYLOAD,
    StubTransport,
    html_answer,
    json_answer,
)


# ---------------------------------------------------------------------------
# The defaults
# ---------------------------------------------------------------------------


def test_the_defaults_are_the_engines_that_need_no_key():
    """No file and no environment is a working installation."""
    config = WebSearchConfig.from_values()

    assert config.providers == ("duckduckgo", "wikipedia")
    assert config.providers == DEFAULT_PROVIDERS
    assert config.searxng_url == ""
    assert config.wikipedia_language == "en"


def test_no_language_is_the_default_language():
    """An empty value in the file is the default, not an error."""
    config = WebSearchConfig.from_values(wikipedia_language="")

    assert config.wikipedia_language == "en"


# ---------------------------------------------------------------------------
# The list of engines
# ---------------------------------------------------------------------------


def test_the_string_of_the_file_is_read():
    """What the file carries is a string, and its spaces are not a name."""
    config = WebSearchConfig.from_values(
        providers=" duckduckgo , wikipedia "
    )

    assert config.providers == ("duckduckgo", "wikipedia")


def test_the_order_of_the_file_is_the_order_of_the_engines():
    """The file decides the order of the merge, and the order is kept."""
    config = WebSearchConfig.from_values(providers="wikipedia,duckduckgo")

    assert config.providers == ("wikipedia", "duckduckgo")


def test_a_sequence_is_read_as_well_as_a_string():
    """A caller that keeps its settings in a list is not made to join it."""
    config = WebSearchConfig.from_values(providers=["wikipedia"])

    assert config.providers == ("wikipedia",)


def test_an_unknown_engine_is_refused():
    """The message names the engine and the ones that exist."""
    with pytest.raises(WebSearchConfigError) as raised:
        WebSearchConfig.from_values(providers="duckduckgo,google")

    message = str(raised.value)
    assert "google" in message
    assert "web_search.providers" in message
    for known in KNOWN_PROVIDERS:
        assert known in message


def test_an_empty_setting_is_the_default_list():
    """A key left empty in the file is a key not written."""
    config = WebSearchConfig.from_values(providers="")

    assert config.providers == DEFAULT_PROVIDERS


def test_an_empty_list_is_refused():
    """A search asks at least one engine."""
    with pytest.raises(WebSearchConfigError, match="empty"):
        WebSearchConfig.from_values(providers="  ,  ")


def test_an_engine_named_twice_is_refused():
    """One engine is asked once, and the message says which."""
    with pytest.raises(WebSearchConfigError) as raised:
        WebSearchConfig.from_values(providers="wikipedia,wikipedia")

    assert "wikipedia" in str(raised.value)
    assert "more than once" in str(raised.value)


def test_a_value_that_is_neither_a_string_nor_a_list_is_refused():
    """A number is not a list of engines."""
    with pytest.raises(WebSearchConfigError, match="web_search.providers"):
        WebSearchConfig.from_values(providers=3)


def test_every_known_engine_can_be_built():
    """The list of names and the builders agree, name for name."""
    config = WebSearchConfig.from_values(
        providers="bing,duckduckgo,wikipedia,searxng",
        searxng_url="http://127.0.0.1:8888",
    )

    engine = engine_from_config(config, transport=StubTransport())

    assert engine.providers == ("bing", "duckduckgo", "wikipedia", "searxng")
    assert set(engine.providers) == set(KNOWN_PROVIDERS)


# ---------------------------------------------------------------------------
# The instance of SearXNG
# ---------------------------------------------------------------------------


def test_an_address_adds_the_instance_to_the_default_list():
    """An address stated is an engine asked."""
    config = WebSearchConfig.from_values(searxng_url="http://127.0.0.1:8888")

    assert config.providers == ("duckduckgo", "wikipedia", "searxng")


def test_an_address_does_not_change_a_written_list():
    """A list that is written is taken as it stands, and only as it stands."""
    config = WebSearchConfig.from_values(
        providers="duckduckgo,wikipedia", searxng_url="http://127.0.0.1:8888"
    )

    assert config.providers == ("duckduckgo", "wikipedia")


def test_searxng_without_an_address_is_refused():
    """An engine with no machine to ask is a search that cannot run."""
    with pytest.raises(WebSearchConfigError) as raised:
        WebSearchConfig.from_values(providers="duckduckgo,searxng")

    message = str(raised.value)
    assert "web_search.searxng_url" in message
    assert "TORVALDS_SEARXNG_URL" in message


def test_an_address_that_is_not_one_is_refused():
    """``127.0.0.1:8888`` is a fragment of an address, not an address."""
    with pytest.raises(WebSearchConfigError, match="http://"):
        WebSearchConfig.from_values(searxng_url="127.0.0.1:8888")


def test_the_trailing_slash_of_an_address_goes_away():
    """The provider joins the address with a path, and one slash is enough."""
    config = WebSearchConfig.from_values(searxng_url="http://127.0.0.1:8888/")

    assert config.searxng_url == "http://127.0.0.1:8888"


# ---------------------------------------------------------------------------
# The language
# ---------------------------------------------------------------------------


def test_the_language_is_lowercased():
    """``DE`` in the file is ``de`` to the encyclopedia."""
    config = WebSearchConfig.from_values(wikipedia_language=" DE ")

    assert config.wikipedia_language == "de"


def test_a_language_with_a_region_is_accepted():
    """``zh-yue`` is a language of Wikipedia, and it is not spelled ``zh``."""
    config = WebSearchConfig.from_values(wikipedia_language="zh-yue")

    assert config.wikipedia_language == "zh-yue"


def test_a_language_that_is_not_a_code_is_refused():
    """A language with a space in it would have to be a URL segment."""
    with pytest.raises(WebSearchConfigError, match="wikipedia_language"):
        WebSearchConfig.from_values(wikipedia_language="en us")


# ---------------------------------------------------------------------------
# The engine
# ---------------------------------------------------------------------------


class NoCache:
    """A cache that never answers, so that every search is a request."""

    def get(self, key):
        """Nothing was ever stored."""
        return None

    def put(self, key, response):
        """Store nothing, on purpose."""


def test_the_engine_is_built_in_the_order_of_the_settings():
    """The first provider of the settings is the first provider asked."""
    config = WebSearchConfig.from_values(providers="wikipedia,duckduckgo")

    engine = engine_from_config(config, transport=StubTransport())

    assert engine.providers == ("wikipedia", "duckduckgo")


def test_the_language_reaches_the_encyclopedia():
    """The setting is not decoration: it is the host of the request."""
    transport = StubTransport(default=json_answer(WIKIPEDIA_PAYLOAD))
    config = WebSearchConfig.from_values(
        providers="wikipedia", wikipedia_language="de"
    )

    engine_from_config(config, transport=transport).search(
        SearchQuery(text="a question")
    )

    assert transport.requests[0]["url"] == "https://de.wikipedia.org/w/api.php"


def test_the_address_of_the_instance_is_the_one_asked():
    """The instance of the settings is the instance of the request."""
    transport = StubTransport(default=json_answer(SEARXNG_PAYLOAD))
    config = WebSearchConfig.from_values(
        providers="searxng", searxng_url="http://127.0.0.1:8888"
    )

    engine_from_config(config, transport=transport).search(
        SearchQuery(text="a question")
    )

    assert transport.requests[0]["url"].startswith("http://127.0.0.1:8888/")


def test_one_transport_is_shared_by_every_provider():
    """Two engines are two requests of one client, not two clients."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_PAGE))
    config = WebSearchConfig.from_values()

    engine_from_config(config, transport=transport).search(
        SearchQuery(text="a question")
    )

    assert len(transport.requests) == len(config.providers)


def test_the_timeout_reaches_the_providers():
    """The time a request may take is a setting of the engine, too."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_PAGE))

    engine_from_config(
        WebSearchConfig.from_values(), transport=transport, timeout=3.5
    ).search(SearchQuery(text="a question"))

    assert transport.requests[0]["timeout"] == 3.5


def test_the_cache_is_on_by_default():
    """The second ask of a question is answered without a request."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_PAGE))
    engine = engine_from_config(
        WebSearchConfig.from_values(), transport=transport
    )

    engine.search(SearchQuery(text="a question"))
    asked_once = len(transport.requests)
    engine.search(SearchQuery(text="a question"))

    assert asked_once == 2
    assert len(transport.requests) == asked_once


def test_an_engine_that_is_given_a_cache_of_its_own_keeps_it():
    """A caller that wants no cache gets no cache."""
    transport = StubTransport(default=html_answer(DUCKDUCKGO_PAGE))
    engine = engine_from_config(
        WebSearchConfig.from_values(), transport=transport, cache=NoCache()
    )

    engine.search(SearchQuery(text="a question"))
    engine.search(SearchQuery(text="a question"))

    assert len(transport.requests) == 4


# ---------------------------------------------------------------------------
# The engine the module ships with
# ---------------------------------------------------------------------------


def test_the_default_engine_is_the_default_settings():
    """``default_engine`` and the defaults are one behaviour, not two."""
    engine = default_engine(transport=StubTransport())

    assert engine.providers == DEFAULT_PROVIDERS


def test_the_default_engine_follows_an_address(monkeypatch):
    """An address in the environment still adds the instance."""
    monkeypatch.setenv("TORVALDS_SEARXNG_URL", "http://127.0.0.1:8888")

    engine = default_engine(transport=StubTransport())

    assert engine.providers == ("duckduckgo", "wikipedia", "searxng")
