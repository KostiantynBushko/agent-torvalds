"""
The general web, without a key - Bing.

The provider reads the **HTML endpoint** of Bing, the page a browser is
answered with.  It is not an API: there is no contract, no version and
no key, and the day the markup changes the parser below is what
changes.  That is the price of a search on a machine that has no
account - the price
:mod:`~core.web_search.providers.duckduckgo` already pays, paid a second
time for an engine that answers where the first one refuses.

**This is the engine that answers from an address DuckDuckGo refuses.**
Measured on 2026-12-18 from a machine whose address DuckDuckGo answered
with **HTTP 202** and its *select all squares containing a duck*
puzzle: the same address was answered here with ten results and
**HTTP 200**, carrying the user agent of the transport and no cookie of
any kind.  A second engine that agrees with the first one is a second
request for nothing; one that answers where the first is refused is
worth the request.

What the provider does **not** do:

* it does not unwrap the redirect the engine puts around a link.  Every
  result arrives as ``https://www.bing.com/ck/a?...&u=a1<base64>``, and
  :func:`core.web_search.normalize.unwrap_redirect` takes the target out
  of it, because the wrapper is a fact about the engine and not about
  the result - the same division of work the DuckDuckGo provider keeps;
* it does not cut the list to the limit of the query, and it does not ask
  the engine to.  Measured, the engine ignores the request: ``count=5``
  was answered with ten blocks.  The list of the page is the answer, and
  the engine of this module cuts it to the limit;
* it does not send a **region**.  Measured, ``mkt=de-DE`` made the engine
  answer *no results* - an empty answer, in German - for a query it
  answers with ten results when no market is sent.  A market the caller
  only half states is a search that silently stops finding things, so a
  region is not passed at all;
* it does not pretend to know the page that refuses a machine.  A page
  that is neither a result list nor the *no results* marker of the
  engine is reported as a page this provider cannot read, and the
  message says so: a refusal named as a search that found nothing is
  worse than a failure.

What it *does* pass is the **language**, as ``setlang`` - measured, the
page answered in German when it was asked to - and the **filter**, as
``adlt``, which the page carries back in every link it builds.  The
engine's behaviour behind that parameter is the engine's own; what this
provider can stand behind is that the preference reaches it.

The two ways an answer can mean nothing are told apart, as in the
DuckDuckGo provider.  A page whose list says *no results* is an empty
answer, and the marker of that page is a class and not a word: the
results page of the engine carries ``#b_notificationContainer`` in its
script, so a page is asked whether it holds the **class** ``b_no``, not
whether the letters appear in it.

Category: Core
Retriever Keywords: search, bing, html, parser, web
"""

import logging
import re
from html.parser import HTMLParser
from typing import List, Optional, Sequence, Tuple

from ..model import SearchQuery
from ..normalize import absolute_url
from ..provider import ProviderError, RawResult
from ..transport import TransportError, UrllibTransport

logger = logging.getLogger(__name__)

#: The page the browser is answered with.
DEFAULT_ENDPOINT = "https://www.bing.com/search"

#: The class of the ``li`` that carries one result.
_BLOCK_CLASS = "b_algo"

#: The class of the ``li`` that stands in the list when nothing matched.
_NO_RESULTS_CLASS = "b_no"

#: The heading of a block inside the list of results.
#:
#: The title of a result is the anchor inside it.  The anchor outside
#: it - the favicon of the site, which the engine puts above the title -
#: is not a result, and this is what keeps it from becoming one.
_TITLE_HEADING = "h2"

#: What the parameter of the filter is called, and what it is set to.
#:
#: ``strict`` and ``off`` are the two states of the engine, and both are
#: carried back by the page in the links it builds.  A parameter this
#: provider did not measure it does not send.
_FILTER_PARAMETER = "adlt"
_FILTER_ON = "strict"
_FILTER_OFF = "off"

#: What the language of the answer is asked with.
_LANGUAGE_PARAMETER = "setlang"

#: The page carries that class in a ``li``, and the letters ``b_no`` in
#: the script of every result page - so the test is of the class and not
#: of the word.
_NO_RESULTS = re.compile(r'class="[^"]*\b' + _NO_RESULTS_CLASS + r'\b')


