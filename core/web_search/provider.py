"""
The seam of the module - what a backend has to answer.

A **provider** is one engine the module can ask: Bing, DuckDuckGo,
Wikipedia, a SearXNG instance of the operator's own, or a backend that
is not written yet.  The engine above it is written against
:class:`SearchProvider`, not against any of them, so a new engine is a
class of its own and nothing else changes.

The seam is deliberately narrow:

* a provider answers **raw facts** - a title, a URL, a snippet, and a
  score when the engine gave one.  It does not rank (that is the
  engine's order), does not de-duplicate (two providers may point at
  the same page), does not clean the markup (that is
  :mod:`core.web_search.normalize`) and does not cut the list to the
  limit of the query - it passes the limit to its API and returns what
  the API gave;
* a field the engine did not give is ``None`` or ``""``.  The provider
  never invents a number;
* a provider that cannot answer raises :class:`ProviderError` and
  **names itself** in it, because the engine reports the failure to the
  caller by that name.

A provider writes to the log under the **DEBUG** level only, like every
other module of the core.

Category: Core
Retriever Keywords: search, provider, seam, backend, protocol, engine
"""

from dataclasses import dataclass
from typing import Optional, Protocol, Sequence, runtime_checkable

from .model import SearchQuery


@dataclass(frozen=True)
class RawResult:
    """One result as an engine returned it - raw facts, no interpretation.

    The engine turns this into a
    :class:`~core.web_search.model.SearchResult` once the URL is
    canonical, the markup is cleaned and the position is known.
    """

    #: The title of the page, as the engine gave it - possibly with
    #: markup and entities in it.
    title: str

    #: The URL of the page, as the engine gave it - possibly relative,
    #: possibly behind the redirect wrapper of the engine.
    url: str

    #: The words the engine shows around the match, as the engine gave
    #: them.
    snippet: str = ""

    #: The relevance the engine reported, ``None`` when it reported
    #: none.
    score: Optional[float] = None

    #: The publication date, as the engine wrote it.
    published_at: Optional[str] = None


class ProviderError(Exception):
    """A provider could not answer.

    The message carries the name of the provider, so that the warning
    of the response can be read without the response.
    """

    def __init__(self, provider: str, reason: str) -> None:
        """Build the error.

        Args:
            provider: The name of the provider that failed.
            reason: What went wrong, in the words of the engine.
        """
        super().__init__(f"{provider}: {reason}")
        self.provider = provider
        self.reason = reason


@runtime_checkable
class SearchProvider(Protocol):
    """One engine the module can ask.

    A class that carries the two members below is a provider - it does
    not have to inherit from anything, which is what lets a backend
    live in a package of its own without importing the core.
    """

    #: The name of the provider, as it appears in a response and in a
    #: warning.  Two providers of one engine share no name.
    name: str

    def search(self, query: SearchQuery) -> Sequence[RawResult]:
        """Ask the engine.

        Args:
            query: The question.  The provider passes ``query.limit``
                to its API and is free to ignore the preferences it
                cannot honour.

        Returns:
            The results the engine gave, in the order the engine gave
            them.  An engine that matched nothing returns an empty
            sequence - that is an answer, not a failure.

        Raises:
            ProviderError: The engine could not be asked, or the answer
                could not be read.
        """
        ...
