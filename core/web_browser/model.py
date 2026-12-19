"""
The contract of the module: three frozen dataclasses, and the words of a
refusal.

A caller of ``core.web_browser`` has to know three types, and a
hierarchy of one exception, and nothing else:

* :class:`FetchedPage` - the bytes of a page and the facts about the
  request that carried them.  It is never the *interpretation* of those
  bytes: that is :class:`PageView`, and the split is what lets the origin
  of the bytes move without the reading of them moving with it.  A page
  fetched by an HTTP client and a page rendered by a browser are the same
  dataclass, because ``trafilatura`` and ``lxml`` do not care who
  produced the HTML.
* :class:`PageTarget` - one numbered thing the page may be navigated to.
  Today the kind is always ``"link"``; the field is a string rather than
  a link-only type, so that a button or a field is a new *value* and not
  a new protocol.
* :class:`PageView` - the page as the model reads it: a title, Markdown,
  the numbered targets, and an honest account of what was cut.

The refusals are typed, and each message names the thing that is wrong.
That is the whole point of the vocabulary: a model that reads *"the
answer is ``application/pdf``, not HTML"* has learned in one line what a
refusal that says only "error" costs it a turn to discover.  A refusal
that is silent is worse than a refusal: it is a page that looks read.

The two refusals this layer does not raise - :class:`StaleTarget` and
:class:`BudgetExhausted` - are named here anyway, because the vocabulary
is the interface, and a name added to it later is a name every caller
has to be taught.  The session that raises them is the part of the
module that holds the numbering and the budget.

Category: Core
Retriever Keywords: web, browser, page, target, view, dataclass, refusal
"""

from dataclasses import dataclass
from typing import Optional, Tuple

__all__ = [
    "BadScheme",
    "BrowserError",
    "BudgetExhausted",
    "FetchedPage",
    "HttpError",
    "KIND_LINK",
    "NeedsJavaScript",
    "NonHtmlContent",
    "PageTarget",
    "PageView",
    "PrivateAddress",
    "RedirectLoop",
    "StaleTarget",
    "Timeout",
    "TooLarge",
]

#: The kind of a target that is a link.  The one kind phase 1 produces.
KIND_LINK = "link"


@dataclass(frozen=True)
class FetchedPage:
    """The bytes of a page, and the facts about the request.

    Nothing here is an interpretation: the bytes are **undecoded**, the
    content type is the media type **as the server declared it**, and the
    body is not text.  Reading the page is the job of
    :mod:`core.web_browser.parse`, and keeping the two apart is what
    makes the fetch layer replaceable by one that renders JavaScript
    without the parse layer noticing.
    """

    #: What was asked for, absolute.
    requested_url: str

    #: The URL the page was actually served from, after every redirect,
    #: absolute.  It is the base every relative link is resolved against.
    final_url: str

    #: The HTTP status of the last hop.
    status: int

    #: The media type only - no parameters, lowercased.  ``text/html``
    #: rather than ``text/html; charset=UTF-8``.
    content_type: str

    #: The body, as the wire carried it and decompressed.  A client that
    #: asks for HTML and keeps gzip bytes has not read the page.
    body: bytes

    #: The charset the header declared, or ``None``.  It is a statement
    #: of the server and not a fact: the document may declare another,
    #: and the parser is allowed to disagree with both.
    charset: Optional[str] = None

    #: Every hop of the redirect chain, in order, absolute.  Empty when
    #: the server did not redirect.
    redirects: Tuple[str, ...] = ()

    #: When the page was fetched, ISO-8601, from the clock the fetcher
    #: was built with.  Empty when the caller does not care.
    fetched_at: str = ""

    @property
    def ok(self) -> bool:
        """Whether the status is one of success."""
        return 200 <= self.status < 300


@dataclass(frozen=True)
class PageTarget:
    """One numbered thing the page may be navigated to.

    The numbering is the protocol.  A model that has read a view says
    "follow 3", and on the day a target is a button rather than a link
    it says "follow 3" still - what changes is what the number means
    below the protocol, which is the only place it should change.
    """

    #: The identifier of the target **within its view**, 1-based and
    #: unique.  It is not an identifier within the session: a new page is
    #: a new numbering, and an id from the previous view is refused as
    #: :class:`StaleTarget` rather than guessed at.
    id: int

    #: What the target is.  ``"link"`` today; ``"button"`` and
    #: ``"field"`` when a backend can act on them.
    kind: str

    #: The text a reader would click on, cleaned.  When a link carries no
    #: text, the label is what the page says about it - its ``title``,
    #: its ``aria-label``, or the address it points at.
    label: str

    #: The address the target points at, absolute and canonical.  ``None``
    #: when the kind is not a thing that has an address.
    url: Optional[str] = None

    #: Whether the target is on the host of the page that carried it.
    #: The field is reported and nothing more: what to do with a link
    #: that leaves the site is the decision of the caller, not of the
    #: parse layer.
    same_origin: bool = False


