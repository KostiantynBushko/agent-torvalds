"""
The engine - the order of the providers, and the merge of their answers.

The engine is the only member of the module that decides anything.  It
asks every provider it was built with, merges what comes back, drops
the pages that are already there, ranks what is left and cuts the list
to the limit of the query.

The rules, and they are the reason the code looks the way it does:

* **The order of the providers is the order of the answer.**  The first
  provider of the list is the one whose results come first, and the
  second fills in behind it.  The scores of two providers measure two
  different things and are not comparable - a merge that sorted by them
  would rank a weak result of a strict engine above a good result of a
  lenient one.  Within a provider, the engine keeps the order the
  provider gave.
* **The providers are asked at the same time.**  A search that waits
  for one engine and then for the next is a search that costs the sum
  of the two latencies, and the engines have no knowledge of each
  other.  The pool is bounded, and a failure of one does not touch the
  others.
* **One provider failing is a search with fewer results.**  The failure
  is named in ``failed``, its reason is in ``warnings``, and the search
  goes on.  The engine raises :class:`SearchError` only when **no**
  provider answered - a caller that gets a response can trust that at
  least one engine spoke, and a caller that gets an error is not
  looking at an empty list that means two different things.
* **An empty answer is an answer.**  Every provider answering *nothing
  matched* is a response with no results and ``ok`` true; it is not an
  error.
* **Two results that point at the same page are one result.**  The URL
  is canonicalised first, so the tracking parameters of two engines do
  not make one page into two.
* **The engine never reorders by a score it invented.**  A result
  carries the score of its provider or ``None``, and nothing else.
* **The rate limit is per provider, and off by default.**  An engine
  that sees a hundred requests a second answers with a challenge
  instead of a result page; a caller that asks that fast sets
  ``min_interval`` and the engine spaces the requests of that provider.

Category: Core
Retriever Keywords: search, engine, merge, deduplication, ranking, rate limit
"""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Dict, List, Optional, Sequence, Tuple, Union

from .cache import ResultCache
from .model import SearchQuery, SearchResponse, SearchResult
from .normalize import canonical_url, strip_tags, unwrap_redirect
from .provider import ProviderError, RawResult, SearchProvider

logger = logging.getLogger(__name__)

#: How many providers are asked at the same time.
DEFAULT_CONCURRENCY = 4


class SearchError(Exception):
    """No provider answered the question.

    It carries the reason of every failure, so that the caller does not
    have to search the log for the one that matters.
    """


class _RateLimiter:
    """The spacing of the requests of one provider.

    The wait is computed under the lock and slept **outside** it: two
    providers of one engine share the limiter, and a sleep taken while
    holding the lock would serialise them for no reason.
    """

    def __init__(self, min_interval: float, clock=None, sleep=None) -> None:
        """Build the limiter.

        Args:
            min_interval: The smallest gap between two requests of one
                provider, in seconds.  Zero turns the limiter off.
            clock: The function that reads the time.
            sleep: The function that waits.
        """
        self.min_interval = max(0.0, float(min_interval))
        self._clock = clock if clock is not None else time.monotonic
        self._sleep = sleep if sleep is not None else time.sleep
        self._last: Dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, name: str) -> None:
        """Wait until the provider may be asked again.

        Args:
            name: The name of the provider.
        """
        if self.min_interval <= 0.0:
            return
        with self._lock:
            now = self._clock()
            last = self._last.get(name)
            if last is None:
                self._last[name] = now
                return
            target = last + self.min_interval
            self._last[name] = max(now, target)
            delay = target - now
        if delay > 0.0:
            logger.debug("%s is asked again in %.2fs", name, delay)
            self._sleep(delay)


def _merge(
    answers: Sequence[Tuple[str, Sequence[RawResult]]], limit: int
) -> Tuple[Tuple[SearchResult, ...], int, bool]:
    """Merge the answers of the providers into one ranked list.

    Args:
        answers: The results of each provider that answered, in the
            order the providers were asked.
        limit: The number of results to keep.

    Returns:
        The results, the number of results dropped because the page was
        already there, and whether the list was cut to the limit.
    """
    seen = set()
    merged: List[SearchResult] = []
    duplicates = 0
    for name, raw_results in answers:
        for raw in raw_results:
            url = canonical_url(unwrap_redirect(raw.url))
            if not url:
                logger.debug(
                    "dropped a result of %s: %r does not point at the web",
                    name,
                    raw.url,
                )
                continue
            if url in seen:
                duplicates += 1
                logger.debug("dropped a duplicate of %s: %s", name, url)
                continue
            seen.add(url)
            merged.append(
                SearchResult(
                    rank=len(merged) + 1,
                    title=strip_tags(raw.title) or url,
                    url=url,
                    snippet=strip_tags(raw.snippet),
                    provider=name,
                    score=raw.score,
                    published_at=raw.published_at,
                )
            )
    truncated = len(merged) > limit
    return tuple(merged[:limit]), duplicates, truncated


