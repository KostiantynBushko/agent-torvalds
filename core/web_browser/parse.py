"""
The reading of a page: HTML in, a view out - Markdown, a title, and
numbered targets.

This is the layer the browser backend inherits unchanged.  It is given
bytes and the facts about the request that produced them, and it returns
the page as the model reads it.  Nothing here knows whether the bytes
came off a socket or out of a rendered DOM, and that is the point of the
split: ``trafilatura`` and ``lxml`` do not care who produced the HTML.

The rules:

* **Markdown, and the structure with it.**  Headings, lists, tables and
  links survive the extraction, because a model that has to navigate what
  it read needs the structure of it.  The extraction is
  ``trafilatura``'s, with the flags that keep those four.
* **Targets are in document order, numbered from one, and unique by
  canonical URL.**  A page repeats the same link in its header, its body
  and its footer; the model gets it once, at the place it first appears.
  A link that does not point at the web is not a target at all - it
  cannot be fetched, so offering it would be offering a refusal.
* **The title is the one the page states.**  What the extractor reads as
  the heading of the content comes first, then ``<title>``, then the
  first ``<h1>``.  A page whose ``<title>`` is the name of the site and
  whose ``<h1>`` is the name of the article is a page whose reader wants
  the article.
* **The character budget is a character budget.**  The module cannot
  know the tokenizer of the model behind it, so it counts characters,
  says ``truncated``, and leaves the conversion to the caller.
* **A suspicion is a warning; a fact is a refusal.**  A page that looks
  like a JavaScript shell but carried some text keeps the text and gains
  a warning.  A page with no body, or a shell with no text, is
  :class:`~core.web_browser.model.NeedsJavaScript` - the model is told
  it could not read the page, rather than shown an empty one.
* **Nothing the page declares is obeyed.**  The prolog - an XML
  declaration and a document type declaration with its internal subset -
  is removed before a parser sees it.  A page is untrusted input: an
  entity is how a declaration asks a parser to read a file or open a
  socket, and in HTML an entity reference is text.  Nothing a page
  declares is resolved, read from disk or fetched.

**Importing this module imports no parser.**  ``trafilatura`` pulls in
``lxml`` and a native library, and the module that owns the tool must
not pay for that at import time; the parsers are loaded inside the call
that needs them, and a missing one is reported as itself.

Category: Core
Retriever Keywords: web, browser, parse, html, markdown, lxml, trafilatura, links
"""

import importlib
import logging
import re
import urllib.parse
import warnings
from functools import lru_cache
from typing import List, Optional, Set, Tuple

from ..web_search.normalize import absolute_url, canonical_url, clean_text
from .model import (
    FetchedPage,
    KIND_LINK,
    NeedsJavaScript,
    PageTarget,
    PageView,
)
from .policy import DEFAULT_MAX_TARGETS

logger = logging.getLogger(__name__)

#: The most characters of Markdown a view carries.  A fifty-kilobyte
#: article is several thousand tokens, and the model has to be told when
#: it is reading an excerpt rather than a page.
DEFAULT_MAX_CHARS = 40_000

#: The most characters of a target's label.  A label is a label, not a
#: paragraph: an anchor wrapping a whole card would otherwise spend the
#: context of the model on one link.
DEFAULT_MAX_LABEL_CHARS = 200

#: What an application shell looks like before it renders, by the id of
#: the container the framework mounts into.
SHELL_CONTAINERS = ("root", "app", "__next", "__nuxt", "app-root", "mount")

#: The bytes that open a document, and the encoding they announce.
_BOMS = (
    (b"\xef\xbb\xbf", "utf-8-sig"),
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe", "utf-16"),
    (b"\xfe\xff", "utf-16"),
)

_META_CHARSET = re.compile(
    rb"""charset\s*=\s*["']?\s*([a-zA-Z0-9_\-:.]+)""", re.IGNORECASE
)
_XML_DECLARATION = re.compile(r"^\s*<\?xml[^>]*\?>", re.IGNORECASE)

