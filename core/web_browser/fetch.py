"""
The seam: a page off the wire, and the client that is allowed to move.

:class:`Fetcher` is one method - a URL in, a :class:`FetchedPage` out -
and it is the whole of what the layer above knows about the network.
Today :class:`HttpFetcher` is the implementation: one HTTP request, one
response, no JavaScript.  Later a browser backend answers the same
method with the same dataclass, and the parse layer, its fixtures and its
tests do not move, because ``trafilatura`` and ``lxml`` do not care who
produced the HTML.

Three rules the reference fetcher keeps, and why:

* **The address the policy validated is the address connected to.**  The
  fetcher does not resolve a host and then hand the name to a client
  that resolves it again: :class:`~core.web_browser.policy.ValidatedUrl`
  carries the address, and the connector connects to it.  A check that
  the name is public, followed by a second lookup that is not checked,
  is the DNS-rebinding hole - the second answer is the attacker's.
  Every redirect is a new hop and is validated again, which closes the
  redirect-to-internal hole the same way.
* **The chain is followed here, not by the client.**  Redirect handling
  that happens inside an HTTP library is redirect handling the policy
  cannot see.  Each hop is resolved, checked and capped by this layer.
* **A body has a ceiling, before and after decompression.**  Both are
  enforced by the policy, and the decompression is bounded as it
  happens: a bomb is refused while it inflates, not after it has been
  allocated.

The connector is a **second seam**, and the reason the tests of this
module open no socket: :class:`PinnedHttpConnector` is the reference
one, and a test hands in a connector that answers from a table.

Category: Core
Retriever Keywords: web, browser, fetch, http, redirect, connector, seam
"""

import http.client
import logging
import socket
import ssl
import time
import urllib.parse
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, Mapping, Optional, Protocol, Tuple, runtime_checkable

from .model import FetchedPage, HttpError, NonHtmlContent, Timeout
from .policy import EgressPolicy, ValidatedUrl

logger = logging.getLogger(__name__)

#: How many times a failed request is tried again.
DEFAULT_RETRIES = 1

#: The wait before the first retry, in seconds.  The second wait is
#: twice this, and so on.
DEFAULT_RETRY_BACKOFF = 0.5

#: The agent that asks for the page.  It is deliberately the identity the
#: search module carries: one agent, one name, and it says what it is.
DEFAULT_USER_AGENT = (
    "agent-torvalds/1.0 (+https://github.com/KostiantynBushko/agent-torvalds)"
)

#: The headers a page request carries.
DEFAULT_ACCEPT = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1"

#: The statuses that move the request somewhere else.
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


def _utc_now() -> str:
    """The clock the module reads when the caller does not give one.

    Returns:
        The time, ISO-8601, in UTC.
    """
    return datetime.now(timezone.utc).isoformat()


class ConnectorError(Exception):
    """The connector could not carry the request.

    It is the connector's own failure - a refused connection, a broken
    TLS handshake, a timeout - and the fetcher turns it into the typed
    refusal the caller reads.
    """


@dataclass(frozen=True)
class RawResponse:
    """One answer of one hop, before the fetcher interprets it."""

    #: The HTTP status.
    status: int

    #: The headers, with lowercase names.
    headers: Dict[str, str] = field(default_factory=dict)

    #: The body, still compressed if the server compressed it.
    body: bytes = b""

    def header(self, name: str) -> str:
        """Read a header by its lowercase name.

        Args:
            name: The name of the header, lowercase.

        Returns:
            The value, or the empty string when the answer carried none.
        """
        return self.headers.get(name.lower(), "")


