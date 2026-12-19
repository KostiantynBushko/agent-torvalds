"""
The tests of the wire - the fetcher, with no socket.

The rules under test: the address the policy validated is the address the
connector is given; every redirect is a new hop and is validated again;
the chain is capped and a repeat is a loop; a status of failure is raised
rather than returned; a 5xx is retried once and a 4xx is not; the body is
capped before and after decompression, and the decompression is bounded
while it happens; and the pinning of the socket is what the TLS layer
keeps as well.
"""

import gzip
import socket
import zlib

import pytest

from ..fetch import (
    DEFAULT_USER_AGENT,
    HttpFetcher,
    PinnedHttpConnector,
    _PinnedHTTPSConnection,
    _PinnedPlainConnection,
)
from ..model import HttpError, NonHtmlContent, PrivateAddress, RedirectLoop, Timeout, TooLarge
from ..policy import EgressPolicy
from .fixtures import (
    PUBLIC_ADDRESS,
    FakeConnector,
    connector_error,
    resolver_answering,
    response,
)

#: The hosts the resolver of these tests knows, and what they resolve to.
ANSWERS = {
    "example.com": [PUBLIC_ADDRESS],
    "other.example": [PUBLIC_ADDRESS],
    "internal.example": ["127.0.0.1"],
}


class FlakyConnector(FakeConnector):
    """A connector that fails a number of times and then answers.

    The retry is the thing under test, so the wire has to be able to
    change its mind between two attempts.
    """

    def __init__(self, answers, failures, error=None):
        """Build the connector.

        Args:
            answers: The answer of each URL.
            failures: How many asks fail before the wire starts answering.
            error: The failure to raise.  A refused connection when it is
                ``None``.
        """
        super().__init__(answers=answers, error=error or connector_error())
        self.failures = failures
        self.asks = 0

    def request(self, target, headers, timeout, limit):
        """Fail while the failures last, then answer."""
        self.asks += 1
        if self.asks <= self.failures:
            self.requests.append((target.requested_url, target.address, dict(headers), limit))
            raise self.error
        self.error = None
        return super().request(target, headers, timeout, limit)


def make(connector, resolver=None, policy_kwargs=None, **fetcher_kwargs):
    """Build a fetcher whose resolver and connector are test doubles.

    Args:
        connector: The connector that answers.
        resolver: The resolver.  A table of the three hosts above when it
            is ``None``.
        policy_kwargs: The caps of the policy.
        **fetcher_kwargs: The rest of the fetcher's arguments.

    Returns:
        The fetcher.
    """
    policy = EgressPolicy(
        resolver=resolver if resolver is not None else resolver_answering(ANSWERS),
        **(policy_kwargs or {}),
    )
    fetcher_kwargs.setdefault("sleep", lambda _seconds: None)
    return HttpFetcher(policy=policy, connector=connector, **fetcher_kwargs)


class TestAPageThatWasFetched:
    """One request, one answer, and the facts about the request."""

    def test_the_facts_are_the_facts_of_the_answer(self):
        connector = FakeConnector(
            {"https://example.com/notes": response(b"<html>words</html>")}
        )
        page = make(connector).fetch("https://example.com/notes")
        assert page.requested_url == "https://example.com/notes"
        assert page.final_url == "https://example.com/notes"
        assert page.status == 200
        assert page.ok is True
        assert page.content_type == "text/html"
        assert page.charset == "utf-8"
        assert page.body == b"<html>words</html>"
        assert page.redirects == ()

    def test_the_clock_is_the_one_the_fetcher_was_built_with(self):
        connector = FakeConnector()
        page = make(connector, clock=lambda: "2026-05-05T00:00:00+00:00").fetch(
            "https://example.com/"
        )
        assert page.fetched_at == "2026-05-05T00:00:00+00:00"

    def test_the_connector_is_given_the_validated_address_and_not_the_name(self):
        # The check that the host is public is worth nothing if the
        # client resolves the name a second time.
        connector = FakeConnector()
        make(connector).fetch("https://example.com/notes")
        assert connector.asked_addresses == [PUBLIC_ADDRESS]

    def test_but_the_request_still_carries_the_name(self):
        connector = FakeConnector()
        make(connector).fetch("https://example.com/notes")
        headers = connector.requests[0][2]
        assert headers["Host"] == "example.com"
        assert headers["User-Agent"] == DEFAULT_USER_AGENT

    def test_the_read_limit_is_the_cap_of_the_policy(self):
        connector = FakeConnector()
        make(connector, policy_kwargs={"max_wire_bytes": 4096}).fetch("https://example.com/")
        assert connector.requests[0][3] == 4096

    def test_a_charset_the_header_declared_is_reported(self):
        connector = FakeConnector(
            {"https://example.com/": response(content_type="text/html; charset=ISO-8859-1")}
        )
        assert make(connector).fetch("https://example.com/").charset == "iso-8859-1"


