"""
``core.web_search`` - the search of the web.

The module asks one or more engines a question, and answers with a
**ranked list of pages**: a title, an absolute URL, the words around
the match, and the position.

It is a **plain Python library**: no LlamaIndex import, no agent
framework, and no third-party dependency.  The reference transport is
the standard library, and the providers that ship with the module need
no account and no key.  Any application can use it.

The interface:

.. code-block:: python

    from core.web_search import search, default_engine

    response = search("searxng json format", limit=5)

    for result in response:
        print(result.rank, result.title, result.url)

    print(response.providers)          # the engines that answered
    print(response.failed)             # the engines that did not
    print(response.duplicates_removed) # the pages that were already there
    print(response.elapsed_ms)         # what it cost

    engine = default_engine()          # or an engine of your own
    engine = WebSearchEngine([DuckDuckGoProvider()])

The rules the module keeps are the ones of a library that answers a
question it does not own:

* **The order of the providers is the order of the answer.**  The
  scores of two engines measure two different things and are never
  compared; a result carries the score of its own provider or ``None``.
* **One engine failing is a search with fewer results.**  The failure
  is named in ``failed``, the reason is in ``warnings``, and the search
  goes on.  :class:`SearchError` is raised only when no engine answered
  at all, so a response is always an answer of at least one engine, and
  an empty list of results never means two different things.
* **A page that two engines found is one result**, because the URL is
  canonicalised before the comparison - the tracking parameters of an
  engine do not make one page into two.
* **A number that may not be read is ``None``.**  The module never
  invents a score, a date or a position.
* **The text is text.**  No markup and no entity reaches a caller: the
  titles and the snippets are cleaned before they are reported.
* **The logging is DEBUG, and it is never configured.**  The module
  adds no handler and sets no level; the application decides both.

The module is built on **two seams**:

* :class:`~core.web_search.provider.SearchProvider` - what an engine
  has to answer, so that a new engine is a class of its own;
* :class:`~core.web_search.transport.HttpTransport` - what a provider
  needs of the wire, so that the parsers are tested without a socket.

Category: Core
Retriever Keywords: search, web, internet, bing, duckduckgo, wikipedia,
    searxng, query, result, provider
"""

import logging
import os
from typing import Optional, Sequence

from .cache import DEFAULT_MAX_ENTRIES, DEFAULT_TTL, ResultCache
from .engine import DEFAULT_CONCURRENCY, SearchError, WebSearchEngine
from .model import DEFAULT_LIMIT, MAX_LIMIT, SearchQuery, SearchResponse, SearchResult
from .normalize import canonical_url, clean_text, strip_tags, unwrap_redirect
from .provider import ProviderError, RawResult, SearchProvider
from .providers.bing import BingProvider
from .providers.duckduckgo import DuckDuckGoProvider
from .config import (
    DEFAULT_LANGUAGE,
    DEFAULT_PROVIDERS,
    KEY_LANGUAGE,
    KEY_PROVIDERS,
    KEY_SEARXNG_URL,
    KNOWN_PROVIDERS,
    WebSearchConfig,
    WebSearchConfigError,
    engine_from_config,
)
from .providers.searxng import ENDPOINT_ENVIRONMENT_VARIABLE, SearXNGProvider
from .providers.wikipedia import WikipediaProvider
from .transport import (
    DEFAULT_TIMEOUT,
    HttpTransport,
    HttpResponse,
    TransportError,
    UrllibTransport,
)

logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_CONCURRENCY",
    "DEFAULT_LIMIT",
    "DEFAULT_MAX_ENTRIES",
    "DEFAULT_TIMEOUT",
    "DEFAULT_TTL",
    "DEFAULT_LANGUAGE",
    "DEFAULT_PROVIDERS",
    "BingProvider",
    "DuckDuckGoProvider",
    "ENDPOINT_ENVIRONMENT_VARIABLE",
    "HttpResponse",
    "KEY_LANGUAGE",
    "KEY_PROVIDERS",
    "KEY_SEARXNG_URL",
    "KNOWN_PROVIDERS",
    "HttpTransport",
    "MAX_LIMIT",
    "ProviderError",
    "RawResult",
    "ResultCache",
    "SearchError",
    "SearchProvider",
    "SearchQuery",
    "SearchResponse",
    "SearchResult",
    "SearXNGProvider",
    "TransportError",
    "WebSearchConfigError",
    "WebSearchConfig",
    "UrllibTransport",
    "WebSearchEngine",
    "WikipediaProvider",
    "canonical_url",
    "clean_text",
    "default_engine",
    "engine_from_config",
    "search",
    "strip_tags",
    "unwrap_redirect",
]


def default_engine(
    transport: Optional[HttpTransport] = None,
    cache: Optional[ResultCache] = None,
    searxng_endpoint: Optional[str] = None,
    timeout: Optional[float] = None,
) -> WebSearchEngine:
    """Build the engine the module ships with.

    The engine asks DuckDuckGo and Wikipedia, and a SearXNG instance
    **when one is configured** - in the argument, or in the environment
    variable ``TORVALDS_SEARXNG_URL``.  The address of an instance is
    the operator's, so the module never guesses one: without the
    variable the provider is not in the list at all, and no query is
    sent to a machine nobody chose.

    The environment is read **here**, when the engine is built, and not
    when the module is imported: a process that never searches pays
    nothing for the configuration of a search.

    Args:
        transport: The transport every provider shares.  One
            :class:`~core.web_search.transport.UrllibTransport` when it
            is ``None``.
        cache: The cache of the answers.  A
            :class:`~core.web_search.cache.ResultCache` when it is
            ``None`` - the cache is on by default, because the second
            ask of a question is the case this module exists for.
        searxng_endpoint: The base URL of the instance.  The
            environment when it is ``None``.
        timeout: The time a request may take, in seconds.

    Returns:
        The engine, with the providers in the order their results are
        ranked: DuckDuckGo, Wikipedia, SearXNG.
    """
    endpoint = (
        searxng_endpoint
        if searxng_endpoint is not None
        else os.environ.get(ENDPOINT_ENVIRONMENT_VARIABLE, "")
    )
    return engine_from_config(
        WebSearchConfig.from_values(searxng_url=endpoint),
        transport=transport,
        cache=cache,
        timeout=timeout,
    )


def search(
    text: str,
    limit: int = DEFAULT_LIMIT,
    language: Optional[str] = None,
    region: Optional[str] = None,
    safe_search: bool = True,
    engine: Optional[WebSearchEngine] = None,
) -> SearchResponse:
    """Search the web with the engine the module ships with.

    The engine is built **for this call** - and its cache goes with it,
    so two calls to this function do not share one.  A caller that
    searches more than once builds an engine of its own with
    :func:`default_engine` and asks that.

    Args:
        text: The question.
        limit: The number of results to keep.
        language: The language of the answer, as a code such as ``"de"``.
        region: The region of the answer, as a code such as ``"us-en"``.
        safe_search: Whether the engines are asked to leave adult
            results out.
        engine: The engine to ask.  :func:`default_engine` when it is
            ``None``.

    Returns:
        The answer: the results, the engines that spoke, and the ones
        that did not.

    Raises:
        ValueError: The question is empty, or the limit is out of range.
        SearchError: No engine answered.
    """
    asked = engine if engine is not None else default_engine()
    query = SearchQuery(
        text=text,
        limit=limit,
        language=language,
        region=region,
        safe_search=safe_search,
    )
    return asked.search(query)