#: The document type declaration, its internal subset included.  An
#: internal subset is where an entity is declared, and an entity is how a
#: declaration reaches a file or a socket.  Disallowing the declaration
#: outright is the mitigation Snyk's lesson on XXE calls the safest, so it
#: is taken here rather than left to the defaults of a parser.
_DOCTYPE = re.compile(
    r"<!DOCTYPE\b(?:[^>\[]|\[[^\]]*\])*>", re.IGNORECASE | re.DOTALL
)


@lru_cache(maxsize=1)
def _extractor():
    """Load the text extractor, once, when a page is read.

    Returns:
        The ``trafilatura`` module.

    Raises:
        ImportError: The dependency is not installed, with the line that
            installs it.
    """
    # ``trafilatura.downloads`` imports ``urllib3.contrib.socks`` while it is
    # itself being imported.  urllib3 warns from there when PySocks - its
    # optional SOCKS extra - is absent, and the import then fails with
    # ``No module named 'socks'``, which trafilatura catches: it runs without
    # proxy support.  The message is about a transport this module never uses,
    # because the fetch is ``http.client`` and trafilatura's own downloads are
    # never called - a page arrives here already fetched.  It is silenced at
    # this one site, and for this one message, so that every other warning
    # still reaches the caller.
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore", message=r"SOCKS support in urllib3 requires"
            )
            return importlib.import_module("trafilatura")
    except ImportError as error:  # pragma: no cover - a deployment fault
        raise ImportError(
            "reading a page needs 'trafilatura', which is declared in "
            "requirements.txt: pip install trafilatura"
        ) from error


@lru_cache(maxsize=1)
def _dom():
    """Load the DOM builder, once, when a page is read.

    Returns:
        The ``lxml.html`` module.

    Raises:
        ImportError: The dependency is not installed, with the line that
            installs it.
    """
    try:
        return importlib.import_module("lxml.html")
    except ImportError as error:  # pragma: no cover - a deployment fault
        raise ImportError(
            "reading the links of a page needs 'lxml' and 'cssselect', which "
            "are declared in requirements.txt: pip install lxml cssselect"
        ) from error


def parse_page(
    page: FetchedPage,
    max_chars: int = DEFAULT_MAX_CHARS,
    max_targets: Optional[int] = None,
) -> PageView:
    """Read a fetched page into the view the model is given.

    Args:
        page: The bytes of the page and the facts about the request.
        max_chars: The most characters of Markdown to keep.
        max_targets: The most targets to keep.  The cap of the policy
            when it is ``None``.

    Returns:
        The page: its title, its Markdown, its numbered targets, and what
        was cut.

    Raises:
        NeedsJavaScript: The page carried no body, or it is an
            application shell with no text in it - reading it requires
            rendering, and this implementation does not render.
    """
    budget = DEFAULT_MAX_TARGETS if max_targets is None else int(max_targets)
    warnings: List[str] = []
    if not page.body.strip():
        raise NeedsJavaScript(
            f"{page.final_url!r} carried an empty body; a page with no HTML "
            f"at all is what an application shell looks like before it "
            f"renders, and this implementation does not render"
        )
    text = _without_prolog(_decode(page, warnings))
    document = _document(text, warnings)
    markup = _extractor().extract(
        text,
        url=page.final_url,
        output_format="markdown",
        include_links=True,
        include_tables=True,
        include_comments=False,
        include_formatting=True,
    )
    markdown = (markup or "").strip()
    shell = _shell_reason(document)
    if not markdown and shell:
        raise NeedsJavaScript(
            f"{page.final_url!r} is an application shell ({shell}) with no "
            f"readable text in it: the content is built by JavaScript, and "
            f"this implementation does not render JavaScript"
        )
    if not markdown:
        warnings.append(
            "no readable text was extracted from the page; its targets are "
            "still listed, so it can be navigated but not quoted"
        )
    elif shell:
        warnings.append(
            f"the page looks like an application shell ({shell}); the text "
            f"below may be incomplete because this implementation does not "
            f"render JavaScript"
        )
    title = _title(text, document)
    targets, dropped = _targets(page, document, budget, warnings)
    truncated = len(markdown) > max_chars
    if truncated:
        warnings.append(
            f"the text was cut at {max_chars} characters; this is an excerpt "
            f"of the page, not the whole of it"
        )
        markdown = markdown[:max_chars]
    logger.debug(
        "read %s: %d characters of markdown, %d targets, %d dropped",
        page.final_url,
        len(markdown),
        len(targets),
        dropped,
    )
    return PageView(
        url=page.final_url,
        title=title,
        text=markdown,
        targets=targets,
        dropped_targets=dropped,
        truncated=truncated,
        warnings=tuple(warnings),
    )