class TestTheRedirects:
    """Every hop is resolved, checked and capped by this layer."""

    def test_a_redirect_is_followed_and_recorded(self):
        connector = FakeConnector(
            {
                "https://example.com/a": response(status=302, location="/b"),
                "https://example.com/b": response(body=b"<html>the page</html>"),
            }
        )
        page = make(connector).fetch("https://example.com/a")
        assert page.requested_url == "https://example.com/a"
        assert page.final_url == "https://example.com/b"
        assert page.redirects == ("https://example.com/b",)
        assert connector.asked_urls == ["https://example.com/a", "https://example.com/b"]

    def test_a_redirect_to_another_host_is_resolved_again(self):
        resolver = resolver_answering(ANSWERS)
        connector = FakeConnector(
            {
                "https://example.com/a": response(status=301, location="https://other.example/b"),
                "https://other.example/b": response(),
            }
        )
        make(connector, resolver=resolver).fetch("https://example.com/a")
        assert [host for host, _port in resolver.asked] == ["example.com", "other.example"]

    def test_a_redirect_into_the_machine_is_refused(self):
        # The classic bypass: a public page that moves the request to the
        # metadata endpoint.  A policy that reads the first URL only
        # never sees it.
        connector = FakeConnector(
            {
                "https://example.com/a": response(
                    status=302, location="http://internal.example/latest/meta-data"
                )
            }
        )
        with pytest.raises(PrivateAddress) as refusal:
            make(connector).fetch("https://example.com/a")
        assert "127.0.0.1" in str(refusal.value)

    def test_a_chain_that_repeats_is_a_loop(self):
        connector = FakeConnector(
            {
                "https://example.com/a": response(status=302, location="/b"),
                "https://example.com/b": response(status=302, location="/a"),
            }
        )
        with pytest.raises(RedirectLoop):
            make(connector).fetch("https://example.com/a")

    def test_a_chain_past_the_cap_is_refused(self):
        connector = FakeConnector(
            {
                "https://example.com/a": response(status=302, location="/b"),
                "https://example.com/b": response(status=302, location="/c"),
            }
        )
        with pytest.raises(RedirectLoop):
            make(connector, policy_kwargs={"max_redirects": 1}).fetch("https://example.com/a")

    def test_a_redirect_without_a_location_is_the_page_it_is(self):
        connector = FakeConnector({"https://example.com/a": response(status=302)})
        page = make(connector).fetch("https://example.com/a")
        assert page.status == 302
        assert page.redirects == ()


class TestTheStatuses:
    """A status of failure is raised, not returned."""

    def test_a_not_found_is_an_http_error(self):
        connector = FakeConnector({"https://example.com/x": response(status=404)})
        with pytest.raises(HttpError) as refusal:
            make(connector).fetch("https://example.com/x")
        assert refusal.value.status == 404
        assert refusal.value.url == "https://example.com/x"

    def test_a_client_error_is_not_retried(self):
        connector = FakeConnector({"https://example.com/x": response(status=404)})
        with pytest.raises(HttpError):
            make(connector).fetch("https://example.com/x")
        assert len(connector.requests) == 1

    def test_a_server_error_is_retried_once_and_then_raised(self):
        connector = FakeConnector({"https://example.com/x": response(status=500)})
        sleeps = []
        with pytest.raises(HttpError) as refusal:
            make(connector, sleep=sleeps.append).fetch("https://example.com/x")
        assert refusal.value.status == 500
        assert len(connector.requests) == 2
        assert sleeps == [0.5]

    def test_a_wire_that_is_not_there_is_an_http_error_with_no_status(self):
        connector = FakeConnector(error=connector_error("connection refused"))
        with pytest.raises(HttpError) as refusal:
            make(connector).fetch("https://example.com/")
        assert refusal.value.status == 0
        assert "carried no answer" in str(refusal.value)

    def test_a_failure_of_the_wire_is_retried_once(self):
        sleeps = []
        connector = FlakyConnector(answers={"https://example.com/": response()}, failures=1)
        page = make(connector, sleep=sleeps.append).fetch("https://example.com/")
        assert page.status == 200
        assert connector.asks == 2
        assert sleeps == [0.5]

    def test_a_clock_that_ran_out_is_a_timeout_and_not_an_http_error(self):
        connector = FakeConnector(error=connector_error("the connection timed out"))
        with pytest.raises(Timeout) as refusal:
            make(connector).fetch("https://example.com/")
        assert refusal.value.__class__ is Timeout
        assert "10.0" in str(refusal.value)