class _ResultParser(HTMLParser):
    """The reader of a result page of Bing.

    A result is a block - a ``li`` of the class of results - and inside
    it a title, the link under it, and the paragraph the engine wrote
    around the match.  The parser therefore carries **one** block at a
    time, closes it when the block ends, and never lets the paragraph of
    one block become the snippet of another.

    The blocks nest, because the engine puts a list of links inside a
    result when it has one, so the end of a block is counted and not
    assumed: the ``li`` that closes the block is the one whose depth is
    the depth the block opened at.
    """

    def __init__(self) -> None:
        """Build the parser."""
        super().__init__(convert_charrefs=True)
        self.results: List[Tuple[str, str, str]] = []
        self._current: Optional[dict] = None
        self._depth = 0
        self._field: Optional[str] = None
        self._in_heading = False
        self._titled = False
        self._snippeted = False

    def handle_starttag(self, tag, attrs) -> None:
        """Open a block, a title, a snippet, or nothing that matters."""
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "li":
            if self._current is None and _BLOCK_CLASS in classes:
                self._open()
            elif self._current is not None:
                self._depth += 1
            return
        if self._current is None:
            return
        if tag == _TITLE_HEADING:
            self._in_heading = True
        elif tag == "a" and self._in_heading and not self._titled:
            self._current["url"] = attributes.get("href") or ""
            self._field = "title"
            self._titled = True
        elif tag == "p" and self._titled and not self._snippeted:
            self._field = "snippet"
            self._snippeted = True

    def handle_endtag(self, tag) -> None:
        """Close the field the parser was reading, or the block itself."""
        if tag == "li":
            if self._current is not None:
                self._depth -= 1
                if self._depth <= 0:
                    self._close()
            return
        if self._current is None:
            return
        if tag == "a" and self._field == "title":
            self._field = None
        elif tag == _TITLE_HEADING:
            self._in_heading = False
            self._field = None
        elif tag == "p" and self._field == "snippet":
            self._field = None

    def handle_data(self, data) -> None:
        """Collect the text of the field the parser is inside."""
        if self._current is None or self._field is None:
            return
        self._current[self._field].append(data)

    def close(self) -> None:
        """Close the last block, and the parser."""
        super().close()
        self._close()

    def _open(self) -> None:
        """Begin a block, at the depth it opens at."""
        self._current = {"title": [], "url": "", "snippet": []}
        self._depth = 1
        self._field = None
        self._in_heading = False
        self._titled = False
        self._snippeted = False

    def _close(self) -> None:
        """Turn the block being read into one of the results."""
        if self._current is None:
            return
        title = "".join(self._current["title"]).strip()
        snippet = "".join(self._current["snippet"]).strip()
        self.results.append((title, self._current["url"], snippet))
        self._current = None
        self._field = None
        self._depth = 0


def says_no_results(page: str) -> bool:
    """Whether the page is the list of the engine saying nothing matched.

    Args:
        page: The HTML of the answer.

    Returns:
        ``True`` when the page carries the block of an empty answer.
    """
    return _NO_RESULTS.search(page) is not None


def parse_results(page: str, base: str) -> Optional[List[RawResult]]:
    """Read a result page of Bing.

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
        return [] if says_no_results(page) else None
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


class BingProvider:
    """The general web, read from the HTML endpoint of Bing."""

    #: The name the provider reports itself under.
    name = "bing"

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
        """Ask Bing.

        The limit of the query is not sent, because the engine ignores
        one: it answers with the page it answers with, and the engine of
        this module cuts the list.  The region is not sent either, and
        the module docstring says what was measured about it.

        Args:
            query: The question.  ``language`` is passed as the language
                of the answer and ``safe_search`` as the strictness of
                the filter.

        Returns:
            The results of the page, in the order of the page.

        Raises:
            ProviderError: The page could not be read, or it was not a
                result page.
        """
        params = {"q": query.text}
        if query.language:
            params[_LANGUAGE_PARAMETER] = query.language.lower()
        params[_FILTER_PARAMETER] = (
            _FILTER_ON if query.safe_search else _FILTER_OFF
        )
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
            raise ProviderError(
                self.name, "the answer is not a result page of the engine"
            )
        logger.debug(
            "%s: %d results for %r", self.name, len(results), query.text
        )
        return results
