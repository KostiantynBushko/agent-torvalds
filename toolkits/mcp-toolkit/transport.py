"""
The transports of the Model Context Protocol.

A transport moves one JSON-RPC message and brings one back.  It knows
nothing about tools, sessions or the agent: it is the wire.

Three transports are here, and they are the three the specification
names:

* **Streamable HTTP** - one POST per message, the answer in the body.
  The session id and the protocol version travel in headers.
* **stdio** - the server is a child process, and the messages are
  newline-delimited JSON on its standard input and output.
* **SSE** - the older HTTP+SSE transport: a long-lived GET carries
  the answers back, and the requests go out over a POST.

The module imports **no framework**.  It speaks HTTP and JSON and
nothing else, so it can be used by anything that wants to talk to an
MCP server.

Category: Infrastructure / MCP
Retriever Keywords: mcp, transport, http, stdio, sse, json-rpc, framing
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
from typing import Any, Callable, Dict, Iterator, List, Optional

from .errors import (
    McpAuthError,
    McpProtocolError,
    McpTimeoutError,
    McpTransportError,
)

logger = logging.getLogger(__name__)

__all__ = [
    "HttpTransport",
    "SseTransport",
    "StdioTransport",
    "Transport",
]

#: The header that carries the session id, per the specification.
SESSION_HEADER = "Mcp-Session-Id"

#: The header that carries the protocol version, per the specification.
PROTOCOL_HEADER = "MCP-Protocol-Version"

#: The revision of the specification this client speaks.
PROTOCOL_VERSION = "2025-06-18"


class Transport:
    """The base of the three transports.

    A transport moves one JSON-RPC message and brings one back.  The
    subclasses differ in how the bytes travel; the JSON is the same.

    Attributes:
        session_id: The session the server assigned, when it assigned
            one.  The transports that have no session leave it ``None``.
        protocol_version: The revision of the specification in use.
        static_headers: Headers every request carries, from the
            configuration of the server.  They are the way a server that
            wants a fixed key is reached.
        token_provider: The callable that mints the bearer token, when
            the server wants one.  It is called with ``False`` for every
            request, and with ``True`` after a ``401`` to force a new
            token.  It returns the token, or ``None`` when it has none.
    """

    def __init__(
        self,
        headers: Optional[Dict[str, str]] = None,
        token_provider: Optional[Callable[[bool], Optional[str]]] = None,
    ) -> None:
        self.session_id: Optional[str] = None
        self.protocol_version: str = PROTOCOL_VERSION
        self.static_headers: Dict[str, str] = dict(headers or {})
        self.token_provider = token_provider

    def send(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Send one JSON-RPC message and bring the answer back.

        Args:
            message: The JSON-RPC message to send.

        Returns:
            The answer of the server, or ``None`` when the message was
            a notification and the server has nothing to answer.
        """
        raise NotImplementedError

    def close(self) -> None:
        """Release whatever the transport holds."""

    def _headers(self, token: Optional[str] = None) -> Dict[str, str]:
        """The headers every request of this transport carries.

        The static headers of the server are laid down first, so a
        server that names its own ``Authorization`` keeps it; the token
        provider, when there is one, then supplies the bearer token.

        Args:
            token: The token to carry, for the request that follows a
                refresh.  It is the token the refresh just minted, so
                the retry cannot be handed the same stale one twice.

        Returns:
            The headers of the request.
        """
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        headers.update(self.static_headers)
        if token is None:
            token = self._token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if self.session_id:
            headers[SESSION_HEADER] = self.session_id
        if self.protocol_version:
            headers[PROTOCOL_HEADER] = self.protocol_version
        return headers

    def _token(self) -> Optional[str]:
        """The bearer token of the next request, when there is one.

        A provider that fails to produce a token is not fatal here: the
        request goes out without one, the server answers ``401``, and
        that is a far clearer failure than a transport that refuses to
        send at all.

        Returns:
            The token, or ``None`` when the server needs none.
        """
        if self.token_provider is None:
            return None
        try:
            return self.token_provider(False)
        except McpAuthError:
            raise
        except Exception as exc:  # a provider of its own is not ours
            logger.warning("The token provider of the transport failed: %s", exc)
            return None

    def _refresh_token(self) -> Optional[str]:
        """Force the provider to mint a new token, after a ``401``.

        The token comes back rather than being cached here: the retry
        carries *this* token, so a provider that mints one on every call
        cannot hand the retry the stale one a second time.

        Returns:
            The new token, or ``None`` when none came back.
        """
        if self.token_provider is None:
            return None
        try:
            return self.token_provider(True) or None
        except McpAuthError:
            raise
        except Exception as exc:  # a provider of its own is not ours
            logger.warning("The token provider could not refresh: %s", exc)
            return None

    def _auth_error(self, response: Any) -> McpAuthError:
        """The failure of a request the server answered with ``401``.

        Args:
            response: The response of the server.

        Returns:
            The failure, carrying the metadata the server pointed at.
        """
        pointer = response.headers.get("www-authenticate") or ""
        metadata = ""
        marker = 'resource_metadata="'
        if marker in pointer:
            metadata = pointer.split(marker, 1)[1].split('"', 1)[0]
        return McpAuthError(
            f"HTTP 401: {response.text[:200] or 'the server gave no reason'}",
            resource_metadata=metadata or None,
        )