def _decode(page: FetchedPage, warnings: List[str]) -> str:
    """Read the body of a page into text.

    The order is the order of authority: a byte order mark is the
    document naming its own encoding; a charset the header declared is
    the server naming it; a declaration inside the document is the
    document naming it too late to be first.  When nobody names one,
    UTF-8, and a byte that cannot be read becomes the replacement
    character rather than an error - a page with one unreadable byte in
    it is still a page.

    Args:
        page: The fetched page.
        warnings: The list a disagreement is appended to.

    Returns:
        The body as text.
    """
    for marker, encoding in _BOMS:
        if page.body.startswith(marker):
            return page.body.decode(encoding, errors="replace")
    declared = _declared_charset(page.body)
    header = (page.charset or "").strip().lower() or None
    if header and declared and _alike(header) != _alike(declared):
        warnings.append(
            f"the header declares the charset {header} and the document "
            f"declares {declared}; the header was used"
        )
    charset = header or declared or "utf-8"
    try:
        return page.body.decode(charset, errors="replace")
    except LookupError:
        warnings.append(
            f"the charset {charset!r} is not one this machine knows; the body "
            f"was read as UTF-8"
        )
        return page.body.decode("utf-8", errors="replace")


def _alike(charset: str) -> str:
    """The name a charset is compared by.

    Args:
        charset: The name, as a header or a document wrote it.

    Returns:
        The name, lowercased, without the aliases that mean UTF-8.
    """
    normalized = charset.strip().lower().replace("_", "-")
    if normalized in ("utf8", "utf-8"):
        return "utf-8"
    return normalized


def _declared_charset(body: bytes) -> Optional[str]:
    """Read the charset a document declares about itself.

    Args:
        body: The bytes of the document.

    Returns:
        The charset, or ``None`` when the document declares none.
    """
    match = _META_CHARSET.search(body[:4096])
    if match is None:
        return None
    return match.group(1).decode("ascii", errors="ignore").lower() or None


def _without_prolog(text: str) -> str:
    """Remove the prolog: the XML declaration and the document type.

    Two things may stand in front of the document, and neither is wanted
    here.  A declaration names the encoding of the page, which is settled
    by the time this runs - and which a Unicode string may not carry, so
    leaving it in costs the page its links.  A document type declaration
    is where an entity is defined: the declaration is how a page asks a
    parser to read a file or open a socket, and this module is given pages
    it did not write.  Removing it is the whole of the mitigation, and it
    also keeps the furniture of the subset out of the text a model reads.

    Args:
        text: The decoded text of the page.

    Returns:
        The text without a prolog, when it had one.
    """
    return _DOCTYPE.sub("", _XML_DECLARATION.sub("", text, count=1), count=1)


def _document(text: str, warnings: List[str]):
    """Build the DOM of a page, and never fail the read for it.

    The text is already extracted by the time the links are wanted, so a
    document that cannot be built costs the page its targets and not its
    content.

    Args:
        text: The text of the page, with its prolog already removed by
            :func:`_without_prolog`.
        warnings: The list a failure is appended to.

    Returns:
        The root of the document, or ``None``.
    """
    if not text.strip():
        return None
    try:
        return _dom().fromstring(text)
    except Exception as error:  # noqa: BLE001 - the page is not this module's fault
        warnings.append(
            f"the document could not be parsed for its links "
            f"({type(error).__name__}: {error}); the text was read without them"
        )
        return None


def _title(text: str, document) -> str:
    """Read the title the page states about itself.

    The extractor is asked first: its answer is the heading of the
    *content*, which is the name of the article on a page whose
    ``<title>`` is the name of the site.  A page it can say nothing
    about is a page whose own markup is asked.

    Args:
        text: The decoded text of the page.
        document: The DOM, or ``None``.

    Returns:
        The title, cleaned, or the empty string.
    """
    try:
        metadata = _extractor().extract_metadata(text)
    except Exception as error:  # noqa: BLE001 - a title is not worth a page
        logger.debug("no metadata could be read: %s", error)
        metadata = None
    if metadata is not None:
        stated = clean_text(getattr(metadata, "title", "") or "")
        if stated:
            return stated
    return _title_from_document(document)


