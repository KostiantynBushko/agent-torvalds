"""
The cleaning between the wire and the model.

An engine answers in HTML, in a JSON body whose fields are HTML, and
with URLs that are neither the URL of the page nor absolute.  This
module is the one place where that is dealt with, so that a caller of
:mod:`core.web_search` never meets a ``<b>`` in a title, an ``&amp;`` in
a snippet, or a ``//duckduckgo.com/l/?uddg=...`` where a page should be.

The rules:

* **A title and a snippet are text.**  Tags are removed, entities are
  unescaped, and a run of whitespace - including the non-breaking space
  an engine likes to use - becomes one space.
* **A tracking parameter is not part of the page.**  ``utm_*``,
  ``gclid``, ``fbclid`` and their family identify the visit, not the
  document, so the canonical URL drops them.  The rest of the query is
  kept, and sorted, so that two visits of one page compare equal.
* **The canonical form is for comparison and for following.**  It is
  lowercase in the scheme and the host, has no fragment, no default
  port and no trailing slash - and it is still a URL a reader can open.
  What it does **not** do is change the host: dropping ``www.`` would
  merge two sites whose owner did not say they are one.
* **A URL that is not the web is not a result.**  ``mailto:``,
  ``javascript:``, a relative path that resolved to nothing: the
  canonical form of such a URL is the empty string, and the engine
  drops the result rather than reporting it.
* **A redirect wrapper is unwrapped, and only a known one.**
  DuckDuckGo, Google and the Facebook shim put the target in a
  parameter of their own, and Bing puts it in a parameter of its own
  encoded in base64url; a URL of any other host is left as it is,
  because a wrapper this module does not know is a page it must not
  guess about.

Category: Core
Retriever Keywords: search, url, canonical, html, cleaning, deduplication
"""

import base64
import html
import re
import urllib.parse

#: The query parameters that identify the visit, never the document.
TRACKING_PARAMETERS = frozenset(
    {
        "gclid",
        "fbclid",
        "msclkid",
        "yclid",
        "igshid",
        "mc_cid",
        "mc_eid",
        "ref_src",
        "spm",
        "_ga",
        "_gl",
    }
)

#: The prefixes of the parameters that do the same, by family.
TRACKING_PREFIXES = ("utm_",)

#: The schemes a result may point at.
WEB_SCHEMES = ("http", "https")

#: The parameter that carries the real URL, by the host of the wrapper.
REDIRECT_PARAMETERS = {
    "duckduckgo.com": "uddg",
    "html.duckduckgo.com": "uddg",
    "google.com": "q",
    "www.google.com": "q",
    "l.facebook.com": "u",
}

#: The hosts of the wrapper Bing puts around a result link.
BING_WRAPPER_HOSTS = frozenset({"bing.com", "www.bing.com"})

#: The parameter of that wrapper which carries the target.  Its value is
#: **not** a URL and not URL-encoded: it is base64url behind a prefix of
#: the engine's own, which is why the wrapper is decoded and not listed
#: in :data:`REDIRECT_PARAMETERS`.
BING_WRAPPER_PARAMETER = "u"

#: The path the wrapper lives under.  A page of Bing that is not the
#: wrapper is a page, and its ``u`` is its own.
BING_WRAPPER_PATH = "/ck/"

#: The prefix the engine puts in front of the encoded target.
_BING_WRAPPER_PREFIX = "a1"

_SCRIPT = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def clean_text(value: str) -> str:
    """Turn a fragment from an engine into text.

    Args:
        value: The fragment, with entities and whitespace in it.

    Returns:
        The text: the entities unescaped, every run of whitespace
        collapsed into one space, and nothing at either end.
    """
    if not value:
        return ""
    return _SPACE.sub(" ", html.unescape(value)).strip()


def strip_tags(value: str) -> str:
    """Remove the markup from a fragment of HTML, and clean what is left.

    The content of a ``<script>`` and of a ``<style>`` goes with the
    tag: it is not text a reader is meant to see, and a snippet that
    quotes it quotes the wrong thing.

    Args:
        value: The fragment.

    Returns:
        The text of the fragment.
    """
    if not value:
        return ""
    return clean_text(_TAG.sub(" ", _SCRIPT.sub(" ", value)))


