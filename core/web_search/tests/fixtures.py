"""
The fixtures of the tests - a wire with no socket, and engines with no
network.

Nothing in this suite opens a connection and nothing waits: the
transport is a table of answers, a provider is a list of results, and
the time is a function the test holds.
"""

import json
from email.message import Message
from typing import Dict, List, Optional, Sequence

from ..model import SearchQuery
from ..provider import RawResult
from ..transport import HttpResponse, TransportError

#: A result page of DuckDuckGo, cut down to what the parser reads: a
#: title anchor, a snippet anchor, and a block whose snippet is missing.
#: The first link is the redirect wrapper of the engine, with a
#: tracking parameter of its own in it.
DUCKDUCKGO_PAGE = """<!DOCTYPE html>
<html lang="en">
<head><title>searxng json format at DuckDuckGo</title></head>
<body>
<div class="serp__results">
  <div class="result results_links results_links_deep web-result">
    <div class="links_main links_deep result__body">
      <h2 class="result__title">
        <a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.searxng.org%2Fadmin%2Fsettings%2Fsettings_search.html&amp;rut=4f1c">Settings &mdash; SearXNG</a>
      </h2>
      <a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.searxng.org%2F">The <b>format</b> of the answer &amp; the engines.</a>
    </div>
  </div>
  <div class="result results_links results_links_deep web-result">
    <div class="links_main links_deep result__body">
      <h2 class="result__title">
        <a rel="nofollow" class="result__a" href="https://example.org/plain.html">A plain result</a>
      </h2>
      <a class="result__snippet" href="https://example.org/plain.html">Second <b>snippet</b>.</a>
    </div>
  </div>
  <div class="result results_links results_links_deep web-result">
    <div class="links_main links_deep result__body">
      <h2 class="result__title">
        <a rel="nofollow" class="result__a" href="https://example.org/no-snippet.html">No snippet here</a>
      </h2>
    </div>
  </div>
  <div class="result results_links results_links_deep web-result">
    <div class="links_main links_deep result__body">
      <h2 class="result__title">
        <a rel="nofollow" class="result__a" href="https://example.org/fourth.html">The fourth</a>
      </h2>
      <a class="result__snippet" href="https://example.org/fourth.html">Fourth snippet.</a>
    </div>
  </div>
</div>
</body>
</html>
"""

#: The page the engine answers with when it matched nothing.
DUCKDUCKGO_NO_RESULTS = """<!DOCTYPE html>
<html><body>
<div class="serp__results">
  <div class="no-results">
    <p>No results.</p>
  </div>
</div>
</body></html>
"""

#: A page served with 200 that is not a result page - a challenge, a
#: consent wall, an error dressed as an answer.
DUCKDUCKGO_CHALLENGE = """<!DOCTYPE html>
<html><body>
<div class="anomaly-modal__title">Unfortunately, bots use DuckDuckGo too.</div>
</body></html>
"""

#: The page the engine answers with when it decides the caller is a bot.
#: Cut down from a live answer of HTTP 202 to the markup that matters.
DUCKDUCKGO_WALL = """<!DOCTYPE html>
<html><body>
<div class="anomaly-modal__mask">
  <div class="anomaly-modal__modal">
    <div class="anomaly-modal__title">Unfortunately, bots use DuckDuckGo too.</div>
    <div class="anomaly-modal__description">Please complete the following
    challenge to confirm this search was made by a human.</div>
    <div class="anomaly-modal__puzzle">Select all squares containing a duck:</div>
  </div>
</div>
</body></html>
"""

