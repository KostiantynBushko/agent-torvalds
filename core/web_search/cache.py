"""
The memory of the engine - the answers that are still worth having.

An engine is asked the same question more than once: a caller refines a
request, a panel is refreshed, an agent reads a page and comes back.
The second ask costs a request to each provider, and the answer it gets
is the answer it already had - so the engine keeps it for a while.

The rules:

* **The cache holds the answer, not the wire.**  What is stored is the
  :class:`~core.web_search.model.SearchResponse` itself; the entry that
  is served says ``cached = True`` and how long the serving took, and
  it carries the results of the search that filled it.
* **An entry is stale after its time to live**, counted from the
  moment it was stored, and a stale entry is dropped, not served.
* **A full cache drops the entry used longest ago** - the question the
  caller asked least recently is the one least likely to be asked
  again.
* **The cache is not thread safe, by design.**  The engine touches it
  on the calling thread only: the providers run concurrently, the cache
  is read before they are asked and written after they answer.

Category: Core
Retriever Keywords: search, cache, ttl, lru, response
"""

import logging
import time
from collections import OrderedDict
from typing import Optional

from .model import SearchResponse

logger = logging.getLogger(__name__)

#: How long an answer stays valid, in seconds.
DEFAULT_TTL = 300.0

#: How many answers the cache holds before it drops the oldest.
DEFAULT_MAX_ENTRIES = 128


class ResultCache:
    """The answers the engine keeps, for a while."""

    def __init__(
        self,
        ttl: float = DEFAULT_TTL,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        clock=None,
    ) -> None:
        """Build the cache.

        Args:
            ttl: How long an answer stays valid, in seconds.  Zero or
                less keeps nothing, and the engine asks every time.
            max_entries: How many answers to hold.
            clock: The function that reads the time.  ``time.monotonic``
                by default, and a test hands in one it controls.
        """
        self.ttl = float(ttl)
        self.max_entries = max(1, int(max_entries))
        self._clock = clock if clock is not None else time.monotonic
        self._entries: "OrderedDict[str, tuple]" = OrderedDict()
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        """Report how many answers are held, stale ones included."""
        return len(self._entries)

    def get(self, key: str) -> Optional[SearchResponse]:
        """Read the answer to a question.

        Args:
            key: The key of the question, from
                :attr:`~core.web_search.model.SearchQuery.cache_key`.

        Returns:
            The stored answer, or ``None`` when there is none or the
            one there is has gone stale.
        """
        entry = self._entries.get(key)
        if entry is None:
            self.misses += 1
            return None
        stored_at, response = entry
        if self.ttl <= 0.0 or self._clock() - stored_at > self.ttl:
            self._entries.pop(key, None)
            self.misses += 1
            logger.debug("the answer to %r is stale", key)
            return None
        self._entries.move_to_end(key)
        self.hits += 1
        return response

    def put(self, key: str, response: SearchResponse) -> None:
        """Keep an answer.

        Args:
            key: The key of the question.
            response: The answer to keep.
        """
        if self.ttl <= 0.0:
            return
        self._entries[key] = (self._clock(), response)
        self._entries.move_to_end(key)
        while len(self._entries) > self.max_entries:
            dropped, _ = self._entries.popitem(last=False)
            logger.debug("the cache dropped %r", dropped)

    def clear(self) -> None:
        """Forget every answer."""
        self._entries.clear()