def is_web_url(url: str) -> bool:
    """Whether a URL points at the web.

    Args:
        url: The URL, absolute or not.

    Returns:
        ``True`` when the scheme is HTTP or HTTPS and a host is there.
    """
    if not url:
        return False
    parts = urllib.parse.urlsplit(url.strip())
    return parts.scheme.lower() in WEB_SCHEMES and bool(parts.netloc)


def absolute_url(base: str, href: str) -> str:
    """Resolve a URL an engine gave against the page it gave it on.

    Args:
        base: The URL of the page the link was found on.
        href: The link, absolute or relative.

    Returns:
        The absolute URL, or the empty string when it does not point at
        the web.
    """
    if not href:
        return ""
    joined = urllib.parse.urljoin(base, href.strip())
    return joined if is_web_url(joined) else ""


def _is_tracking(name: str) -> bool:
    """Whether a query parameter only identifies the visit.

    Args:
        name: The name of the parameter.

    Returns:
        ``True`` when the parameter is dropped from the canonical URL.
    """
    lowered = name.lower()
    return lowered in TRACKING_PARAMETERS or lowered.startswith(TRACKING_PREFIXES)


def canonical_url(url: str) -> str:
    """The form of a URL that two answers can be compared by.

    Args:
        url: The URL, absolute.

    Returns:
        The canonical URL, or the empty string when the URL does not
        point at the web.
    """
    if not url:
        return ""
    parts = urllib.parse.urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme not in WEB_SCHEMES or not parts.netloc:
        return ""
    netloc = parts.netloc.lower()
    if scheme == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]
    elif scheme == "https" and netloc.endswith(":443"):
        netloc = netloc[:-4]
    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/") or "/"
    pairs = [
        (name, value)
        for name, value in urllib.parse.parse_qsl(
            parts.query, keep_blank_values=True
        )
        if not _is_tracking(name)
    ]
    pairs.sort()
    return urllib.parse.urlunsplit(
        (scheme, netloc, path, urllib.parse.urlencode(pairs), "")
    )


def bing_target(query: str) -> str:
    """Read the target out of the query of the wrapper of Bing.

    The wrapper carries it base64url-encoded behind a prefix of the
    engine's own, so the decoding is a guess that is checked: what comes
    out has to be a URL of the web, and a value that does not decode
    into one is a wrapper this module does not read.

    Args:
        query: The query string of the wrapper, without the ``?``.

    Returns:
        The URL of the page, or the empty string when the wrapper does
        not carry one.
    """
    values = urllib.parse.parse_qs(query).get(BING_WRAPPER_PARAMETER)
    if not values:
        return ""
    value = values[0].strip()
    candidates = []
    if value.startswith(_BING_WRAPPER_PREFIX):
        candidates.append(value[len(_BING_WRAPPER_PREFIX):])
    candidates.append(value)
    for candidate in candidates:
        if not candidate:
            continue
        padding = "=" * (-len(candidate) % 4)
        try:
            decoded = base64.urlsafe_b64decode(candidate + padding)
        except ValueError:
            continue
        target = decoded.decode("utf-8", "replace").strip()
        if is_web_url(target):
            return target
    return ""


def unwrap_redirect(url: str) -> str:
    """Take a URL out of the redirect wrapper of a known engine.

    The wrappers of :data:`REDIRECT_PARAMETERS` carry their target
    URL-encoded in a parameter; the wrapper of Bing carries it in
    base64url, and :func:`bing_target` is what reads it.

    Args:
        url: The URL the engine gave.

    Returns:
        The URL of the page, or the URL itself when it is not a wrapper
        this module knows.
    """
    if not url:
        return url
    parts = urllib.parse.urlsplit(url.strip())
    host = parts.netloc.lower()
    if host in BING_WRAPPER_HOSTS and parts.path.startswith(BING_WRAPPER_PATH):
        target = bing_target(parts.query)
        if target:
            return target
    parameter = REDIRECT_PARAMETERS.get(host)
    if parameter is None:
        return url
    values = urllib.parse.parse_qs(parts.query).get(parameter)
    if not values:
        return url
    target = values[0].strip()
    return target if is_web_url(target) else url
