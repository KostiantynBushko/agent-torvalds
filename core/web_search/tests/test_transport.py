"""
The tests of the wire - the reference transport, with no socket.

The rules under test: an HTTP status is an answer, a failure of the
wire is an error after one retry, an answer has a ceiling, the charset
the server declared is the one the body is read with, and the opener
and the sleep are parameters so that nothing here waits or connects.
"""

import io
import urllib.error

import pytest

from ..transport import (
    DEFAULT_USER_AGENT,
    HttpTransport,
    TransportError,
    UrllibTransport,
)
from .fixtures import Recorder, message_of


class FakeResponse:
    """An open answer of a server that is not there."""

    def __init__(
        self,
        body: bytes = b"",
        status: int = 200,
        content_type: str = "text/html; charset=utf-8",
        url: str = None,
    ) -> None:
        """Build the answer.

        Args:
            body: The body, in bytes.
            status: The HTTP status.
            content_type: The content type, with its charset.
            url: The URL the answer came from, after the redirects.
        """
        self._body = body
        self.status = status
        self.headers = message_of(content_type) if content_type else None
        self._url = url

    def read(self, size: int = -1) -> bytes:
        """Read the body."""
        return self._body

    def geturl(self) -> str:
        """Report the URL the answer came from."""
        return self._url

    def __enter__(self):
        """Enter the block of the open answer."""
        return self

    def __exit__(self, *exception) -> bool:
        """Leave the block of the open answer."""
        return False


class FakeOpener:
    """An opener that answers from a list, and records the requests."""

    def __init__(self, *answers) -> None:
        """Build the opener.

        Args:
            answers: The answers, in order.  An exception is raised.
        """
        self.answers = list(answers)
        self.requests = []
        self.timeouts = []

    def open(self, request, timeout=None):
        """Answer a request.

        Args:
            request: The request of the transport.
            timeout: The time the request may take.

        Returns:
            The answer.

        Raises:
            BaseException: The error the answer was built from.
        """
        self.requests.append(request)
        self.timeouts.append(timeout)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer


def a_transport(opener, **kwargs) -> UrllibTransport:
    """Build a transport over a fake opener.

    Args:
        opener: The opener.
        **kwargs: The arguments of the transport.

    Returns:
        The transport.
    """
    return UrllibTransport(opener=opener, sleep=Recorder(), **kwargs)


def test_a_transport_is_a_transport():
    """The reference transport implements the seam."""
    assert isinstance(UrllibTransport(), HttpTransport)


def test_the_body_of_an_answer_is_text():
    """The transport reads bytes and reports text."""
    opener = FakeOpener(FakeResponse(body="caf\u00e9".encode("utf-8")))

    answer = a_transport(opener).get("https://example.org/")

    assert answer.body == "caf\u00e9"
    assert answer.status == 200
    assert answer.ok is True


def test_the_charset_the_server_declared_is_the_one_used():
    """A page in Latin-1 is read as Latin-1."""
    opener = FakeOpener(
        FakeResponse(
            body=b"caf\xe9",
            content_type="text/html; charset=iso-8859-1",
        )
    )

    answer = a_transport(opener).get("https://example.org/")

    assert answer.body == "caf\u00e9"


def test_a_byte_that_cannot_be_read_does_not_stop_the_answer():
    """One unreadable byte is not a lost page."""
    opener = FakeOpener(FakeResponse(body=b"ok \xff"))

    answer = a_transport(opener).get("https://example.org/")

    assert answer.body.startswith("ok ")


def test_the_request_carries_the_parameters_and_the_name_of_the_agent():
    """An engine that sees no name sees a script."""
    opener = FakeOpener(FakeResponse())

    a_transport(opener).get(
        "https://example.org/search", params={"q": "a question", "n": "5"}
    )

    request = opener.requests[0]
    assert request.full_url == "https://example.org/search?q=a+question&n=5"
    assert request.get_header("User-agent") == DEFAULT_USER_AGENT