class HttpTransport(Transport):
    """The Streamable HTTP transport.

    One POST per message.  The answer comes back in the body, either
    as JSON or as a single server-sent event - the specification allows
    both, and a server picks one.

    The session id and the protocol version travel in headers, and the
    session id is read from the answer of the handshake.

    Attributes:
        url: The endpoint of the server.
        timeout: The seconds a single request may take.
    """

    def __init__(
        self,
        url: str,
        timeout: float = 120.0,
        headers: Optional[Dict[str, str]] = None,
        token_provider: Optional[Callable[[bool], Optional[str]]] = None,
    ) -> None:
        super().__init__(headers=headers, token_provider=token_provider)
        self.url = url
        self.timeout = timeout
        self._client = self._make_client()

    def _make_client(self) -> Any:
        """The HTTP client of this transport.

        ``httpx`` is imported here and not at the top of the module, so
        that a missing dependency degrades into a clear error at the
        moment a server is contacted rather than at the moment the
        toolkit is imported.
        """
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover - httpx is a dependency
            raise McpTransportError(
                "The HTTP transport of the MCP client needs the 'httpx' "
                "package. Install it with: pip install httpx"
            ) from exc
        return httpx.Client(timeout=self.timeout)

    def send(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Send one JSON-RPC message over HTTP.

        A ``401`` is answered by asking the token provider for a fresh
        token and sending the message once more.  A second ``401`` is the
        end of it: the credential is wrong, and no amount of retrying
        will make it right - so the failure says so and names the
        operator as the one who can fix it.

        Args:
            message: The JSON-RPC message to send.

        Returns:
            The answer of the server, or ``None`` for a notification.
        """
        response = self._post(message)

        if response.status_code == 401:
            fresh = self._refresh_token()
            if fresh:
                response = self._post(message, token=fresh)

        if response.status_code == 401:
            raise self._auth_error(response)

        # The session id arrives with the answer of the handshake.
        assigned = response.headers.get(SESSION_HEADER)
        if assigned:
            self.session_id = assigned

        if response.status_code >= 400:
            raise McpProtocolError(
                f"HTTP {response.status_code}: {response.text[:200]}"
            )

        return self._answer(response, message.get("id"))

    def _post(self, message: Dict[str, Any], token: Optional[str] = None) -> Any:
        """One POST, with the failures of the wire mapped to ours."""
        import httpx

        try:
            return self._client.post(
                self.url,
                content=json.dumps(message).encode("utf-8"),
                headers=self._headers(token),
            )
        except httpx.TimeoutException as exc:
            raise McpTimeoutError(
                f"The server did not answer within {self.timeout} seconds."
            ) from exc
        except httpx.HTTPError as exc:
            raise McpTransportError(f"The server could not be reached: {exc}") from exc

    def _answer(self, response: Any, request_id: Any) -> Optional[Dict[str, Any]]:
        """The JSON-RPC answer a response carries."""
        if not response.content:
            # A notification is answered with 202 and no body.
            return None

        content_type = response.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            return self._from_event_stream(response.text, request_id)

        try:
            return response.json()
        except ValueError as exc:
            raise McpProtocolError(
                f"The server answered with something that is not JSON: "
                f"{response.text[:200]}"
            ) from exc

    def _from_event_stream(
        self,
        text: str,
        request_id: Any,
    ) -> Optional[Dict[str, Any]]:
        """The answer of a server that answered with an event stream.

        The specification lets a server answer a request with a
        server-sent event instead of a JSON body.  The event carries the
        same JSON-RPC message, so it is read out of the stream and
        returned like any other answer.
        """
        for payload in _event_stream_payloads(text):
            if request_id is None or payload.get("id") == request_id:
                return payload
        raise McpProtocolError(
            "The server answered with an event stream that carried no "
            "answer to the request."
        )

    def close(self) -> None:
        """Close the HTTP client."""
        try:
            self._client.close()
        except Exception:  # noqa: BLE001 - closing must never raise
            pass


class StdioTransport(Transport):
    """The stdio transport.

    The server is a child process.  The messages are newline-delimited
    JSON on its standard input and its standard output; its standard
    error is read in the background and written to the log, because a
    server that fills its error pipe blocks.

    Attributes:
        command: The program to run.
        args: The arguments of the program.
        env: The environment of the child, on top of the environment of
            the agent.
        cwd: The working directory of the child.
    """

    def __init__(
        self,
        command: str,
        args: Optional[List[str]] = None,
        env: Optional[Dict[str, str]] = None,
        cwd: Optional[str] = None,
        timeout: float = 120.0,
    ) -> None:
        super().__init__()
        self.command = command
        self.args = list(args or [])
        self.env = dict(env or {})
        self.cwd = cwd
        self.timeout = timeout
        self._process: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()

    def _start(self) -> subprocess.Popen:
        """Start the child process, once."""
        if self._process is not None:
            return self._process

        environment = dict(os.environ)
        environment.update(self.env)
        try:
            self._process = subprocess.Popen(
                [self.command, *self.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=environment,
                cwd=self.cwd,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            raise McpTransportError(
                f"The server could not be started: {exc}"
            ) from exc

        threading.Thread(
            target=self._drain_stderr,
            name=f"mcp-stderr-{self.command}",
            daemon=True,
        ).start()
        return self._process

    def _drain_stderr(self) -> None:
        """Read the standard error of the child and write it to the log.

        A server that fills its error pipe blocks, and the agent would
        wait for a server that is waiting for the agent.
        """
        process = self._process
        if process is None or process.stderr is None:
            return
        for line in process.stderr:
            logger.debug("The MCP server wrote: %s", line.rstrip())

    def send(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Send one JSON-RPC message over the pipe of the child."""
        with self._lock:
            process = self._start()
            if process.stdin is None or process.stdout is None:
                raise McpTransportError("The server has no standard input.")

            try:
                process.stdin.write(json.dumps(message) + "\n")
                process.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                raise McpTransportError(
                    f"The server closed its standard input: {exc}"
                ) from exc

            if "id" not in message:
                # A notification is not answered.
                return None

            return self._read_answer(process, message["id"])

    def _read_answer(
        self,
        process: subprocess.Popen,
        request_id: Any,
    ) -> Dict[str, Any]:
        """Read the lines of the child until the answer arrives.

        The child may write a notification between the request and its
        answer, so every line is read and only the one that carries the
        id of the request is the answer.
        """
        while True:
            line = process.stdout.readline()
            if not line:
                raise McpTransportError(
                    "The server closed its standard output before it "
                    "answered."
                )
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except ValueError:
                logger.debug("The MCP server wrote a line that is not JSON: %s", line)
                continue
            if payload.get("id") == request_id:
                return payload

    def close(self) -> None:
        """Stop the child process."""
        process = self._process
        if process is None:
            return
        self._process = None
        try:
            if process.stdin is not None:
                process.stdin.close()
            process.terminate()
            process.wait(timeout=5)
        except Exception:  # noqa: BLE001 - closing must never raise
            try:
                process.kill()
            except Exception:  # noqa: BLE001
                pass


class SseTransport(Transport):
    """The HTTP+SSE transport.

    The older transport of the specification: a long-lived GET carries
    the answers back, and the requests go out over a POST to the
    endpoint the server names in its first event.

    Attributes:
        url: The endpoint of the server.
        timeout: The seconds a single request may take.
    """

    def __init__(
        self,
        url: str,
        timeout: float = 120.0,
        headers: Optional[Dict[str, str]] = None,
        token_provider: Optional[Callable[[bool], Optional[str]]] = None,
    ) -> None:
        super().__init__(headers=headers, token_provider=token_provider)
        self.url = url
        self.timeout = timeout
        self._client = self._make_client()
        self._post_url: Optional[str] = None
        self._lock = threading.Lock()
        self._ready = threading.Event()

    def _make_client(self) -> Any:
        """The HTTP client of this transport."""
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover - httpx is a dependency
            raise McpTransportError(
                "The SSE transport of the MCP client needs the 'httpx' "
                "package. Install it with: pip install httpx"
            ) from exc
        return httpx.Client(timeout=self.timeout)

    def _open_stream(self) -> None:
        """Open the event stream and learn the endpoint of the requests.

        The server names the endpoint in its first event; the requests
        go there, and the answers come back on the stream.
        """
        import httpx

        try:
            with self._client.stream(
                "GET",
                self.url,
                headers=self._stream_headers(),
            ) as response:
                if response.status_code >= 400:
                    raise McpProtocolError(
                        f"HTTP {response.status_code}: the event stream of "
                        "the server could not be opened."
                    )
                for event, data in _event_stream_events(response.iter_lines()):
                    if event == "endpoint":
                        self._post_url = _resolve_url(self.url, data)
                        self._ready.set()
                        break
        except httpx.HTTPError as exc:
            raise McpTransportError(
                f"The event stream of the server could not be opened: {exc}"
            ) from exc

    def _stream_headers(self, token: Optional[str] = None) -> Dict[str, str]:
        """The headers of the long-lived GET of the event stream."""
        headers = self._headers(token)
        headers.pop("Content-Type", None)
        headers["Accept"] = "text/event-stream"
        return headers

    def _post(self, message: Dict[str, Any], token: Optional[str] = None) -> Any:
        """One POST to the endpoint the server named."""
        import httpx

        try:
            return self._client.post(
                self._post_url,
                content=json.dumps(message).encode("utf-8"),
                headers=self._headers(token),
            )
        except httpx.TimeoutException as exc:
            raise McpTimeoutError(
                f"The server did not answer within {self.timeout} seconds."
            ) from exc
        except httpx.HTTPError as exc:
            raise McpTransportError(
                f"The server could not be reached: {exc}"
            ) from exc

    def send(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Send one JSON-RPC message over the SSE transport."""
        with self._lock:
            if self._post_url is None:
                self._open_stream()
            if self._post_url is None:
                raise McpProtocolError(
                    "The server did not name the endpoint of its requests."
                )

            response = self._post(message)

            if response.status_code == 401:
                fresh = self._refresh_token()
                if fresh:
                    response = self._post(message, token=fresh)

            if response.status_code == 401:
                raise self._auth_error(response)

            if response.status_code >= 400:
                raise McpProtocolError(
                    f"HTTP {response.status_code}: {response.text[:200]}"
                )

            if "id" not in message:
                return None

            # The answer of a request comes back on the event stream,
            # not in the body of the POST.
            return self._read_answer(message["id"])

    def _read_answer(self, request_id: Any) -> Dict[str, Any]:
        """Read the event stream until the answer of the request arrives."""
        import httpx

        try:
            with self._client.stream(
                "GET",
                self.url,
                headers=self._stream_headers(),
            ) as response:
                for event, data in _event_stream_events(response.iter_lines()):
                    if event not in ("message", ""):
                        continue
                    try:
                        payload = json.loads(data)
                    except ValueError:
                        continue
                    if payload.get("id") == request_id:
                        return payload
        except httpx.HTTPError as exc:
            raise McpTransportError(
                f"The event stream of the server broke: {exc}"
            ) from exc

        raise McpProtocolError(
            "The event stream of the server ended before the answer arrived."
        )

    def close(self) -> None:
        """Close the HTTP client."""
        try:
            self._client.close()
        except Exception:  # noqa: BLE001 - closing must never raise
            pass


def _event_stream_events(
    lines: Iterator[str],
) -> Iterator[tuple]:
    """The ``(event, data)`` pairs of a server-sent event stream.

    The format is the one of the HTML specification: a line that names
    the event, lines that carry the data, and a blank line that ends
    the event.
    """
    event = ""
    data: List[str] = []
    for raw in lines:
        line = raw.rstrip("\n")
        if not line:
            if data:
                yield (event, "\n".join(data))
            event = ""
            data = []
            continue
        if line.startswith(":"):
            # A comment - a keep-alive.
            continue
        if ":" not in line:
            continue
        name, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if name == "event":
            event = value
        elif name == "data":
            data.append(value)
    if data:
        yield (event, "\n".join(data))


def _event_stream_payloads(text: str) -> Iterator[Dict[str, Any]]:
    """The JSON-RPC messages of an event stream that arrived as text."""
    for event, data in _event_stream_events(text.splitlines()):
        if event not in ("message", ""):
            continue
        try:
            payload = json.loads(data)
        except ValueError:
            continue
        if isinstance(payload, dict):
            yield payload


def _resolve_url(base: str, target: str) -> str:
    """The absolute URL of an endpoint the server named.

    The server may name the endpoint as a path (``/messages``) or as a
    full URL; both are answered with the URL the request goes to.
    """
    if target.startswith("http://") or target.startswith("https://"):
        return target
    if target.startswith("/"):
        from urllib.parse import urlsplit

        parts = urlsplit(base)
        return f"{parts.scheme}://{parts.netloc}{target}"
    return f"{base.rstrip('/')}/{target}"