def _title_from_document(document) -> str:
    """Read the title out of the DOM.

    Args:
        document: The DOM, or ``None``.

    Returns:
        The text of ``<title>``, or of the first ``<h1>``, or the empty
        string.
    """
    if document is None:
        return ""
    for selector in ("title", "h1"):
        try:
            found = document.cssselect(selector)
        except Exception:  # pragma: no cover - a document without a root
            continue
        for element in found:
            text = clean_text(element.text_content() or "")
            if text:
                return text
    return ""


def _shell_reason(document) -> Optional[str]:
    """Guess whether a document is an application shell.

    Two signals, both cheap and both only a suspicion: a document that is
    mostly script, and a mount container of a known framework that holds
    no text.  The caller decides what to do with the answer - a warning
    when there was text, a refusal when there was not - because a
    heuristic that refuses on its own hides pages that were readable.

    Args:
        document: The DOM, or ``None``.

    Returns:
        The reason the page looks like a shell, or ``None``.
    """
    if document is None:
        return None
    total = len(document.text_content() or "")
    scripted = sum(
        len(element.text_content() or "")
        for element in document.xpath("//script|//style|//noscript")
    )
    if total + scripted > 0 and scripted / (total + scripted) > 0.5:
        return "most of the document is script and style, not text"
    for container in SHELL_CONTAINERS:
        try:
            found = document.xpath(f"//*[@id='{container}']")
        except Exception:  # pragma: no cover - a document without a root
            continue
        for element in found:
            if not (element.text_content() or "").strip():
                return f"its #{container} container is empty"
    return None


def _targets(
    page: FetchedPage,
    document,
    budget: int,
    warnings: List[str],
) -> Tuple[Tuple[PageTarget, ...], int]:
    """Turn the links of a document into numbered targets.

    Args:
        page: The fetched page, whose final URL is the base every
            relative link resolves against.
        document: The DOM, or ``None``.
        budget: The most targets to keep.
        warnings: The list a note is appended to when links were cut.

    Returns:
        The targets in document order, numbered from one, and the number
        of links the budget cut.
    """
    if document is None:
        return (), 0
    host = _host(page.final_url)
    seen: Set[str] = set()
    found: List[PageTarget] = []
    try:
        anchors = document.cssselect("a[href]")
    except Exception as error:  # noqa: BLE001 - a document the selector cannot read
        warnings.append(
            f"the links of the page could not be listed "
            f"({type(error).__name__}: {error})"
        )
        return (), 0
    for anchor in anchors:
        address = canonical_url(absolute_url(page.final_url, anchor.get("href") or ""))
        if not address or address in seen:
            continue
        seen.add(address)
        found.append(
            PageTarget(
                id=len(found) + 1,
                kind=KIND_LINK,
                label=_label(anchor, address),
                url=address,
                same_origin=_host(address) == host,
            )
        )
    if len(found) > budget:
        dropped = len(found) - budget
        warnings.append(
            f"{dropped} of {len(found)} links were cut by the target budget of "
            f"{budget}"
        )
        return tuple(found[:budget]), dropped
    return tuple(found), 0


def _label(anchor, address: str) -> str:
    """Read the label of a target.

    Args:
        anchor: The element of the link.
        address: The canonical URL it points at.

    Returns:
        The text a reader would click on; when it has none, what the page
        says about it; when the page says nothing, the address itself.
    """
    for candidate in (
        anchor.text_content(),
        anchor.get("title"),
        anchor.get("aria-label"),
    ):
        text = clean_text(candidate or "")
        if text:
            return text[:DEFAULT_MAX_LABEL_CHARS]
    return address


def _host(url: str) -> str:
    """Read the host of a URL.

    Args:
        url: The absolute URL.

    Returns:
        The host, lowercased, or the empty string.
    """
    return (urllib.parse.urlsplit(url).hostname or "").lower()