def test_a_parameter_without_a_value_is_left_out():
    """A parameter nobody set is not a parameter."""
    opener = FakeOpener(FakeResponse())

    a_transport(opener).get(
        "https://example.org/search", params={"q": "x", "kl": None}
    )

    assert opener.requests[0].full_url == "https://example.org/search?q=x"


def test_a_parameter_is_appended_to_a_query_of_its_own():
    """A URL that already asks something keeps asking it."""
    opener = FakeOpener(FakeResponse())

    a_transport(opener).get("https://example.org/s?lang=en", params={"q": "x"})

    assert opener.requests[0].full_url == (
        "https://example.org/s?lang=en&q=x"
    )


def test_the_headers_of_the_caller_over_the_headers_of_the_transport():
    """A provider may ask for JSON without losing its name."""
    opener = FakeOpener(FakeResponse())

    a_transport(opener).get(
        "https://example.org/", headers={"Accept": "application/json"}
    )

    request = opener.requests[0]
    assert request.get_header("Accept") == "application/json"
    assert request.get_header("User-agent") == DEFAULT_USER_AGENT


def test_the_timeout_of_the_call_over_the_timeout_of_the_transport():
    """The call decides how long it may take."""
    opener = FakeOpener(FakeResponse(), FakeResponse())
    transport = a_transport(opener, timeout=3.0)

    transport.get("https://example.org/")
    transport.get("https://example.org/", timeout=1.5)

    assert opener.timeouts == [3.0, 1.5]


def test_a_failed_request_is_tried_again():
    """The second try is the one that works."""
    opener = FakeOpener(
        urllib.error.URLError("connection refused"),
        FakeResponse(body=b"an answer"),
    )
    recorder = Recorder()
    transport = UrllibTransport(opener=opener, retries=1, sleep=recorder)

    answer = transport.get("https://example.org/")

    assert answer.body == "an answer"
    assert len(opener.requests) == 2
    assert recorder.waits == [0.5]


def test_a_request_that_keeps_failing_is_an_error():
    """The wire never carried an answer."""
    opener = FakeOpener(
        urllib.error.URLError("connection refused"),
        urllib.error.URLError("connection refused"),
    )
    transport = UrllibTransport(opener=opener, retries=1, sleep=Recorder())

    with pytest.raises(TransportError, match="failed"):
        transport.get("https://example.org/")

    assert len(opener.requests) == 2


def test_no_retry_when_the_transport_is_built_without_one():
    """A transport with no retries asks once."""
    opener = FakeOpener(urllib.error.URLError("connection refused"))
    transport = UrllibTransport(opener=opener, retries=0, sleep=Recorder())

    with pytest.raises(TransportError):
        transport.get("https://example.org/")

    assert len(opener.requests) == 1


def test_an_answer_larger_than_the_ceiling_is_an_error():
    """A wrong URL cannot fill the memory of the agent."""
    opener = FakeOpener(FakeResponse(body=b"0123456789"))
    transport = a_transport(opener, max_bytes=4)

    with pytest.raises(TransportError, match="larger than"):
        transport.get("https://example.org/")

    assert len(opener.requests) == 1


def test_an_http_status_is_an_answer_and_not_an_error():
    """Only the provider knows what its engine means by a 404."""
    opener = FakeOpener(
        urllib.error.HTTPError(
            "https://example.org/",
            404,
            "Not Found",
            message_of("text/html; charset=utf-8"),
            io.BytesIO(b"no such page"),
        )
    )

    answer = a_transport(opener).get("https://example.org/")

    assert answer.status == 404
    assert answer.ok is False
    assert answer.body == "no such page"


def test_the_url_of_the_answer_is_the_one_after_the_redirects():
    """The page the provider parses is the page it was sent to."""
    opener = FakeOpener(
        FakeResponse(body=b"an answer", url="https://example.org/final")
    )

    answer = a_transport(opener).get("https://example.org/")

    assert answer.url == "https://example.org/final"
