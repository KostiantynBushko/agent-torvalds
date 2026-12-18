"""
The general web, without a key - DuckDuckGo.

The provider reads the **HTML endpoint** of DuckDuckGo, the one the
browser is answered with.  It is not an API: there is no contract, no
version and no key, and the day the markup changes the parser below is
what changes.  That is the price of a search that works on a machine
that has no account, and it is the price this provider pays on purpose.

What the provider does **not** do:

* it does not unwrap the redirect the engine puts around a link -
  every result of this endpoint arrives as
  ``//duckduckgo.com/l/?uddg=...``, and the engine unwraps it, because
  the wrapper is a fact about the engine and not about the result;
* it does not cut the list to the limit of the query.  The endpoint
  answers with a page of results and the engine keeps what it asked for.

The two ways an answer can mean nothing are told apart, because they
are different: a page that says *no results* is an empty answer, and a
page that is neither a result list nor a no-results page - a challenge,
a consent wall, an error page served with 200 - is a failure, and it is
reported as one rather than as a search that found nothing.

Category: Core
Retriever Keywords: search, duckduckgo, html, parser, web
"""

import logging
from html.parser import HTMLParser
from typing import List, Optional, Sequence, Tuple

from ..model import SearchQuery
from ..normalize import absolute_url
from ..provider import ProviderError, RawResult
from ..transport import TransportError, UrllibTransport

logger = logging.getLogger(__name__)

#: The page the browser is answered with.
DEFAULT_ENDPOINT = "https://html.duckduckgo.com/html/"

#: The class of the anchor that carries the title and the link.
_TITLE_CLASS = "result__a"

#: The class of the element that carries the words around the match.
_SNIPPET_CLASS = "result__snippet"

#: What the page carries when the engine matched nothing.
_NO_RESULTS_MARKER = "no-results"

#: What the page carries when the engine refuses to answer a machine.
#:
#: The endpoint answers **HTTP 202** with a puzzle - *select all squares
#: containing a duck* - when it decides the caller is a bot, which is
#: what it decides about a datacenter address.  The two markers are the
#: ones the page carries today; a page that carries neither is reported
#: as a page that could not be read, which is the truth this module can
#: still stand behind when the challenge is rewritten.
_CHALLENGE_MARKERS = ("bots use duckduckgo too", "anomaly-modal__")


class _ResultParser(HTMLParser):
    """The reader of a result page of DuckDuckGo.

    The page is a flat list of blocks, and a block is a title anchor
    followed by a snippet.  The parser therefore carries **one** result
    at a time and closes it when the next title arrives - which is what
    keeps a result whose snippet is missing from borrowing the snippet
    of the one below it.
    """

    def __init__(self) -> None:
        """Build the parser."""
        super().__init__(convert_charrefs=True)
        self.results: List[Tuple[str, str, str]] = []
        self._current: Optional[dict] = None
        self._field: Optional[str] = None

    def handle_starttag(self, tag, attrs) -> None:
        """Open a title, a snippet, or nothing that matters."""
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "a" and _TITLE_CLASS in classes:
            self._close()
            self._current = {
                "title": [],
                "url": attributes.get("href") or "",
                "snippet": [],
            }
            self._field = "title"
        elif _SNIPPET_CLASS in classes and self._current is not None:
            self._field = "snippet"

    def handle_endtag(self, tag) -> None:
        """Close the field the parser was reading, when it was an anchor."""
        if tag == "a":
            self._field = None

    def handle_data(self, data) -> None:
        """Collect the text of the field the parser is inside."""
        if self._current is None or self._field is None:
            return
        self._current[self._field].append(data)

    def close(self) -> None:
        """Close the last result, and the parser."""
        super().close()
        self._close()

    def _close(self) -> None:
        """Turn the result being read into one of the results."""
        if self._current is None:
            return
        title = "".join(self._current["title"]).strip()
        url = self._current["url"]
        snippet = "".join(self._current["snippet"]).strip()
        self.results.append((title, url, snippet))
        self._current = None
        self._field = None


def is_a_challenge(page: str) -> bool:
    """Whether the page is the engine refusing to answer a machine.

    Args:
        page: The HTML of the answer.

    Returns:
        ``True`` when the page is the bot challenge of the engine.
    """
    lowered = page.lower()
    return any(marker in lowered for marker in _CHALLENGE_MARKERS)


def parse_results(page: str, base: str) -> Optional[List[RawResult]]:
    """Read a result page of DuckDuckGo.

    Args:
        page: The HTML of the answer.
        base: The URL the page came from, used to resolve the links.

    Returns:
        The results, an empty list when the engine matched nothing, and
        ``None`` when the page is not a result page at all.
    """
    parser = _ResultParser()
    parser.feed(page)
    parser.close()
    if not parser.results:
        return [] if _NO_RESULTS_MARKER in page else None
    results: List[RawResult] = []
    for title, href, snippet in parser.results:
        results.append(
            RawResult(
                title=title,
                url=absolute_url(base, href),
                snippet=snippet,
            )
        )
    return results


class DuckDuckGoProvider:
    """The general web, read from the HTML endpoint of DuckDuckGo."""

    #: The name the provider reports itself under.
    name = "duckduckgo"

    def __init__(
        self,
        transport=None,
        endpoint: str = DEFAULT_ENDPOINT,
        timeout: Optional[float] = None,
    ) -> None:
        """Build the provider.

        Args:
            transport: The transport that reads the page.  A
                :class:`~core.web_search.transport.UrllibTransport` when
                it is ``None``.
            endpoint: The page to read.
            timeout: The time a request may take, in seconds.  The
                default of the transport when it is ``None``.
        """
        self._transport = (
            transport if transport is not None else UrllibTransport()
        )
        self._endpoint = endpoint
        self._timeout = timeout

    def search(self, query: SearchQuery) -> Sequence[RawResult]:
        """Ask DuckDuckGo.

        Args:
            query: The question.  ``region`` is passed as the language
                and region of the answer, and ``safe_search`` as the
                strictness of the filter.

        Returns:
            The results of the page, in the order of the page.

        Raises:
            ProviderError: The page could not be read, or it was not a
                result page.
        """
        params = {"q": query.text}
        if query.region:
            params["kl"] = query.region.lower()
        params["kp"] = "1" if query.safe_search else "-2"
        headers = {"Accept": "text/html,application/xhtml+xml"}
        try:
            response = self._transport.get(
                self._endpoint,
                params=params,
                headers=headers,
                timeout=self._timeout,
            )
        except TransportError as error:
            raise ProviderError(self.name, str(error)) from error
        if not response.ok:
            raise ProviderError(
                self.name, f"the engine answered with HTTP {response.status}"
            )
        results = parse_results(response.body, response.url or self._endpoint)
        if results is None:
            if is_a_challenge(response.body):
                raise ProviderError(
                    self.name,
                    f"the engine answered HTTP {response.status} with a bot "
                    "challenge - the search was refused, not answered with "
                    "nothing",
                )
            raise ProviderError(
                self.name, "the answer is not a result page of the engine"
            )
        logger.debug(
            "%s: %d results for %r", self.name, len(results), query.text
        )
        return results