@dataclass(frozen=True)
class PageView:
    """The page as the model reads it.

    Three decisions of this class are worth their own paragraph.

    **Markdown, not HTML and not flattened text.**  Headings survive,
    list structure survives, links survive, tables survive - and it
    costs a fraction of the tokens of markup.  Flattened text would lose
    the structure an agent needs in order to *navigate* what it read;
    HTML would spend the context on ``<div>``.

    **Characters, not tokens.**  The module cannot know the tokenizer of
    the model behind it, and a module that guesses is a module that is
    wrong after the next model swap.  The text is cut at a character
    budget, :attr:`truncated` says that it was, and the conversion to
    tokens is the work of the caller that owns the tokenizer.

    **``warnings``, not silence.**  A heuristic that guesses "this page
    is a JavaScript shell" can be wrong, and a wrong hard refusal is
    worse than a soft one - it hides the text that *was* there.  So the
    suspicion is a warning on a view that still carries its text, and
    only an empty body is a typed refusal.
    """

    #: The address of the page, absolute and after the redirects.
    url: str

    #: The title of the page, as text.  The one the page states about
    #: itself, in the order that matters: what the extractor read as the
    #: heading of the content, then ``<title>``, then the first ``<h1>``.
    title: str

    #: The readable content, as Markdown.
    text: str

    #: The things the page may be navigated to, in document order,
    #: numbered from 1, deduplicated by canonical URL.  The links that
    #: point outside the web - ``mailto:``, ``javascript:`` - are not
    #: targets and are not counted against the budget: they cannot be
    #: fetched, so offering them to a model would be an offer it must
    #: refuse.
    targets: Tuple[PageTarget, ...] = ()

    #: How many links were cut by the target budget.  Reported even when
    #: it is zero, because a page whose list was cut is a page whose text
    #: does not match its targets, and the caller has to know.
    dropped_targets: int = 0

    #: Whether :attr:`text` was cut by the character budget.
    truncated: bool = False

    #: What went wrong without being fatal - a page that is probably a
    #: JavaScript shell but carried some text, a document whose links
    #: could not be parsed, a charset the header named that the document
    #: contradicts.
    warnings: Tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        """Whether the page carried no readable text at all."""
        return not self.text.strip()


class BrowserError(Exception):
    """The base of every refusal of the module.

    Catching this is catching "the page could not be read, and here is
    why".  Every subclass carries the reason in its message, because the
    message is the part the model reads.
    """


class BadScheme(BrowserError):
    """The address is not one the module will fetch.

    The message names the scheme it got and the ones it accepts:
    ``http`` and ``https``, and nothing else.  ``file:`` reads the disk
    of the operator, ``data:`` hides a payload behind a scheme, and
    ``dict:`` was a joke with a socket attached.
    """


class PrivateAddress(BrowserError):
    """The address resolves to a machine the module will not reach.

    The message names the class - loopback, private, link-local,
    unique-local, multicast, unspecified, reserved - and the address
    itself.  This is the refusal that keeps the agent from reading the
    metadata endpoint of the machine it runs on.
    """


class NonHtmlContent(BrowserError):
    """The answer is not a page.

    The message names the media type the server declared, so that a
    model that asked for a PDF learns that it asked for a PDF instead of
    being handed bytes it cannot read.
    """


class TooLarge(BrowserError):
    """The answer is bigger than the cap that applies to it.

    The message names the cap and the size.  Compression counts twice:
    the bytes off the wire are capped, and the bytes after decompression
    are capped by a larger ceiling, because a small compressed body is
    allowed to become a large one and not an unbounded one.
    """


class RedirectLoop(BrowserError):
    """The redirect chain is longer than the cap, or repeats a hop.

    The message names the chain, in order, because the loop is in the
    chain and the chain is what a human needs to see to fix it.
    """


class HttpError(BrowserError):
    """The server answered with a status of failure, after the retries.

    It is raised as an exception rather than returned as a
    :class:`FetchedPage` with ``ok == False``, because a page that is a
    ``404`` is not a page: the caller asked for content, and there is
    none.
    """

    def __init__(self, message: str, status: int = 0, url: str = "") -> None:
        """Build the refusal.

        Args:
            message: The words, naming the status and the final URL.
            status: The HTTP status that failed.
            url: The URL that answered with it.
        """
        super().__init__(message)
        self.status = status
        self.url = url


class NeedsJavaScript(BrowserError):
    """The page has no content without rendering, and this does not render.

    The honest version of this refusal is what stops a model from
    explaining a page it never read: the message says that the page is
    an application shell, that reading it requires rendering, and that
    this implementation does not render.
    """


class StaleTarget(BrowserError):
    """There is no target with that id in the view the caller holds.

    Raised by the session, not by this layer.  The message names the
    range of ids that is valid, so that the model's next turn is a
    corrected action rather than a second guess.
    """


class BudgetExhausted(BrowserError):
    """A budget of the session is spent.

    Raised by the session, not by this layer.  The message names
    *which* budget and its value, because "no more pages" is not an
    instruction a model can act on.
    """


class Timeout(BrowserError):
    """The clock ran out, whatever the network thought of it.

    It is the module's own limit and not the report of a library, so
    that a caller catches one type whether the clock that expired was
    the socket's or the session's.
    """
