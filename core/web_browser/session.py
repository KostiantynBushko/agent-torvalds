"""
The session: the pages one caller has read, in order, under a budget.

:mod:`core.web_browser` reads **one** page.  It has no memory: a caller that
reads three pages holds three :class:`~core.web_browser.model.PageView`
objects and no idea which one came first, which target of which page a
number refers to, or how many pages the reading of one question has already
cost.  That memory is this module, and it is the whole of it.

The interface:

.. code-block:: python

    from core.web_browser import default_fetcher
    from core.web_browser.session import BrowserSession

    session = BrowserSession(default_fetcher())
    view = session.open("https://example.com/notes")
    view = session.follow(3)          # the third target of that page
    view = session.back()            # the page before it
    session.close()                  # a fresh budget

Four decisions, and each of them is a rule of the module this one completes.

**The numbering belongs to the view, and a session remembers which view.**
A target id means nothing on its own: "3" is the third link of *the page that
is open*.  A model that carries an id back to a page it read two steps ago
is refused as :class:`~core.web_browser.model.StaleTarget` and told the range
that is valid now, rather than being guessed at - a wrong page read is worse
than a refusal.

**The budget is a session budget, because a page budget is not a per-call
one.**  ``max_pages`` (10), ``max_depth`` (2) and ``max_bytes`` (20 MiB)
bound *one session*, not one call: a reader that was capped per call would
be an unbounded reader with an invoice.  This is what keeps ``follow`` from
becoming a crawler, and it is why the session is part of the tool layer
rather than an afterthought to it.

**A page already read is served from the cache and costs nothing.**  It is
the same page; charging the budget twice would make ``back`` and a re-open
pay for a fetch that does not happen.  The cache is small (16 entries) and
dated (300 s), and both are the caller's to set.

**The depth is counted from the page the caller opened, not from the
session.**  ``open`` starts at 0 and each ``follow`` adds one, so a session
that opens ten pages may follow two links deep from each of them.  A chain
that would exceed ``max_depth`` is refused as
:class:`~core.web_browser.model.BudgetExhausted` before the fetch.

The refusals this module raises are the two that
:mod:`core.web_browser.model` named and did not raise -
:class:`~core.web_browser.model.StaleTarget` and
:class:`~core.web_browser.model.BudgetExhausted` - plus
:class:`~core.web_browser.model.BrowserError` itself for the one case the
vocabulary has no name for: ``back`` with no page behind it.  No new class is
added to the vocabulary for it, because a name is a thing every caller has to
be taught, and "there is nothing there" needs a sentence rather than a type.

This module imports :func:`core.web_search.normalize.canonical_url` and does
so for one reason: the visited set has to agree with the search module about
when two addresses are the same page, and two canonicalisers would be two
answers.  The dependency runs ``browser -> search.normalize`` and no further;
nothing here reads the configuration file, and nothing here knows what a
toolkit is.

Category: Core
Retriever Keywords: web, browser, session, budget, history, navigation, cache
"""

from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from ..web_search.normalize import canonical_url
from .fetch import Fetcher
from .model import BrowserError, BudgetExhausted, PageView, StaleTarget
from .parse import DEFAULT_MAX_CHARS, parse_page

__all__ = [
    "BrowserSession",
    "DEFAULT_CACHE_ENTRIES",
    "DEFAULT_CACHE_TTL",
    "DEFAULT_MAX_BYTES",
    "DEFAULT_MAX_DEPTH",
    "DEFAULT_MAX_PAGES",
    "PageVisit",
    "session_summary",
]

#: How many distinct pages one session may read.
#:
#: Ten, because a model in a loop stops at the tenth page with a sentence it
#: can read, and the run is not lost.  It is the number that separates "a
#: reader" from "an accidental crawler".
DEFAULT_MAX_PAGES = 10

#: How far ``follow`` may chain from the page the caller opened.
#:
#: Two: open, follow, follow.  A third hop is refused by name.  The reach is
#: not the point - every target already carries its absolute URL, and the
#: model can ``open`` any of them - the *chain* is what a crawler is made of.
DEFAULT_MAX_DEPTH = 2

#: How many bytes of page bodies one session may read, as a backstop.
#:
#: Twenty mebibytes.  It is not the safety here - the per-request caps of
#: :class:`~core.web_browser.policy.EgressPolicy` already bound one page - it
#: is what bounds ten of them, a session that follows redirects, and a month
#: of a long run in a loop that the page count alone would let through.
DEFAULT_MAX_BYTES = 20 * 1024 * 1024

