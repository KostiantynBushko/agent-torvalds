"""
The wire of the module - and the second, narrower seam.

A provider reads the answer of an engine from an **HTTP transport**,
not from a socket of its own.  That is the seam that makes the parsers
testable: a test hands the parser a recorded answer through a stub
transport, and no test of this module opens a connection.

:class:`UrllibTransport` is the reference transport, and it is written
on the standard library alone - the module brings no dependency of its
own.  A host that already pays for ``requests`` or ``httpx`` writes a
transport of its own, implements :class:`HttpTransport` and changes
nothing else.

The rules the reference transport keeps:

* **An HTTP status is an answer.**  A ``404`` comes back as a
  :class:`HttpResponse` with ``status = 404`` and ``ok = False``; it is
  the provider that turns it into a :class:`ProviderError`, because
  only the provider knows what its engine means by it.
* **A failure of the wire is an error, after one retry.**  A refused
  connection, a timeout or a truncated stream raises
  :class:`TransportError`, and it raises it after the retry the
  transport was built with - never on the first try, when the second
  one would have worked.
* **An answer has a ceiling.**  The body is read up to a limit and no
  further, so a wrong URL cannot fill the memory of the agent.
* **The module writes to the log under DEBUG, and nothing else.**

Category: Core
Retriever Keywords: search, transport, http, seam, urllib, retry, timeout
"""

import http.client
import logging
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Dict, Mapping, Optional, Protocol, runtime_checkable

logger = logging.getLogger(__name__)

#: The time a request may take, in seconds.
DEFAULT_TIMEOUT = 10.0

#: How many times a failed request is tried again.
DEFAULT_RETRIES = 1

#: The wait before the first retry, in seconds.  The second wait is
#: twice this, and so on.
DEFAULT_RETRY_BACKOFF = 0.5

#: The largest body the transport reads, in bytes.
DEFAULT_MAX_BYTES = 5 * 1024 * 1024

#: The agent that asks for the page.  An engine that sees no name sees
#: a script, and answers it with a challenge instead of a result page.
DEFAULT_USER_AGENT = (
    "agent-torvalds/1.0 (+https://github.com/KostiantynBushko/agent-torvalds)"
)


class TransportError(Exception):
    """The wire did not carry an answer.

    It is raised after the retries of the transport are spent, and it
    is what a provider turns into its own :class:`ProviderError`.
    """


@dataclass(frozen=True)
class HttpResponse:
    """An answer off the wire - the status, the body and the headers.

    The body is **text**: the transport decodes it with the charset the
    server declared, or with UTF-8, and a byte it cannot decode becomes
    the replacement character rather than an error.  A search page with
    one unreadable byte in it is still a search page.
    """

    #: The URL the answer came from - after the redirects, when the
    #: server redirected.
    url: str

    #: The HTTP status.
    status: int

    #: The body, decoded into text.
    body: str

    #: The headers of the answer, lowercased by the server and not by
    #: this module.
    headers: Dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """Whether the status is one of success."""
        return 200 <= self.status < 300