@runtime_checkable
class Connector(Protocol):
    """What the fetcher needs of a client - one request, one answer.

    A connector is given the address the policy validated and must
    connect to **that address**; it is not given the name again.  A
    connector that resolves anything of its own has broken the contract
    that makes the policy worth having.
    """

    def request(
        self,
        target: ValidatedUrl,
        headers: Mapping[str, str],
        timeout: float,
        limit: int,
    ) -> RawResponse:
        """Carry one request, and read at most ``limit`` bytes of body.

        Args:
            target: The URL, with the validated address to connect to.
            headers: The headers of the request, the ``Host`` included.
            timeout: The time the request may take, in seconds.
            limit: The most body bytes to read.

        Returns:
            The answer, whatever its status.

        Raises:
            ConnectorError: The request was not carried.
        """
        ...


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """An HTTPS connection that connects to an address, not to a name.

    This is the whole of the rebinding defence: the socket goes to the
    address the policy validated, and the certificate is checked against
    the name still - because ``server_hostname`` is the name, and the
    name is what the certificate is about.  One without the other is
    either a bypass or a broken TLS.
    """

    def __init__(
        self,
        host: str,
        port: int,
        connect_address: str,
        timeout: float,
        context: Optional[ssl.SSLContext] = None,
    ) -> None:
        """Build the connection.

        Args:
            host: The name, for the ``Host`` header and for the
                certificate.
            port: The port.
            connect_address: The validated address to connect to.
            timeout: The time the connection may take, in seconds.
            context: The TLS context.  The default of the standard
                library when it is ``None``, which verifies certificates.
        """
        super().__init__(host, port=port, timeout=timeout, context=context)
        self._connect_address = connect_address

    def connect(self) -> None:
        """Open the socket to the validated address, and wrap it in TLS."""
        sock = socket.create_connection(
            (self._connect_address, self.port), self.timeout
        )
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class PinnedHttpConnector:
    """The reference connector - ``http.client``, and a pinned address.

    It is deliberately the standard library: the module brings no
    dependency of its own for the wire, and a host that already pays for
    an asynchronous client writes a connector of its own and changes
    nothing else.

    The socket factory and the TLS context are **parameters**, so that a
    test can hand in a factory that answers without a socket and still
    exercise the pinning, the headers and the read limit.
    """

    def __init__(
        self,
        connect: Optional[Callable] = None,
        context: Optional[ssl.SSLContext] = None,
    ) -> None:
        """Build the connector.

        Args:
            connect: The function that opens a socket -
                ``socket.create_connection`` when it is ``None``.
            context: The TLS context.  The verifying default of the
                standard library when it is ``None``.
        """
        self._connect = connect if connect is not None else socket.create_connection
        self._context = context

    def request(
        self,
        target: ValidatedUrl,
        headers: Mapping[str, str],
        timeout: float,
        limit: int,
    ) -> RawResponse:
        """Carry one request to the validated address.

        Args:
            target: The URL, with its validated address.
            headers: The headers of the request, the ``Host`` included.
            timeout: The time the request may take, in seconds.
            limit: The most body bytes to read.

        Returns:
            The answer, whatever its status.

        Raises:
            ConnectorError: The request was not carried.
        """
        connection = self._connection(target, timeout)
        try:
            connection.request("GET", target.request_target, headers=dict(headers))
            response = connection.getresponse()
            body = response.read(limit + 1)
            status = int(response.status or 0)
            answer_headers = {
                str(name).lower(): str(value)
                for name, value in (response.getheaders() or [])
            }
        except (OSError, http.client.HTTPException, ssl.SSLError) as error:
            logger.debug("GET %s failed: %s", target.requested_url, error)
            raise ConnectorError(
                f"the request to {target.requested_url!r} was not carried: {error}"
            ) from error
        finally:
            try:
                connection.close()
            except Exception:  # pragma: no cover - a connection that cannot close
                pass
        logger.debug(
            "GET %s -> HTTP %s, %d bytes", target.requested_url, status, len(body)
        )
        return RawResponse(status=status, headers=answer_headers, body=body)

    def _connection(self, target: ValidatedUrl, timeout: float):
        """Build the connection for a validated URL.

        Args:
            target: The URL, with its validated address.
            timeout: The time the connection may take, in seconds.

        Returns:
            A connection that is not open yet.
        """
        if target.scheme == "https":
            return _PinnedHTTPSConnection(
                host=target.host,
                port=target.port,
                connect_address=target.address,
                timeout=timeout,
                context=self._context,
            )
        return _PinnedPlainConnection(
            host=target.host,
            port=target.port,
            connect_address=target.address,
            timeout=timeout,
            connect=self._connect,
        )


class _PinnedPlainConnection(http.client.HTTPConnection):
    """An HTTP connection that connects to an address, not to a name."""

    def __init__(
        self,
        host: str,
        port: int,
        connect_address: str,
        timeout: float,
        connect: Callable = socket.create_connection,
    ) -> None:
        """Build the connection.

        Args:
            host: The name, for the ``Host`` header.
            port: The port.
            connect_address: The validated address to connect to.
            timeout: The time the connection may take, in seconds.
            connect: The function that opens the socket.
        """
        super().__init__(host, port=port, timeout=timeout)
        self._connect_address = connect_address
        self._connect_function = connect

    def connect(self) -> None:
        """Open the socket to the validated address."""
        self.sock = self._connect_function(
            (self._connect_address, self.port), self.timeout
        )


