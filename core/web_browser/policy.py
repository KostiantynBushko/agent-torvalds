"""
The egress policy: may this URL be fetched at all.

An agent holding a page reader and an unrestricted socket is a pivot.
This machine runs a model server on a loopback port; a URL is
attacker-influenced input in every case where the model chose it from a
search result or from a page it already read.  So the question *"may
this be fetched"* is answered once, here, for every backend - and not
inside the HTTP client, where a browser backend would have to grow a
second copy of it.

What is answered:

* **The scheme.**  ``http`` and ``https`` are fetched; ``file:``,
  ``gopher:``, ``ftp:``, ``data:`` and ``dict:`` are refused by name.
* **The address, after resolution.**  Loopback, private, link-local,
  unique-local, multicast, unspecified, reserved and site-local are
  refused, IPv4 **and** IPv6 - including an IPv4 address written the
  IPv6 way, which is the spelling a naive check misses.  A host that
  resolves to a public *and* a private address is refused outright: the
  policy does not pick the harmless half of a hostname.
* **The answer.**  The media type has to be HTML, and the body has two
  ceilings - the bytes off the wire and the bytes after decompression.
* **The chain.**  A redirect is capped, and a hop that repeats is a loop.

Two rules of this layer are the ones that make it worth having its own
module:

**The check happens where the connection is made.**  Checking the URL
string catches neither of the two classic bypasses: a redirect to an
internal address, and a hostname that resolves public on the first
lookup and private on the second.  So this layer hands back the address
it *validated*, and the fetcher connects to that address - not to the
name again.  :meth:`EgressPolicy.resolve` is therefore called on every
hop, and the fetcher is what makes it a rule rather than a suggestion.

**The resolver is a parameter.**  A test gives a resolver that answers
from a table, so the policy is exercised without a DNS query and without
the flakiness of one (T2 and T6 of the proposal).

Category: Core
Retriever Keywords: web, browser, policy, egress, ssrf, security, dns, redirect
"""

import ipaddress
import logging
import socket
import urllib.parse
from dataclasses import dataclass
from typing import Callable, Iterable, List, Optional, Sequence, Tuple

from .model import BadScheme, HttpError, NonHtmlContent, PrivateAddress, RedirectLoop, TooLarge

logger = logging.getLogger(__name__)

#: The schemes that are fetched.  Nothing else has a port and a policy.
DEFAULT_ALLOWED_SCHEMES: Tuple[str, ...] = ("http", "https")

#: The media types that are read as pages.  ``application/xhtml+xml`` is
#: the same document with a stricter spelling.
DEFAULT_ALLOWED_CONTENT_TYPES: Tuple[str, ...] = (
    "text/html",
    "application/xhtml+xml",
)

#: The length a redirect chain may reach before it is a loop.
DEFAULT_MAX_REDIRECTS = 5

#: The bytes read off the wire, before decompression.
DEFAULT_MAX_WIRE_BYTES = 5 * 1024 * 1024

#: The bytes after decompression.  Larger than the wire cap, and still
#: a ceiling: a small compressed body may become a large one, and it may
#: not become an unbounded one.
DEFAULT_MAX_DECOMPRESSED_BYTES = 10 * 1024 * 1024

#: How many targets a page may expose.  The default of the proposal, and
#: the reason a page with two hundred links does not spend the context of
#: the model on all of them.
DEFAULT_MAX_TARGETS = 200

#: The time one request may take, in seconds.
DEFAULT_TIMEOUT = 10.0

#: The default port of a scheme.
DEFAULT_PORTS = {"http": 80, "https": 443}

#: What a resolver answers: the addresses of a host, as strings.
Resolver = Callable[[str, int], Sequence[str]]


def _system_resolver(host: str, port: int) -> Sequence[str]:
    """Resolve a host with the resolver of the system.

    Args:
        host: The host name.
        port: The port, which the resolver needs only for the shape of
            its answer.

    Returns:
        Every address the host resolves to, as strings.  Both families
        are asked for, because a host that has only an IPv6 address is a
        host, and one that resolves to an IPv4 address on a second
        lookup is the case this module is careful about.

    Raises:
        OSError: The host does not resolve.
    """
    answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses: List[str] = []
    for family, _, _, _, sockaddr in answers:
        if family in (socket.AF_INET, socket.AF_INET6) and sockaddr:
            address = str(sockaddr[0])
            if address not in addresses:
                addresses.append(address)
    return addresses


def address_class(address: str) -> Optional[str]:
    """Name the class that makes an address unreachable, if any.

    The order of the tests is the order of the names a reader would use:
    the unspecified address is not "loopback", and a link-local address
    is not "private" even though the standard library says it is both.

    Args:
        address: The address, as a string, IPv4 or IPv6.

    Returns:
        The name of the refused class, or ``None`` when the address is a
        public one this module will connect to.

    Raises:
        ValueError: The string is not an address.
    """
    parsed = ipaddress.ip_address(address)
    mapped = getattr(parsed, "ipv4_mapped", None)
    if mapped is not None:
        # "::ffff:127.0.0.1" is loopback wearing an IPv6 coat, and a
        # check of the IPv6 spelling alone calls it public.
        inner = address_class(str(mapped))
        return None if inner is None else f"{inner} (an IPv4-mapped IPv6 address)"
    if parsed.is_unspecified:
        return "unspecified"
    if parsed.is_loopback:
        return "loopback"
    if parsed.is_link_local:
        return "link-local"
    if getattr(parsed, "is_site_local", False):
        return "site-local"
    if parsed.is_multicast:
        return "multicast"
    if parsed.is_reserved:
        return "reserved"
    if parsed.is_private:
        return "unique-local" if parsed.version == 6 else "private"
    return None


