"""
``core.web_browser`` - a page the agent can read.

The module turns a URL into the page a model can use: a **title**, the
readable content as **Markdown**, and a **numbered set of targets** - the
things the page may be navigated to, which the model names by number.

It is the module that starts where :mod:`core.web_search` ends.  The
search module finds pages and stops: its result is *"a pointer: a title,
a URL and the words around it"*, and it never fetches the page.  This
one begins at the pointer.

The interface:

.. code-block:: python

    from core.web_browser import read_page, BrowserError

    view = read_page("https://example.com/article")

    print(view.title)
    print(view.text)                  # Markdown
    for target in view.targets:
        print(target.id, target.label, target.url)
    print(view.truncated)             # was the text cut
    print(view.warnings)              # what went wrong without being fatal

A refusal is a typed exception with the reason in its message, which is
the part the model reads:

.. code-block:: python

    try:
        view = read_page(url)
    except BrowserError as refusal:
        print(refusal)                # "the answer is application/pdf, not HTML"

The rules the module keeps:

* **Nothing is claimed that was not read.**  A page that needs
  JavaScript is refused by name.  An empty page is refused.  A page that
  merely *looks* like an application shell keeps its text and gains a
  warning, because a wrong hard refusal hides what was there.
* **The numbering is the protocol.**  Targets are numbered from one per
  page.  Today a target is a link; a button or a field is a new value of
  ``kind``, not a new protocol.
* **What was cut is reported.**  ``truncated`` for the text,
  ``dropped_targets`` for the links, ``warnings`` for the rest - the
  caller is never given a page that quietly is not the page.
* **The address is checked where the connection is made.**  The egress
  policy refuses every scheme but HTTP and HTTPS, refuses every address
  that is not public - after resolution, on every redirect hop, pinned so
  that the name cannot be resolved a second time to somewhere else - and
  caps the body, the chain and the media type.
* **Importing the package opens nothing.**  No socket, no DNS, no client
  at import, and the parsers are loaded inside the call that reads a
  page.  Every test of this module runs with the network unplugged.

The module is built on **two seams**, and the second is the one the
future hangs on:

* :class:`~core.web_browser.fetch.Fetcher` - a URL in, a
  :class:`~core.web_browser.model.FetchedPage` out.  The reference
  implementation is one HTTP request with no JavaScript; a browser
  backend answers the same method with the same dataclass, and the parse
  layer does not move.
* :class:`~core.web_browser.fetch.Connector` - one request to a
  *validated address*, so that the policy is enforced where the socket
  is opened and the tests open no socket at all.

The dependency is ``trafilatura`` and ``lxml`` (with ``cssselect``) -
one native tree, libxml2, and nothing else.  The design and the phasing
are ``docs/proposals/web_browser_module.md``.

Category: Core
Retriever Keywords: web, browser, page, read, url, html, markdown, navigation
"""

import logging
from typing import Optional

from .fetch import (
    DEFAULT_ACCEPT,
    DEFAULT_RETRIES,
    DEFAULT_RETRY_BACKOFF,
    DEFAULT_USER_AGENT,
    REDIRECT_STATUSES,
    Connector,
    ConnectorError,
    Fetcher,
    HttpFetcher,
    PinnedHttpConnector,
    RawResponse,
)
from .model import (
    BadScheme,
    BrowserError,
    BudgetExhausted,
    FetchedPage,
    HttpError,
    KIND_LINK,
    NeedsJavaScript,
    NonHtmlContent,
    PageTarget,
    PageView,
    PrivateAddress,
    RedirectLoop,
    StaleTarget,
    Timeout,
    TooLarge,
)
from .parse import (
    DEFAULT_MAX_CHARS,
    DEFAULT_MAX_LABEL_CHARS,
    parse_page,
)
from .policy import (
    DEFAULT_ALLOWED_CONTENT_TYPES,
    DEFAULT_ALLOWED_SCHEMES,
    DEFAULT_MAX_DECOMPRESSED_BYTES,
    DEFAULT_MAX_REDIRECTS,
    DEFAULT_MAX_TARGETS,
    DEFAULT_MAX_WIRE_BYTES,
    DEFAULT_TIMEOUT,
    EgressPolicy,
    ValidatedUrl,
    address_class,
)

logger = logging.getLogger(__name__)

__all__ = [
    "BadScheme",
    "BrowserError",
    "BudgetExhausted",
    "Connector",
    "ConnectorError",
    "DEFAULT_ACCEPT",
    "DEFAULT_ALLOWED_CONTENT_TYPES",
    "DEFAULT_ALLOWED_SCHEMES",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_MAX_DECOMPRESSED_BYTES",
    "DEFAULT_MAX_LABEL_CHARS",
    "DEFAULT_MAX_REDIRECTS",
    "DEFAULT_MAX_TARGETS",
    "DEFAULT_MAX_WIRE_BYTES",
    "DEFAULT_RETRIES",
    "DEFAULT_RETRY_BACKOFF",
    "DEFAULT_TIMEOUT",
    "DEFAULT_USER_AGENT",
    "EgressPolicy",
    "FetchedPage",
    "Fetcher",
    "HttpError",
    "HttpFetcher",
    "KIND_LINK",
    "NeedsJavaScript",
    "NonHtmlContent",
    "PageTarget",
    "PageView",
    "PinnedHttpConnector",
    "PrivateAddress",
    "RawResponse",
    "REDIRECT_STATUSES",
    "RedirectLoop",
    "StaleTarget",
    "Timeout",
    "TooLarge",
    "ValidatedUrl",
    "address_class",
    "default_fetcher",
    "parse_page",
    "read_page",
]


def default_fetcher(
    policy: Optional[EgressPolicy] = None,
    connector: Optional[Connector] = None,
    timeout: Optional[float] = None,
) -> HttpFetcher:
    """Build the fetcher the module ships with.

    The default is the safe one: the default egress policy, which reads
    HTML from public addresses and refuses everything else.  A caller
    that wants another policy says so, and one that wants no policy at
    all has to write a fetcher.

    Args:
        policy: The egress policy.  The default one when it is ``None``.
        connector: The client that carries the request.  The pinned
            standard-library one when it is ``None``.
        timeout: The time one request may take, in seconds.

    Returns:
        The fetcher.
    """
    return HttpFetcher(policy=policy, connector=connector, timeout=timeout)


def read_page(
    url: str,
    fetcher: Optional[Fetcher] = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    max_targets: Optional[int] = None,
) -> PageView:
    """Fetch a URL and read it, in one call.

    The fetcher is built **for this call** when the caller gives none, so
    two calls do not share a policy or a client.  A caller that reads
    more than one page builds a fetcher with :func:`default_fetcher` and
    passes it, which is also the way a test reads a page with no socket.

    Args:
        url: The absolute URL of the page.
        fetcher: The fetcher to use.  :func:`default_fetcher` when it is
            ``None``.
        max_chars: The most characters of Markdown to keep.
        max_targets: The most targets to keep.

    Returns:
        The page.

    Raises:
        BrowserError: The page could not be read, and the refusal names
            why.
    """
    reader = fetcher if fetcher is not None else default_fetcher()
    return parse_page(reader.fetch(url), max_chars=max_chars, max_targets=max_targets)
