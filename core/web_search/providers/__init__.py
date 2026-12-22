"""
The providers the module ships with - one engine each.

A provider here is the **reference implementation** of one engine, and
it is deliberately thin: it builds the query, reads the answer, and
hands the results back as raw facts.  Nothing in this package ranks,
de-duplicates or cleans - that is the engine and
:mod:`core.web_search.normalize`.

The four of them need **no account and no key**, which is why they are
the ones that ship:

* :class:`~core.web_search.providers.duckduckgo.DuckDuckGoProvider` -
  the general web, from an address the engine does not refuse;
* :class:`~core.web_search.providers.bing.BingProvider` - the general
  web from an address DuckDuckGo refuses, which is the address a
  machine that is not somebody's laptop usually has;
* :class:`~core.web_search.providers.wikipedia.WikipediaProvider` - one
  language of an encyclopedia, with a documented API;
* :class:`~core.web_search.providers.searxng.SearXNGProvider` - an
  instance of the operator's own, which aggregates the engines that
  instance is configured with.

An engine that needs a key - Brave, Tavily, Google - is a class with
the two members of :class:`~core.web_search.provider.SearchProvider`
and no more, and it belongs where its key belongs, not here.

Category: Core
Retriever Keywords: search, providers, bing, duckduckgo, wikipedia,
                    searxng
"""

from .bing import DEFAULT_ENDPOINT as BING_ENDPOINT
from .bing import BingProvider
from .duckduckgo import DEFAULT_ENDPOINT as DUCKDUCKGO_ENDPOINT
from .duckduckgo import DuckDuckGoProvider
from .searxng import SearXNGProvider
from .wikipedia import WikipediaProvider

__all__ = [
    "BING_ENDPOINT",
    "BingProvider",
    "DUCKDUCKGO_ENDPOINT",
    "DuckDuckGoProvider",
    "SearXNGProvider",
    "WikipediaProvider",
]