#: How long a page read stays servable from the session's cache, in seconds.
DEFAULT_CACHE_TTL = 300.0

#: How many pages the session's cache holds.
DEFAULT_CACHE_ENTRIES = 16


@dataclass(frozen=True)
class PageVisit:
    """One reading of one page: the view, its depth, and its address.

    The depth belongs to the **visit** and not to the page, because the same
    page may be reached at two depths - opened, then followed to again - and
    it is the visit that spends the depth budget.
    """

    #: The page as the model reads it.
    view: PageView

    #: How many ``follow`` steps from the opened page led here.  ``0`` when
    #: it was opened.
    depth: int

    #: The canonical form of the address, which is the key of the visited
    #: set and never empty.
    canonical: str


class BrowserSession:
    """The pages one caller has read, in order, under a budget.

    A session is state, and state is where the bugs live, so it is a plain
    object with four verbs and no inheritance: :meth:`open`, :meth:`follow`,
    :meth:`back`, :meth:`close`.

    It fetches nothing itself.  The fetcher is built by the caller - the
    toolkit builds one from its settings - and handed over once, which is
    what keeps the egress policy out of reach of the model: there is no
    method here that takes a policy, a connector or a fetcher.
    """

    def __init__(
        self,
        fetcher: Fetcher,
        max_chars: int = DEFAULT_MAX_CHARS,
        max_targets: Optional[int] = None,
        max_pages: int = DEFAULT_MAX_PAGES,
        max_depth: int = DEFAULT_MAX_DEPTH,
        max_bytes: int = DEFAULT_MAX_BYTES,
        cache_ttl: float = DEFAULT_CACHE_TTL,
        cache_entries: int = DEFAULT_CACHE_ENTRIES,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        """Build a session over one fetcher.

        Args:
            fetcher: What carries the request.  Built once by the caller and
                never reached for by the model.
            max_chars: The most characters of Markdown kept per page.
            max_targets: The most targets kept per page.
            max_pages: The most distinct pages the session may read.
            max_depth: How far ``follow`` may chain from an opened page.
            max_bytes: The most bytes of page bodies the session may read.
            cache_ttl: How long a page stays servable from the cache.
            cache_entries: How many pages the cache holds.
            clock: The function that returns the time, in seconds.  The
                monotonic clock of the process when ``None``; a test passes
                its own so that the cache can be aged without waiting.

        Raises:
            ValueError: A budget is below the smallest value that means
                anything.
        """
        if max_pages < 1:
            raise ValueError(f"max_pages must be at least 1, not {max_pages}")
        if max_depth < 0:
            raise ValueError(f"max_depth must not be negative, not {max_depth}")
        if max_bytes < 1:
            raise ValueError(f"max_bytes must be at least 1, not {max_bytes}")
        if cache_entries < 1:
            raise ValueError(f"cache_entries must be at least 1, not {cache_entries}")

        self.fetcher = fetcher
        self.max_chars = int(max_chars)
        self.max_targets = max_targets
        self.max_pages = int(max_pages)
        self.max_depth = int(max_depth)
        self.max_bytes = int(max_bytes)
        self.cache_ttl = float(cache_ttl)
        self.cache_entries = int(cache_entries)
        self._clock = clock if clock is not None else time.monotonic

        #: The views read, keyed by canonical URL, oldest first.
        self._cache: "OrderedDict[str, Tuple[PageView, float]]" = OrderedDict()

        #: The pages of this session in order, the current one last.
        self._history: List[PageVisit] = []

        #: How many pages were fetched - what the page budget is spent on.
        self._pages_read = 0

        #: How many bytes of body were read off the wire.
        self._bytes_read = 0

    # ------------------------------------------------------------------
    # The four verbs
    # ------------------------------------------------------------------

    def open(self, url: str, max_chars: Optional[int] = None) -> PageView:
        """Read a page, as the first step of a chain.

        The page starts at depth 0, whatever the history holds, and it spends
        the page budget only when it is a page the session has not read
        already - a page still in the cache costs nothing.

        **A second budget is a second reading.**  A caller that asks for more
        characters than the session was built with is asking for a different
        page than the one the cache holds, so it is fetched and read again,
        and it spends the page budget.  The cache keeps one view per address,
        at the session's own budget, and never a view of another size.

        Args:
            url: The absolute URL of the page.
            max_chars: The most characters of Markdown to keep.  The budget
                the session was built with when it is ``None``.

        Returns:
            The page.

        Raises:
            BudgetExhausted: The page budget, or the byte budget, is spent.
            BrowserError: The page could not be read, and the refusal names
                why - the refusals of the fetch and parse layers travel
                through unchanged.
        """
        return self._read(url, depth=0, max_chars=max_chars)

    def follow(self, target_id: int) -> PageView:
        """Read the page a numbered target of the open page points at.

        The numbering is the protocol, and it belongs to the page that is
        open: an id from an earlier view is refused, never guessed at.

        Args:
            target_id: The id of the target **within the view that is open**,
                numbered from 1.

        Returns:
            The page it points at, read as one step deeper than the page that
            carried the target.

        Raises:
            StaleTarget: There is no page open, or no target with that id in
                it, or the target is not a thing that has an address.
            BudgetExhausted: The depth, page or byte budget is spent.
            BrowserError: The page could not be read.
        """
        current = self.current_visit
        if current is None:
            raise StaleTarget(
                "there is no page open in this session, so there is no target "
                "to follow: call web_open_page first"
            )

        targets = current.view.targets
        if targets:
            valid = f"numbered 1 to {len(targets)}"
        else:
            valid = "none - the page that is open carries no targets"
        target = next((one for one in targets if one.id == int(target_id)), None)
        if target is None:
            raise StaleTarget(
                f"there is no target {target_id} in the page that is open: its "
                f"targets are {valid}, and an id belongs to the page it was "
                f"read on"
            )
        if not target.url:
            raise StaleTarget(
                f"the target {target_id} ({target.kind}) has no address to "
                f"follow: it cannot be navigated to"
            )

        depth = current.depth + 1
        if depth > self.max_depth:
            raise BudgetExhausted(
                f"the depth budget of this session is spent: {self.max_depth} "
                f"step(s) from the page that was opened, and the target "
                f"{target_id} is step {depth}. Call web_open_page on "
                f"{target.url} to read it as a new page instead"
            )
        return self._read(target.url, depth=depth)

    def back(self) -> PageView:
        """Return to the page that was open before this one.

        The previous page comes back from the history: it is the view that was
        read, not a second fetch of it, so it costs nothing and it cannot
        change under the model's feet.

        Returns:
            The page that was open before this one.

        Raises:
            BrowserError: No page is open, or only one page has been read and
                there is nothing behind it.
        """
        if not self._history:
            raise BrowserError(
                "there is no page open in this session: call web_open_page first"
            )
        if len(self._history) < 2:
            raise BrowserError(
                "there is no page before this one: the session holds 1 page, "
                "and going back would leave the session"
            )
        self._history.pop()
        return self._history[-1].view

    def close(self) -> None:
        """Close the session: forget every page and start with a fresh budget.

        It exists because the budget is per session, and a long run needs a
        way to say "I am done with this thread of reading" without ending the
        agent.  The fetcher is kept - it holds no page, only the policy - and
        everything the model could be confused by is dropped.
        """
        self._history.clear()
        self._cache.clear()
        self._pages_read = 0
        self._bytes_read = 0

    # ------------------------------------------------------------------
    # What the caller may ask about the session
    # ------------------------------------------------------------------

    @property
    def current_visit(self) -> Optional[PageVisit]:
        """The visit that is open, or ``None`` when the session is empty."""
        return self._history[-1] if self._history else None

    @property
    def current_view(self) -> Optional[PageView]:
        """The page that is open, or ``None`` when the session is empty."""
        current = self.current_visit
        return current.view if current is not None else None

    @property
    def current(self) -> int:
        """The 1-based number of the page that is open, in the order read."""
        return len(self._history)

    @property
    def depth(self) -> int:
        """How many ``follow`` steps from the opened page led to this one."""
        current = self.current_visit
        return current.depth if current is not None else 0

    @property
    def pages_read(self) -> int:
        """How many distinct pages this session has fetched."""
        return self._pages_read

    @property
    def pages_left(self) -> int:
        """How many pages the session may still fetch."""
        return max(0, self.max_pages - self._pages_read)

    @property
    def bytes_read(self) -> int:
        """How many bytes of page bodies this session has read off the wire."""
        return self._bytes_read

    @property
    def history(self) -> Tuple[str, ...]:
        """The canonical address of every page read, in the order opened."""
        return tuple(visit.canonical for visit in self._history)

    @property
    def visited(self) -> Tuple[str, ...]:
        """The canonical addresses this session has read, oldest first."""
        return tuple(visit.canonical for visit in self._history)

    def summary(self) -> Dict[str, int]:
        """Return the session as the envelope of a tool result carries it.

        Returns:
            The three counts a model needs in order to know where it is:
            ``pages_read``, ``pages_left`` and ``current``.
        """
        return {
            "pages_read": self.pages_read,
            "pages_left": self.pages_left,
            "current": self.current,
        }

    # ------------------------------------------------------------------
    # The reading of one page
    # ------------------------------------------------------------------

    def _read(
        self, url: str, depth: int, max_chars: Optional[int] = None
    ) -> PageView:
        """Read a page at a depth, from the cache when it is still there.

        Args:
            url: The absolute URL of the page.
            depth: How many ``follow`` steps from an opened page led here.
            max_chars: The most characters to keep, or ``None`` for the
                budget of the session.

        Returns:
            The page.

        Raises:
            BudgetExhausted: The page or byte budget is spent.
            BrowserError: The page could not be read.
        """
        key = canonical_url(url) or url
        budget = self.max_chars if max_chars is None else max(1, int(max_chars))
        # The cache holds the view of one budget; another budget is another
        # reading, and it is fetched rather than mis-served.
        view = self._from_cache(key) if budget == self.max_chars else None
        if view is None:
            view = self._fetch(url, key, budget)
        self._history.append(PageVisit(view=view, depth=depth, canonical=key))
        return view

    def _fetch(self, url: str, key: str, max_chars: Optional[int] = None) -> PageView:
        """Fetch and read one page, spending the budgets it spends.

        The page budget is checked **before** the request and spent after it,
        so that a page that could not be fetched is a page that was not
        charged for.  The byte budget is checked on the body the wire
        returned, before a single character of it is parsed.

        Args:
            url: The absolute URL of the page.
            key: The canonical form, which is the key of the cache.
            max_chars: The most characters to keep, or ``None`` for the
                budget of the session.

        Returns:
            The page.

        Raises:
            BudgetExhausted: The page or byte budget is spent.
            BrowserError: The page could not be read.
        """
        budget = self.max_chars if max_chars is None else max(1, int(max_chars))
        if self.pages_left <= 0:
            raise BudgetExhausted(
                f"the page budget of this session is spent: {self.max_pages} "
                f"page(s) have been read. Call web_close to start a new session "
                f"with a fresh budget"
            )

        fetched = self.fetcher.fetch(url)

        spent = self._bytes_read + len(fetched.body)
        if spent > self.max_bytes:
            raise BudgetExhausted(
                f"the byte budget of this session is spent: {self.max_bytes} "
                f"byte(s) allowed, {self._bytes_read} read, and this page adds "
                f"{len(fetched.body)}. Call web_close to start a new session "
                f"with a fresh budget"
            )

        view = parse_page(fetched, max_chars=budget, max_targets=self.max_targets)
        self._pages_read += 1
        self._bytes_read = spent
        if budget == self.max_chars:
            self._remember(key, view)
        return view

    def _from_cache(self, key: str) -> Optional[PageView]:
        """Return a page from the cache when it is still servable.

        Args:
            key: The canonical form of the address.

        Returns:
            The page, or ``None`` when it is absent or too old.
        """
        held = self._cache.get(key)
        if held is None:
            return None
        view, read_at = held
        if self.cache_ttl <= 0 or (self._clock() - read_at) > self.cache_ttl:
            self._cache.pop(key, None)
            return None
        self._cache.move_to_end(key)
        return view

    def _remember(self, key: str, view: PageView) -> None:
        """Hold a page in the cache, dropping the oldest beyond the limit.

        Args:
            key: The canonical form of the address.
            view: The page.
        """
        self._cache[key] = (view, self._clock())
        self._cache.move_to_end(key)
        while len(self._cache) > self.cache_entries:
            self._cache.popitem(last=False)


def session_summary(session: Optional[BrowserSession]) -> Dict[str, int]:
    """Return the summary of a session, or the empty one of a missing session.

    The tool layer builds its envelope whether or not a session exists - a
    search has none - and this is the one place that decides what "no session"
    looks like there.

    Args:
        session: The session, or ``None``.

    Returns:
        The three counts, zeroed when there is no session.
    """
    if session is None:
        return {"pages_read": 0, "pages_left": 0, "current": 0}
    return session.summary()