#: A result page of Bing, cut down to what the parser reads: the list of
#: results, four blocks in it, and the anchor of the favicon the engine
#: puts above the title of every result.  The links carry the wrapper the
#: engine builds - ``ck/a`` with the target base64url-encoded behind its
#: ``a1`` prefix - and the first block also carries the highlight of the
#: match inside its title.  The third block has no paragraph at all, and
#: the fourth nests a list of links in itself, which is what the parser
#: counts the depth of a block for.
BING_PAGE = """<!DOCTYPE html>
<html lang="en">
<head><title>python asyncio - Search</title></head>
<body>
<main id="b_content">
<ol id="b_results" class="">
<li class="b_algo" data-id iid=SERP.5324>
  <div class="b_tpcn"><a class="tilk" aria-label="python.org" href="https://www.bing.com/ck/a?!&amp;&amp;p=1f2e&amp;ptn=3&amp;u=a1aHR0cHM6Ly93d3cucHl0aG9uLm9yZy8&amp;ntb=1" h="ID=SERP,5124.1"><div class="tptxt"><div class="tptt">python.org</div></div></a></div>
  <h2><a target="_blank" href="https://www.bing.com/ck/a?!&amp;&amp;p=1f2e&amp;ptn=3&amp;u=a1aHR0cHM6Ly93d3cucHl0aG9uLm9yZy8&amp;ntb=1" h="ID=SERP,5124.2">Welcome to <strong>Python.org</strong></a></h2>
  <div class="b_caption"><p class="b_lineclamp2">The mission of the <strong>Python</strong> Software Foundation &amp; its work.</p></div>
</li>
<li class="b_algo" data-id iid=SERP.5325>
  <h2><a target="_blank" href="https://example.org/plain.html">A plain result</a></h2>
  <div class="b_caption"><p class="b_lineclamp3">Second snippet.</p></div>
</li>
<li class="b_algo" data-id iid=SERP.5326>
  <h2><a target="_blank" href="https://www.bing.com/ck/a?!&amp;&amp;p=3a4b&amp;ptn=3&amp;u=a1aHR0cHM6Ly9leGFtcGxlLm9yZy9mb3VydGguaHRtbA&amp;ntb=1">No snippet here</a></h2>
  <div class="b_attribution"><cite>example.org</cite></div>
</li>
<li class="b_algo" data-id iid=SERP.5327>
  <h2><a target="_blank" href="https://www.bing.com/ck/a?!&amp;&amp;p=9c8d&amp;ptn=3&amp;u=a1aHR0cHM6Ly9leGFtcGxlLm9yZy9mb3VydGguaHRtbA&amp;ntb=1">The fourth</a></h2>
  <div class="b_caption"><p class="b_lineclamp2">Fourth snippet.</p></div>
  <ul><li><a href="https://example.org/deep.html">A link inside the result</a></li></ul>
</li>
</ol>
</main>
</body>
</html>
"""

#: The page the engine answers with when it matched nothing - cut down
#: from a live answer: the list of results, and the block that stands in
#: it instead of a result.
BING_NO_RESULTS = """<!DOCTYPE html>
<html lang="de">
<head><title>python asyncio - Suchen</title></head>
<body>
<main id="b_content">
<ol id="b_results" class=""><li class="b_no"><h1>Es gibt keine Ergebnisse f&#252;r <strong>python asyncio</strong></h1><ul><li><span id="NRPRefSpan">&#220;berpr&#252;fen Sie die Rechtschreibung.</span></li></ul><li id="xMonMSANWrapper" data-priority="2"></li></li></ol>
</main>
</body>
</html>
"""

#: A page that carries neither results nor the block of an empty answer,
#: and that mentions the letters of that block in its script - which is
#: what every result page of the engine does.  It is a refusal page, a
#: consent wall or an error dressed as an answer, and it is not a search
#: that found nothing.
BING_UNREADABLE = """<!DOCTYPE html>
<html lang="en">
<head><title>Bing</title>
<script>var BM={rules:{"#b_results":[100,-1,1],"#b_notificationContainer":[-1,-1,0]}};</script>
</head>
<body>
<main id="b_content">
<div id="b_notificationContainer"></div>
<p>Something we do not understand</p>
</main>
</body>
</html>
"""

#: An answer of the MediaWiki API, cut down to the fields the provider
#: reads - with a nameless entry the provider has to leave out.
WIKIPEDIA_PAYLOAD = {
    "batchcomplete": "",
    "query": {
        "search": [
            {
                "ns": 0,
                "title": "SearXNG",
                "snippet": 'A <span class="searchmatch">metasearch</span> engine.',
                "timestamp": "2026-11-20T10:00:00Z",
            },
            {
                "ns": 0,
                "title": "Web search engine",
                "snippet": "A <b>search</b> engine &amp; more.",
                "timestamp": "2026-11-01T09:30:00Z",
            },
            {"ns": 0, "title": "", "snippet": "an entry without a name"},
        ]
    },
}