@dataclass(frozen=True)
class ValidatedUrl:
    """A URL that the policy has allowed, and the address it chose.

    The fetcher is given this and not the URL: it connects to
    :attr:`address`, sends :attr:`request_target`, and carries the host
    under :attr:`host_header`.  Connecting to the name again would make
    the check a suggestion.
    """

    #: The URL as it was validated, absolute.
    requested_url: str

    #: The scheme, lowercased.
    scheme: str

    #: The host, lowercased, without the port.
    host: str

    #: The port, explicit or the default of the scheme.
    port: int

    #: The path and the query, as the request line carries them.
    request_target: str

    #: The address the policy validated and the fetcher must connect to.
    address: str

    #: Every address the host resolved to, in the order it resolved.
    addresses: Tuple[str, ...]

    @property
    def host_header(self) -> str:
        """The ``Host`` header the request carries.

        The port is part of it only when it is not the one the scheme
        implies - which is how every client writes it, and how a virtual
        host is chosen by the server.
        """
        if self.port == DEFAULT_PORTS.get(self.scheme):
            return self.host
        return f"{self.host}:{self.port}"


class EgressPolicy:
    """What may be fetched, and how much of it.

    The policy is built once and shared: it holds no state about a page,
    only the rules.  Every method that answers "no" raises the typed
    refusal of :mod:`core.web_browser.model`, because a caller that has
    to parse a string to learn why a page was refused is a caller that
    will not.
    """

    def __init__(
        self,
        allowed_schemes: Iterable[str] = DEFAULT_ALLOWED_SCHEMES,
        allowed_content_types: Iterable[str] = DEFAULT_ALLOWED_CONTENT_TYPES,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
        max_wire_bytes: int = DEFAULT_MAX_WIRE_BYTES,
        max_decompressed_bytes: int = DEFAULT_MAX_DECOMPRESSED_BYTES,
        max_targets: int = DEFAULT_MAX_TARGETS,
        timeout: float = DEFAULT_TIMEOUT,
        resolver: Optional[Resolver] = None,
    ) -> None:
        """Build the policy.

        Args:
            allowed_schemes: The schemes that may be fetched.
            allowed_content_types: The media types that are read as
                pages.
            max_redirects: The length a redirect chain may reach.
            max_wire_bytes: The largest body read off the wire.
            max_decompressed_bytes: The largest body after decompression.
            max_targets: The most targets a page may expose.
            timeout: The time one request may take, in seconds.
            resolver: The function that resolves a host.  The resolver
                of the system when it is ``None`` - and a table of
                answers in every test.

        Raises:
            ValueError: A scheme list is empty, or a cap is negative.
        """
        self.allowed_schemes = tuple(scheme.lower() for scheme in allowed_schemes)
        if not self.allowed_schemes:
            raise ValueError("the policy needs at least one allowed scheme")
        self.allowed_content_types = tuple(
            media.lower() for media in allowed_content_types
        )
        if max_redirects < 0:
            raise ValueError("max_redirects must not be negative")
        if max_wire_bytes < 0 or max_decompressed_bytes < 0:
            raise ValueError("the byte caps must not be negative")
        if max_targets < 0:
            raise ValueError("max_targets must not be negative")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.max_redirects = int(max_redirects)
        self.max_wire_bytes = int(max_wire_bytes)
        self.max_decompressed_bytes = int(max_decompressed_bytes)
        self.max_targets = int(max_targets)
        self.timeout = float(timeout)
        self._resolver: Resolver = resolver if resolver is not None else _system_resolver

    def resolve(self, url: str) -> ValidatedUrl:
        """Decide whether a URL may be fetched, and to which address.

        Args:
            url: The absolute URL.

        Returns:
            The URL with the address that was validated.  The address is
            the first public one the host resolved to.

        Raises:
            BadScheme: The scheme is not one the policy allows, or the
                URL carries no host.
            PrivateAddress: One of the addresses the host resolved to is
                in a refused class.  Any of them: a host that answers
                with a public and a private address is a host that is
                trying, not a host that is half safe.
            HttpError: The host does not resolve at all.
        """
        parts = urllib.parse.urlsplit(url.strip())
        scheme = parts.scheme.lower()
        if scheme not in self.allowed_schemes:
            raise BadScheme(self._scheme_message(url, scheme))
        host = (parts.hostname or "").lower()
        if not host:
            raise BadScheme(f"the URL {url!r} carries no host")
        port = self._port(parts, scheme)
        addresses = self._resolve(url, host, port)
        chosen = addresses[0]
        request_target = parts.path or "/"
        if parts.query:
            request_target = f"{request_target}?{parts.query}"
        logger.debug("resolved %s to %s", host, ", ".join(addresses))
        return ValidatedUrl(
            requested_url=url,
            scheme=scheme,
            host=host,
            port=port,
            request_target=request_target,
            address=chosen,
            addresses=tuple(addresses),
        )

    def _port(self, parts: urllib.parse.SplitResult, scheme: str) -> int:
        """Read the port of a URL, or the one the scheme implies.

        Args:
            parts: The parsed URL.
            scheme: The scheme, lowercased.

        Returns:
            The port.

        Raises:
            BadScheme: The port is not a number, or the scheme has no
                default and the URL names none.
        """
        default = DEFAULT_PORTS.get(scheme)
        try:
            port = parts.port
        except ValueError as error:
            raise BadScheme(f"the URL {parts.geturl()!r} carries no valid port: {error}")
        if port is None:
            if default is None:
                raise BadScheme(f"the URL {parts.geturl()!r} carries no port")
            return default
        return port

    def _resolve(self, url: str, host: str, port: int) -> List[str]:
        """Resolve a host and refuse the answers that are not public.

        Args:
            url: The URL, for the message of a refusal.
            host: The host name.
            port: The port, which the resolver needs.

        Returns:
            The addresses, every one of them public.

        Raises:
            PrivateAddress: One address is in a refused class.
            HttpError: The host does not resolve.
        """
        try:
            answers = list(self._resolver(host, port))
        except OSError as error:
            raise HttpError(
                f"the host {host!r} of {url!r} could not be resolved: {error}",
                status=0,
                url=url,
            ) from error
        if not answers:
            raise HttpError(
                f"the host {host!r} of {url!r} has no address",
                status=0,
                url=url,
            )
        for candidate in answers:
            try:
                refused = address_class(candidate)
            except ValueError as error:
                raise HttpError(
                    f"the host {host!r} of {url!r} answered with an address "
                    f"that cannot be read ({candidate!r}): {error}",
                    status=0,
                    url=url,
                ) from error
            if refused is not None:
                logger.debug("refused %s: %s", candidate, refused)
                raise PrivateAddress(
                    f"the host {host!r} resolves to {candidate}, which is "
                    f"{refused}; only public addresses are fetched"
                )
        return answers

    def _scheme_message(self, url: str, scheme: str) -> str:
        """The words of a scheme refusal.

        Args:
            url: The URL that was refused.
            scheme: The scheme it carried, possibly empty.

        Returns:
            The message, naming what was got and what is allowed.
        """
        allowed = ", ".join(f"{name}:" for name in self.allowed_schemes)
        got = f"{scheme}:" if scheme else "no scheme at all"
        return f"{url!r} carries {got}, and this module fetches {allowed}"

    def check_content_type(self, media_type: str) -> None:
        """Refuse an answer that is not a page.

        Args:
            media_type: The media type, without parameters.

        Raises:
            NonHtmlContent: The type is not one the policy reads.
        """
        normalized = (media_type or "").strip().lower()
        if not normalized:
            raise NonHtmlContent(
                "the server declared no content type, so there is no page "
                f"to read; this module reads {self._content_types()}"
            )
        if normalized not in self.allowed_content_types:
            raise NonHtmlContent(
                f"the answer is {normalized}, not HTML; this module reads "
                f"{self._content_types()}"
            )

    def _content_types(self) -> str:
        """The allowed media types as a sentence fragment."""
        return " and ".join(self.allowed_content_types)

    def check_wire_size(self, size: int) -> None:
        """Refuse a body that is larger than the wire cap.

        Args:
            size: The number of bytes read.

        Raises:
            TooLarge: The body is larger than the cap.
        """
        if size > self.max_wire_bytes:
            raise TooLarge(
                f"the body is larger than {self.max_wire_bytes} bytes, which "
                f"is the cap of this module ({size} bytes were read)"
            )

    def check_decompressed_size(self, size: int) -> None:
        """Refuse a body that is larger than the decompressed cap.

        Args:
            size: The number of bytes after decompression.

        Raises:
            TooLarge: The body is larger than the cap.
        """
        if size > self.max_decompressed_bytes:
            raise TooLarge(
                f"the decompressed body is larger than "
                f"{self.max_decompressed_bytes} bytes, which is the cap of "
                f"this module ({size} bytes)"
            )

    def check_redirects(self, chain: Sequence[str], following: str) -> None:
        """Refuse a redirect that lengthens the chain past the cap.

        Args:
            chain: The hops taken so far, in order.
            following: The hop about to be taken.

        Raises:
            RedirectLoop: The chain is too long, or the hop repeats one.
        """
        trail = " -> ".join(list(chain) + [following])
        # The cap counts redirects, and this hop would be one more.
        if len(chain) + 1 > self.max_redirects:
            raise RedirectLoop(
                f"the redirect chain is longer than {self.max_redirects} hops: "
                f"{trail}"
            )
        if following in chain:
            raise RedirectLoop(f"the redirect chain repeats a hop: {trail}")