class TestTheBody:
    """A body has a ceiling, and an encoding that is not the one it says."""

    def test_a_body_over_the_cap_is_refused(self):
        connector = FakeConnector({"https://example.com/": response(body=b"x" * 200)})
        with pytest.raises(TooLarge):
            make(connector, policy_kwargs={"max_wire_bytes": 100}).fetch("https://example.com/")

    def test_a_gzip_body_is_decompressed(self):
        payload = b"<html>" + b"words " * 50 + b"</html>"
        connector = FakeConnector(
            {"https://example.com/": response(body=gzip.compress(payload), content_encoding="gzip")}
        )
        page = make(connector).fetch("https://example.com/")
        assert page.body == payload

    def test_a_deflate_body_is_decompressed(self):
        payload = b"<html>" + b"words " * 50 + b"</html>"
        connector = FakeConnector(
            {"https://example.com/": response(body=zlib.compress(payload), content_encoding="deflate")}
        )
        assert make(connector).fetch("https://example.com/").body == payload

    def test_a_bomb_is_refused_while_it_inflates(self):
        payload = b"a" * 5_000_000
        connector = FakeConnector(
            {"https://example.com/": response(body=gzip.compress(payload), content_encoding="gzip")}
        )
        with pytest.raises(TooLarge):
            make(
                connector,
                policy_kwargs={"max_wire_bytes": 1_000_000, "max_decompressed_bytes": 10_000},
            ).fetch("https://example.com/")

    def test_an_encoding_the_module_does_not_decode_is_named(self):
        connector = FakeConnector(
            {"https://example.com/": response(body=b"x", content_encoding="br")}
        )
        with pytest.raises(NonHtmlContent) as refusal:
            make(connector).fetch("https://example.com/")
        assert "br" in str(refusal.value)


class TestAContentTypeThatIsNotAPage:
    """The refusal names the type, so the model learns what it asked for."""

    @pytest.mark.parametrize("media_type", ["application/pdf", "image/png", "application/json"])
    def test_it_is_refused_and_named(self, media_type):
        connector = FakeConnector(
            {"https://example.com/": response(content_type=media_type)}
        )
        with pytest.raises(NonHtmlContent) as refusal:
            make(connector).fetch("https://example.com/")
        assert media_type in str(refusal.value)

    def test_the_html_is_read_even_with_a_charset_and_a_case_of_its_own(self):
        connector = FakeConnector(
            {"https://example.com/": response(content_type="TEXT/HTML; charset=UTF-8")}
        )
        assert make(connector).fetch("https://example.com/").content_type == "text/html"


class TestThePinningOfTheSocket:
    """The defence that makes the policy a rule: the socket goes to the
    validated address, and the certificate is still the name's."""

    def validated(self, scheme="https"):
        from ..policy import ValidatedUrl

        return ValidatedUrl(
            requested_url=f"{scheme}://example.com/notes",
            scheme=scheme,
            host="example.com",
            port=443 if scheme == "https" else 80,
            request_target="/notes",
            address=PUBLIC_ADDRESS,
            addresses=(PUBLIC_ADDRESS,),
        )

    def test_a_plain_connection_connects_to_the_address(self, monkeypatch):
        asked = []
        connector = PinnedHttpConnector(
            connect=lambda address, timeout: asked.append(address) or object()
        )
        connection = connector._connection(self.validated("http"), 5.0)
        assert isinstance(connection, _PinnedPlainConnection)
        connection.connect()
        assert asked == [(PUBLIC_ADDRESS, 80)]

    def test_an_https_connection_connects_to_the_address_and_names_the_host(self, monkeypatch):
        asked = []
        named = []

        class FakeSocket:
            """A socket that is not one."""

        class FakeContext:
            """A TLS context that records what it was asked to verify."""

            def wrap_socket(self, sock, server_hostname=None):
                named.append(server_hostname)
                return sock

        monkeypatch.setattr(
            socket, "create_connection", lambda address, timeout: asked.append(address) or FakeSocket()
        )
        connector = PinnedHttpConnector(context=FakeContext())
        connection = connector._connection(self.validated("https"), 5.0)
        assert isinstance(connection, _PinnedHTTPSConnection)
        connection.connect()
        assert asked == [(PUBLIC_ADDRESS, 443)]
        assert named == ["example.com"]