#: An answer of a SearXNG instance, cut down the same way - with an
#: entry that has no URL and a score the instance did not give.
SEARXNG_PAYLOAD = {
    "query": "searxng json",
    "number_of_results": 2,
    "results": [
        {
            "url": "https://docs.searxng.org/admin/settings/settings_search.html",
            "title": "Search settings",
            "content": "The format of the answer must be enabled.",
            "score": 3.5,
            "publishedDate": "2026-01-02T00:00:00",
        },
        {"url": "", "title": "An entry without a URL", "content": "dropped"},
        {
            "url": "https://example.org/x",
            "title": "X",
            "content": "Y",
            "score": None,
        },
    ],
}


def json_answer(payload: object, url: str = "https://example.org/api") -> HttpResponse:
    """An answer that carries a JSON body.

    Args:
        payload: The payload to serialise.
        url: The URL the answer came from.

    Returns:
        The answer.
    """
    return HttpResponse(url=url, status=200, body=json.dumps(payload))


def html_answer(page: str, url: str = "https://example.org/page") -> HttpResponse:
    """An answer that carries a page.

    Args:
        page: The HTML.
        url: The URL the answer came from.

    Returns:
        The answer.
    """
    return HttpResponse(url=url, status=200, body=page)


class StubTransport:
    """A transport that answers from a table and records what was asked.

    It is the seam of the tests: every provider is exercised through it,
    so no test of this module needs a socket.
    """

    def __init__(
        self,
        answers: Optional[Dict[str, object]] = None,
        default: object = None,
    ) -> None:
        """Build the transport.

        Args:
            answers: The answer by URL.  A value may be a response, an
                exception to raise, or a callable that builds one.
            default: The answer of a URL that is not in the table.
        """
        self.answers = dict(answers or {})
        self.default = default
        self.requests: List[Dict[str, object]] = []

    def get(self, url, params=None, headers=None, timeout=None):
        """Record the request, and answer it.

        Args:
            url: The URL.
            params: The query parameters.
            headers: The headers.
            timeout: The time the request may take.

        Returns:
            The answer.

        Raises:
            TransportError: There is no answer for the URL.
        """
        self.requests.append(
            {
                "url": url,
                "params": dict(params or {}),
                "headers": dict(headers or {}),
                "timeout": timeout,
            }
        )
        answer = self.answers.get(url, self.default)
        if answer is None:
            raise TransportError(f"no answer for {url}")
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            return answer(url, params)
        return answer

    @property
    def last_params(self) -> Dict[str, str]:
        """The parameters of the last request."""
        return dict(self.requests[-1]["params"]) if self.requests else {}


class StubProvider:
    """A provider that answers from a list, and remembers what it was asked."""

    def __init__(
        self,
        name: str = "stub",
        results: Optional[Sequence[RawResult]] = None,
        error: Optional[BaseException] = None,
    ) -> None:
        """Build the provider.

        Args:
            name: The name the provider reports itself under.
            results: The results it answers with.
            error: The error it raises instead of answering.
        """
        self.name = name
        self.results = list(results or [])
        self.error = error
        self.queries: List[SearchQuery] = []

    def search(self, query: SearchQuery):
        """Answer the question, or raise.

        Args:
            query: The question.

        Returns:
            The results.

        Raises:
            BaseException: The error the provider was built with.
        """
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return list(self.results)


class Clock:
    """A clock a test holds in its hand."""

    def __init__(self, now: float = 0.0) -> None:
        """Build the clock.

        Args:
            now: The time it starts at.
        """
        self.now = now

    def __call__(self) -> float:
        """Read the time."""
        return self.now

    def advance(self, seconds: float) -> None:
        """Move the time forward.

        Args:
            seconds: How far to move it.
        """
        self.now += seconds


class Recorder:
    """A sleep function that records the waits instead of taking them."""

    def __init__(self, clock: Optional[Clock] = None) -> None:
        """Build the recorder.

        Args:
            clock: The clock to move forward with the wait.
        """
        self.waits: List[float] = []
        self._clock = clock

    def __call__(self, seconds: float) -> None:
        """Record the wait.

        Args:
            seconds: How long the caller wanted to wait.
        """
        self.waits.append(seconds)
        if self._clock is not None:
            self._clock.advance(seconds)


def message_of(content_type: str) -> Message:
    """Build the headers of an answer.

    Args:
        content_type: The content type, with its charset in it.

    Returns:
        The headers, as the standard library builds them.
    """
    headers = Message()
    headers["Content-Type"] = content_type
    return headers
