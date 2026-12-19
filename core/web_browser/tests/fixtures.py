"""
The saved pages, and the fakes that stand in for the wire.

No test of this package opens a socket, resolves a name or waits: the
pages are the bytes below, the resolver is a table, and the connector is
a class that answers from a dictionary.  A fixture that stops extracting
is a failing test, which is the point of keeping the pages here rather
than fetching them.
"""

from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from ..fetch import ConnectorError, RawResponse
from ..model import FetchedPage
from ..policy import ValidatedUrl

#: An address that is nobody's: it is public, and it is never connected to
#: in a test, because only the policy is asked about it.
PUBLIC_ADDRESS = "93.184.216.34"

#: The same, in IPv6.
PUBLIC_ADDRESS_V6 = "2606:2800:220:1:248:1893:25c8:1946"

#: The metadata endpoint of a cloud machine - the address that makes the
#: egress policy worth having.
METADATA_ADDRESS = "169.254.169.254"

#: A page with a heading, prose, a list, a table and links - the shape
#: every extractor is asked about.
ARTICLE_HTML = b"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8">
<title>Notes on Reading</title>
<meta name="description" content="What a reader of pages needs.">
</head><body>
<header><a href="/">Home</a> <a href="/archive">Archive</a></header>
<main><article>
<h1>Notes on Reading</h1>
<p>A page is not its markup. The markup is how the page was written down,
and the reading of it is a different act, done later, by somebody else.</p>
<p>This paragraph is long enough to be treated as the main content of the
document rather than as the furniture around it, which is what the
extractor is looking for when it decides what to keep.</p>
<h2>What survives</h2>
<ul><li>the headings</li><li>the lists</li><li>the tables</li></ul>
<table><thead><tr><th>noun</th><th>verb</th></tr></thead>
<tbody><tr><td>a link</td><td>to follow it</td></tr></tbody></table>
<p>Read <a href="https://other.example.org/page?utm_source=feed">the other
page</a> for the rest, or write to <a href="mailto:reader@example.org">the
author</a>.</p>
<p>A relative link resolves against the page it was found on: see
<a href="/archive?page=2">the archive</a> and <a href="#footnote">the
footnote</a>.</p>
</article></main>
<footer><a href="/terms">Terms</a> <a href="javascript:void(0)">Share</a></footer>
</body></html>
"""

#: An application shell: a mount point, no text, and a script that would
#: have built the page in a browser.
SHELL_HTML = b"""<!DOCTYPE html>
<html><head><title>An App</title></head>
<body><div id="root"></div>
<script src="/static/bundle.js"></script>
<script>window.__STATE__ = {"route": "/"};</script>
</body></html>
"""

#: A shell that did leave some text behind - the case where a wrong hard
#: refusal would hide what was there.
SHELL_WITH_TEXT_HTML = (
    b"""<!DOCTYPE html>
<html><head><title>An App</title></head><body>
<div id="root"></div>
<p>This page needs JavaScript for the interactive parts, but the note below
was served with the document and is true whether the script runs or not.</p>
<script>"""
    + b"var unused = 1;" * 900
    + b"""</script>