@runtime_checkable
class HttpTransport(Protocol):
    """What a provider needs of the wire.

    A transport is one method: ask for a URL, and get text back or a
    :class:`TransportError`.  Everything a real HTTP client does
    besides that - a session, a proxy, a cache of the connection - is
    the business of the class that implements it.
    """

    def get(
        self,
        url: str,
        params: Optional[Mapping[str, str]] = None,
        headers: Optional[Mapping[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> HttpResponse:
        """Read a URL.

        Args:
            url: The absolute URL.
            params: The query parameters, appended to the URL.  A
                parameter whose value is ``None`` is left out.
            headers: The headers of the request, over the ones the
                transport sets itself.
            timeout: The time the request may take, in seconds.  The
                default of the transport when it is ``None``.

        Returns:
            The answer, whatever its status.

        Raises:
            TransportError: The wire did not carry an answer.
        """
        ...


def _with_params(
    url: str, params: Optional[Mapping[str, str]]
) -> str:
    """Append the query parameters to a URL.

    Args:
        url: The URL, with or without a query of its own.
        params: The parameters to append.  A value of ``None`` is left
            out, and an empty set of parameters changes nothing.

    Returns:
        The URL with the parameters.
    """
    if not params:
        return url
    pairs = [(key, str(value)) for key, value in params.items() if value is not None]
    if not pairs:
        return url
    separator = "&" if urllib.parse.urlsplit(url).query else "?"
    return f"{url}{separator}{urllib.parse.urlencode(pairs)}"


def _charset_of(headers: object) -> Optional[str]:
    """Read the charset an answer declared.

    Args:
        headers: The headers of the answer - anything with the method
            of ``http.client.HTTPMessage``, or nothing that has one.

    Returns:
        The charset, or ``None`` when the answer declared none.
    """
    reader = getattr(headers, "get_content_charset", None)
    if reader is None:
        return None
    try:
        return reader()
    except (AttributeError, LookupError):  # pragma: no cover - a broken header
        return None


class UrllibTransport:
    """The reference transport - the standard library, and no more.

    The opener and the sleep are **parameters**, not globals: a test
    hands in an opener that answers from a fixture and a sleep that
    records the wait, and the transport is exercised without a socket
    and without a pause.
    """

    def __init__(
        self,
        timeout: float = DEFAULT_TIMEOUT,
        retries: int = DEFAULT_RETRIES,
        retry_backoff: float = DEFAULT_RETRY_BACKOFF,
        max_bytes: int = DEFAULT_MAX_BYTES,
        user_agent: str = DEFAULT_USER_AGENT,
        opener: object = None,
        sleep=None,
    ) -> None:
        """Build the transport.

        Args:
            timeout: The time a request may take, in seconds.
            retries: How many times a failed request is tried again.
            retry_backoff: The wait before the first retry, in seconds.
            max_bytes: The largest body the transport reads.
            user_agent: The name the request carries.
            opener: The opener of the standard library - anything with
                the ``open(request, timeout)`` method.
            sleep: The function that waits between retries.
        """
        self.timeout = float(timeout)
        self.retries = max(0, int(retries))
        self.retry_backoff = max(0.0, float(retry_backoff))
        self.max_bytes = int(max_bytes)
        self.user_agent = user_agent
        self._opener = (
            opener if opener is not None else urllib.request.build_opener()
        )
        self._sleep = sleep if sleep is not None else time.sleep

    def get(
        self,
        url: str,
        params: Optional[Mapping[str, str]] = None,
        headers: Optional[Mapping[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> HttpResponse:
        """Read a URL, with one retry by default.

        Args:
            url: The absolute URL.
            params: The query parameters, appended to the URL.
            headers: The headers of the request, over the ones the
                transport sets itself.
            timeout: The time the request may take, in seconds.

        Returns:
            The answer, whatever its status.

        Raises:
            TransportError: The wire did not carry an answer, and the
                retries are spent.
        """
        target = _with_params(url, params)
        request_headers = {
            "User-Agent": self.user_agent,
            "Accept-Encoding": "identity",
        }
        if headers:
            request_headers.update(headers)
        effective_timeout = self.timeout if timeout is None else float(timeout)
        attempt = 0
        while True:
            try:
                return self._fetch(target, request_headers, effective_timeout)
            except TransportError:
                raise
            except (
                urllib.error.URLError,
                socket.timeout,
                TimeoutError,
                ConnectionError,
                http.client.HTTPException,
                OSError,
            ) as error:
                attempt += 1
                if attempt > self.retries:
                    logger.debug("GET %s failed: %s", target, error)
                    raise TransportError(f"GET {target} failed: {error}") from error
                delay = self.retry_backoff * attempt
                logger.debug(
                    "GET %s failed (%s); retrying in %.2fs", target, error, delay
                )
                self._sleep(delay)

    def _fetch(
        self, target: str, headers: Dict[str, str], timeout: float
    ) -> HttpResponse:
        """Read one URL, once.

        Args:
            target: The URL with its parameters.
            headers: The headers of the request.
            timeout: The time the request may take, in seconds.

        Returns:
            The answer, whatever its status.

        Raises:
            TransportError: The body is larger than the ceiling.
        """
        request = urllib.request.Request(target, headers=headers)
        try:
            response = self._opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            body = self._safe_read(error)
            logger.debug("GET %s -> HTTP %s", target, error.code)
            return HttpResponse(
                url=target,
                status=int(error.code),
                body=body,
                headers=dict(getattr(error, "headers", {}) or {}),
            )
        with response:
            status = int(getattr(response, "status", 200) or 200)
            body = self._decode(response, target)
            final_url = getattr(response, "geturl", None)
            final_url = final_url() if callable(final_url) else target
            answer_headers = dict(getattr(response, "headers", {}) or {})
        logger.debug(
            "GET %s -> HTTP %s, %d characters", target, status, len(body)
        )
        return HttpResponse(
            url=final_url or target,
            status=status,
            body=body,
            headers=answer_headers,
        )

    def _decode(self, response: object, target: str) -> str:
        """Read the body of an answer into text.

        Args:
            response: The open answer.
            target: The URL, for the message of an error.

        Returns:
            The body as text.

        Raises:
            TransportError: The body is larger than the ceiling.
        """
        raw = response.read(self.max_bytes + 1)
        if len(raw) > self.max_bytes:
            raise TransportError(
                f"the answer of {target} is larger than {self.max_bytes} bytes"
            )
        charset = _charset_of(getattr(response, "headers", None))
        return raw.decode(charset or "utf-8", errors="replace")

    def _safe_read(self, error: urllib.error.HTTPError) -> str:
        """Read the body of an error answer, when it has one.

        Args:
            error: The error the opener raised.

        Returns:
            The body as text, empty when it could not be read.
        """
        try:
            return error.read(self.max_bytes).decode("utf-8", errors="replace")
        except Exception:  # pragma: no cover - a body that cannot be read
            return ""