class WebSearchEngine:
    """The search of the web, over the providers it was built with."""

    def __init__(
        self,
        providers: Sequence[SearchProvider],
        cache: Optional[ResultCache] = None,
        concurrency: int = DEFAULT_CONCURRENCY,
        min_interval: float = 0.0,
        clock=None,
        sleep=None,
    ) -> None:
        """Build the engine.

        Args:
            providers: The engines to ask, in the order their results
                are ranked.  At least one, and no two of them under the
                same name.
            cache: The cache of the answers, or ``None`` for no cache.
            concurrency: How many providers are asked at the same time.
            min_interval: The smallest gap between two requests of one
                provider, in seconds.  Zero turns the limiter off.
            clock: The function that reads the time.
            sleep: The function that waits.

        Raises:
            ValueError: The list of providers is empty, or two of them
                share a name.
        """
        self._providers = tuple(providers)
        if not self._providers:
            raise ValueError("an engine is built with at least one provider")
        names = [provider.name for provider in self._providers]
        if len(set(names)) != len(names):
            raise ValueError(f"two providers share a name: {names}")
        self._cache = cache
        self._concurrency = max(1, int(concurrency))
        self._limiter = _RateLimiter(min_interval, clock=clock, sleep=sleep)

    @property
    def providers(self) -> Tuple[str, ...]:
        """The names of the providers, in the order they are asked."""
        return tuple(provider.name for provider in self._providers)

    def search(
        self, query: Union[SearchQuery, str], limit: Optional[int] = None
    ) -> SearchResponse:
        """Search the web.

        Args:
            query: The question - a
                :class:`~core.web_search.model.SearchQuery`, or the text
                of one.
            limit: The number of results to keep, when it is not the
                one the query carries.

        Returns:
            The answer: the results, the providers that spoke, the ones
            that failed, and what the search cost.

        Raises:
            ValueError: The text of the query is empty, or the limit is
                out of range.
            SearchError: No provider answered.
        """
        started = time.perf_counter()
        if isinstance(query, str):
            query = SearchQuery(text=query)
        if limit is not None:
            query = query.with_limit(limit)

        if self._cache is not None:
            cached = self._cache.get(query.cache_key)
            if cached is not None:
                elapsed = (time.perf_counter() - started) * 1000.0
                logger.debug(
                    "answered %r from the cache in %.1f ms", query.text, elapsed
                )
                return replace(cached, cached=True, elapsed_ms=elapsed)

        answers, failed, warnings = self._ask_all(query)
        if not answers:
            reason = "; ".join(warnings) or "no provider was asked"
            raise SearchError(
                f"no provider answered the query {query.text!r}: {reason}"
            )

        results, duplicates, truncated = _merge(answers, query.limit)
        elapsed = (time.perf_counter() - started) * 1000.0
        response = SearchResponse(
            query=query,
            results=results,
            providers=tuple(name for name, _ in answers),
            failed=tuple(failed),
            warnings=tuple(warnings),
            duplicates_removed=duplicates,
            elapsed_ms=elapsed,
            cached=False,
            truncated=truncated,
        )
        if self._cache is not None:
            self._cache.put(query.cache_key, response)
        logger.debug(
            "searched %r over %d providers in %.1f ms: %d results, "
            "%d dropped, %d failed",
            query.text,
            len(self._providers),
            elapsed,
            len(results),
            duplicates,
            len(failed),
        )
        return response

    def _ask_all(
        self, query: SearchQuery
    ) -> Tuple[List[Tuple[str, Sequence[RawResult]]], List[str], List[str]]:
        """Ask every provider, and collect what each of them said.

        Args:
            query: The question.

        Returns:
            The answers of the providers that spoke, the names of the
            ones that failed, and one line per failure.
        """
        if len(self._providers) == 1:
            outcomes = [self._ask(self._providers[0], query)]
        else:
            workers = min(self._concurrency, len(self._providers))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                outcomes = list(
                    pool.map(lambda provider: self._ask(provider, query),
                             self._providers)
                )
        answers: List[Tuple[str, Sequence[RawResult]]] = []
        failed: List[str] = []
        warnings: List[str] = []
        for name, raw_results, warning in outcomes:
            if warning is not None:
                failed.append(name)
                warnings.append(warning)
            else:
                answers.append((name, raw_results))
        return answers, failed, warnings

    def _ask(
        self, provider: SearchProvider, query: SearchQuery
    ) -> Tuple[str, Sequence[RawResult], Optional[str]]:
        """Ask one provider, and never raise.

        An untyped failure is a defect of the provider, and the engine
        reports it with the name of its type rather than swallowing it:
        the warning of the response is the only place a caller can see
        that something is wrong with an engine that is still running.

        Args:
            provider: The provider to ask.
            query: The question.

        Returns:
            The name of the provider, its results, and the warning that
            stands in their place when it failed.
        """
        name = provider.name
        try:
            self._limiter.wait(name)
            raw_results = tuple(provider.search(query))
        except ProviderError as error:
            logger.debug("provider %s failed: %s", name, error)
            return name, (), str(error)
        except Exception as error:  # a provider must not take the search down
            logger.debug(
                "provider %s failed: %s: %s", name, type(error).__name__, error
            )
            return name, (), f"{name}: {type(error).__name__}: {error}"
        logger.debug("provider %s answered %d results", name, len(raw_results))
        return name, raw_results, None