@runtime_checkable
class Fetcher(Protocol):
    """What the layer above the wire needs: one URL, one page.

    It is the seam the whole design turns on.  A fetcher answers with
    :class:`~core.web_browser.model.FetchedPage` - bytes and the facts
    about the request - and never with an interpretation of them.
    """

    def fetch(self, url: str) -> FetchedPage:
        """Fetch one URL.

        Args:
            url: The absolute URL.

        Returns:
            The page: its bytes and the facts about the request that
            carried them.

        Raises:
            BrowserError: The page could not be fetched, and the refusal
                names why.
        """
        ...


class HttpFetcher:
    """The reference fetcher: one GET, one policy, no JavaScript.

    The retries, the backoff, the clock and the sleep are parameters, so
    that a test exercises the retry without waiting and the timestamp
    without comparing a clock.
    """

    def __init__(
        self,
        policy: Optional[EgressPolicy] = None,
        connector: Optional[Connector] = None,
        timeout: Optional[float] = None,
        retries: int = DEFAULT_RETRIES,
        retry_backoff: float = DEFAULT_RETRY_BACKOFF,
        user_agent: str = DEFAULT_USER_AGENT,
        accept: str = DEFAULT_ACCEPT,
        clock: Optional[Callable[[], str]] = None,
        sleep: Optional[Callable[[float], None]] = None,
    ) -> None:
        """Build the fetcher.

        Args:
            policy: The egress policy.  A default one when it is
                ``None`` - the default policy is the safe one, and a
                caller that wants another says so.
            connector: The client that carries the request.
                :class:`PinnedHttpConnector` when it is ``None``.
            timeout: The time one request may take, in seconds.  The
                timeout of the policy when it is ``None``.
            retries: How many times a failed request is tried again.
            retry_backoff: The wait before the first retry, in seconds.
            user_agent: The name the request carries.
            accept: The media types the request says it reads.
            clock: The function that returns the time of the fetch.
            sleep: The function that waits between retries.
        """
        self.policy = policy if policy is not None else EgressPolicy()
        self.connector = connector if connector is not None else PinnedHttpConnector()
        self.timeout = self.policy.timeout if timeout is None else float(timeout)
        self.retries = max(0, int(retries))
        self.retry_backoff = max(0.0, float(retry_backoff))
        self.user_agent = user_agent
        self.accept = accept
        self._clock = clock if clock is not None else _utc_now
        self._sleep = sleep if sleep is not None else time.sleep

    def fetch(self, url: str) -> FetchedPage:
        """Fetch one URL, following and validating every redirect.

        Args:
            url: The absolute URL.

        Returns:
            The page.

        Raises:
            BadScheme: The scheme, of the URL or of a hop, is refused.
            PrivateAddress: The host, or a host a hop was redirected to,
                resolves to an address that is not public.
            NonHtmlContent: The answer is not a page.
            TooLarge: The body is larger than a cap.
            RedirectLoop: The chain is too long, or repeats.
            HttpError: The server answered with a status of failure, or
                did not answer at all.
            Timeout: The clock ran out.
        """
        requested = url
        current = url
        chain: list = []
        while True:
            validated = self.policy.resolve(current)
            answer = self._answer(validated)
            location = answer.header("location").strip()
            if answer.status in REDIRECT_STATUSES and location:
                following = self._absolute(current, location)
                self.policy.check_redirects(chain, following)
                chain.append(following)
                logger.debug("redirect: %s -> %s", current, following)
                current = following
                continue
            self._refuse_a_failed_status(answer, current)
            media_type, charset = _content_type(answer.header("content-type"))
            self.policy.check_content_type(media_type)
            self.policy.check_wire_size(len(answer.body))
            body = self._decompress(answer, len(answer.body))
            self.policy.check_decompressed_size(len(body))
            return FetchedPage(
                requested_url=requested,
                final_url=current,
                status=answer.status,
                content_type=media_type,
                body=body,
                charset=charset,
                redirects=tuple(chain),
                fetched_at=self._clock(),
            )

    def _answer(self, validated: ValidatedUrl) -> RawResponse:
        """Carry one request, with the retries the fetcher was built with.

        Args:
            validated: The URL, with the address the policy validated.

        Returns:
            The answer of the last attempt.

        Raises:
            HttpError: The wire carried no answer, and the retries are
                spent - with a status of ``0``, because there was no
                status.
            Timeout: The last attempt ran out of time.
        """
        headers = {
            "Host": validated.host_header,
            "User-Agent": self.user_agent,
            "Accept": self.accept,
            "Accept-Encoding": "gzip, deflate, identity",
            "Connection": "close",
        }
        for attempt in range(self.retries + 1):
            try:
                answer = self.connector.request(
                    validated,
                    headers,
                    self.timeout,
                    limit=self.policy.max_wire_bytes,
                )
            except ConnectorError as error:
                if attempt < self.retries:
                    self._wait(attempt, validated.requested_url, error)
                    continue
                raise self._wire_refusal(validated, error) from error
            if 500 <= answer.status < 600 and attempt < self.retries:
                self._wait(attempt, validated.requested_url, f"HTTP {answer.status}")
                continue
            return answer
        # Every attempt either returned or raised; this is the shape of the
        # type for a reader, and it is not reached.
        raise self._wire_refusal(validated, None)  # pragma: no cover

    def _wait(self, attempt: int, url: str, reason: object) -> None:
        """Wait before the next attempt.

        Args:
            attempt: The number of attempts already made, from zero.
            url: The URL, for the log line.
            reason: What went wrong, for the log line.
        """
        delay = self.retry_backoff * (attempt + 1)
        logger.debug("GET %s failed (%s); retrying in %.2fs", url, reason, delay)
        self._sleep(delay)

    def _wire_refusal(self, validated: ValidatedUrl, error: Optional[BaseException]):
        """Turn a failure of the wire into the typed refusal of the module.

        Args:
            validated: The URL that failed.
            error: What the connector or the clock reported.

        Returns:
            The refusal to raise.

        Raises:
            Timeout: The failure was the clock.
            HttpError: The failure was the wire, with a status of ``0``.
        """
        ran_out_of_time = isinstance(error, (socket.timeout, TimeoutError)) or (
            error is not None and "timed out" in str(error).lower()
        )
        if ran_out_of_time:
            return Timeout(
                f"GET {validated.requested_url!r} did not answer within "
                f"{self.timeout} seconds"
            )
        return HttpError(
            f"GET {validated.requested_url!r} carried no answer: {error}",
            status=0,
            url=validated.requested_url,
        )

    def _refuse_a_failed_status(self, answer: RawResponse, url: str) -> None:
        """Refuse an answer whose status is a failure.

        Args:
            answer: The answer of the last hop.
            url: The URL that answered with it.

        Raises:
            HttpError: The status is ``4xx`` or ``5xx``.
        """
        if answer.status >= 400:
            raise HttpError(
                f"{url!r} answered with HTTP {answer.status}",
                status=answer.status,
                url=url,
            )

    def _absolute(self, base: str, location: str) -> str:
        """Resolve the target of a redirect.

        Args:
            base: The URL that redirected.
            location: The ``Location`` header.

        Returns:
            The absolute URL of the next hop.
        """
        return urllib.parse.urljoin(base, location)

    def _decompress(self, answer: RawResponse, size: int) -> bytes:
        """Read the body out of the encoding the server used.

        Args:
            answer: The answer, with its body and its headers.
            size: The number of bytes read off the wire.

        Returns:
            The body, decompressed.

        Raises:
            TooLarge: The body inflates past the cap while inflating.
            NonHtmlContent: The encoding is one this module does not
                decode, so there is no page to read.
        """
        encoding = answer.header("content-encoding").strip().lower()
        if encoding in ("", "identity"):
            return answer.body
        wbits = {"gzip": 31, "x-gzip": 31, "deflate": 15}.get(encoding)
        if wbits is None:
            raise NonHtmlContent(
                f"the answer is {encoding}-encoded and this module decodes "
                f"gzip and deflate only, so there is no page to read"
            )
        limit = self.policy.max_decompressed_bytes
        try:
            inflater = zlib.decompressobj(wbits)
            try:
                return inflater.decompress(answer.body, limit + 1)
            except zlib.error:
                if encoding != "deflate":
                    raise
                # Some servers say "deflate" and send a raw stream.
                inflater = zlib.decompressobj(-15)
                return inflater.decompress(answer.body, limit + 1)
        except zlib.error as error:
            raise NonHtmlContent(
                f"the answer says it is {encoding}-encoded and cannot be "
                f"decoded: {error}"
            ) from error


def _content_type(value: str) -> Tuple[str, Optional[str]]:
    """Split a ``Content-Type`` header into its media type and charset.

    Args:
        value: The header, as the server wrote it.

    Returns:
        The media type, lowercased and without parameters, and the
        charset the header declared or ``None``.
    """
    parts = [part.strip() for part in (value or "").split(";")]
    media_type = parts[0].lower()
    charset: Optional[str] = None
    for parameter in parts[1:]:
        name, _, parameter_value = parameter.partition("=")
        if name.strip().lower() == "charset":
            charset = parameter_value.strip().strip("\"'").lower() or None
    return media_type, charset