</body></html>
"""
)

#: A document whose body carries prose and nothing else extractable.
PLAIN_HTML = b"""<html><head><title>Plain</title></head><body>
<p>One sentence of prose, and a second one, so that the extractor has
something to keep when it decides what the page is about.</p>
</body></html>
"""

#: A document that is not well formed.
BROKEN_HTML = b"""<html><body><p>An unclosed paragraph and a div
<div><a href="/somewhere">a link</a><p>and more text that was never closed
"""

#: A page that declares an external entity pointing at a local file and asks
#: for it in its text - the payload of the XXE lesson, and the reason the
#: prolog is not read.  Nothing here may come back as anything but the text
#: it is written in: the declaration is not interpreted, and an entity
#: reference in HTML is text.
XXE_HTML = b"""<?xml version="1.0" encoding="ISO-8859-1"?>
<!DOCTYPE favourites [ <!ENTITY xxe SYSTEM "file:///etc/passwd" > ]>
<html><head><title>Oliver's Oils</title></head><body>
<h1>Favourites</h1>
<p>Your favourites are listed below, and the shop remembers them for the
next time you come back to it, which is the whole of the feature. The
saved selection was &xxe; and it was written down the day you chose it.</p>
<p><a href="/aroma/basil">Basil</a></p>
</body></html>
"""


def page_of(
    body: bytes = ARTICLE_HTML,
    final_url: str = "https://example.com/notes",
    content_type: str = "text/html",
    charset: Optional[str] = "utf-8",
    status: int = 200,
    redirects: Tuple[str, ...] = (),
) -> FetchedPage:
    """Build a fetched page without fetching it.

    Args:
        body: The bytes of the page.
        final_url: The URL it was served from.
        content_type: The media type.
        charset: The charset the header declared.
        status: The HTTP status.
        redirects: The hops that led to it.

    Returns:
        The page.
    """
    return FetchedPage(
        requested_url=final_url,
        final_url=final_url,
        status=status,
        content_type=content_type,
        body=body,
        charset=charset,
        redirects=redirects,
        fetched_at="2026-01-01T00:00:00+00:00",
    )


def response(
    body: bytes = b"<html><body>a page</body></html>",
    status: int = 200,
    content_type: str = "text/html; charset=utf-8",
    location: Optional[str] = None,
    content_encoding: Optional[str] = None,
) -> RawResponse:
    """Build one answer of one hop.

    Args:
        body: The body, as the wire carried it.
        status: The HTTP status.
        content_type: The ``Content-Type`` header.
        location: The ``Location`` header of a redirect.
        content_encoding: The ``Content-Encoding`` header.

    Returns:
        The answer.
    """
    headers: Dict[str, str] = {"content-type": content_type}
    if location is not None:
        headers["location"] = location
    if content_encoding is not None:
        headers["content-encoding"] = content_encoding
    return RawResponse(status=status, headers=headers, body=body)


def resolver_answering(
    answers: Mapping[str, Sequence[str]],
) -> "CallableResolver":
    """Build a resolver that answers from a table.

    Args:
        answers: The addresses of each host.  A host that is absent does
            not resolve.

    Returns:
        The resolver, which records what it was asked.
    """
    return CallableResolver(answers)


class CallableResolver:
    """A resolver that reads a table, and remembers the questions."""

    def __init__(self, answers: Mapping[str, Sequence[str]]) -> None:
        """Build the resolver.

        Args:
            answers: The addresses of each host.
        """
        self.answers = {host.lower(): tuple(values) for host, values in answers.items()}
        self.asked: List[Tuple[str, int]] = []

    def __call__(self, host: str, port: int) -> Sequence[str]:
        """Resolve a host from the table.

        Args:
            host: The host name.
            port: The port.

        Returns:
            The addresses.

        Raises:
            OSError: The host is not in the table.
        """
        self.asked.append((host, port))
        try:
            return self.answers[host.lower()]
        except KeyError:
            raise OSError(f"the host {host!r} does not resolve") from None


class FakeConnector:
    """A connector that answers from a dictionary and records the asks.

    It implements :class:`~core.web_browser.fetch.Connector` and nothing
    else: it connects to nothing, and it is what makes the fetcher's
    redirects, caps and retries testable without a wire.
    """

    def __init__(
        self,
        answers: Optional[Mapping[str, RawResponse]] = None,
        default: Optional[RawResponse] = None,
        error: Optional[BaseException] = None,
    ) -> None:
        """Build the connector.

        Args:
            answers: The answer of each URL.
            default: The answer of a URL that is not in ``answers``.
            error: The failure to raise instead of answering.  It is
                raised on every ask, which is how a dead wire is tested.
        """
        self.answers = dict(answers or {})
        self.default = default if default is not None else response()
        self.error = error
        self.requests: List[Tuple[str, str, Dict[str, str], int]] = []

    def request(
        self,
        target: ValidatedUrl,
        headers: Mapping[str, str],
        timeout: float,
        limit: int,
    ) -> RawResponse:
        """Answer one request from the table.

        Args:
            target: The URL, with the address the policy validated.
            headers: The headers of the request.
            timeout: The time the request may take.
            limit: The most body bytes to read.

        Returns:
            The answer.

        Raises:
            ConnectorError: The connector was built to fail.
        """
        self.requests.append(
            (target.requested_url, target.address, dict(headers), int(limit))
        )
        if self.error is not None:
            raise self.error
        return self.answers.get(target.requested_url, self.default)

    @property
    def asked_urls(self) -> List[str]:
        """The URLs asked for, in order."""
        return [url for url, _address, _headers, _limit in self.requests]

    @property
    def asked_addresses(self) -> List[str]:
        """The addresses connected to, in order."""
        return [address for _url, address, _headers, _limit in self.requests]


def connector_error(message: str = "the connection was refused") -> ConnectorError:
    """Build the failure of a wire that is not there.

    Args:
        message: The words.

    Returns:
        The error.
    """
    return ConnectorError(message)

#: A page whose ``<title>`` names the site and whose ``<h1>`` names the
#: article - the case where the two disagree and one of them is wanted.
TITLED_HTML = b"""<html><head><title>The Site - An Article</title></head><body>
<article><h1>An Article</h1>
<p>Prose that is long enough to be read as the content of the page rather
than as the furniture around it, which is what the extractor decides.</p>
</article></body></html>
"""

#: A page of links and nothing to read.
LINKS_ONLY_HTML = b"""<html><head><title>Index</title></head><body>
<a href="/a">First</a> <a href="/b">Second</a> <a href="/c">Third</a>
</body></html>
"""

#: A page whose links say what they are in three different ways, and one
#: of them says nothing at all.
LABELS_HTML = b"""<html><head><title>Labels</title></head><body>
<article><p>Prose long enough to be extracted as the content of the page,
with a sentence that carries on for a while after this one ends.</p></article>
<a href="/plain">Plain text</a>
<a href="/titled" title="A titled link"></a>
<a href="/labelled" aria-label="An aria label"></a>
<a href="/bare"></a>
</body></html>
"""
