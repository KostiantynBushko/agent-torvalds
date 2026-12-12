"""
The OAuth flow of a server that wants a bearer token.

A remote MCP server answers ``401`` until the request carries a token,
and points at the metadata of its authorization server in the
``WWW-Authenticate`` header.  This module walks that road: it reads the
metadata, sends the operator through the consent screen of the
provider, catches the redirect on the loopback, exchanges the code for
a token, and keeps the token until it expires - refreshing it from the
refresh token, and sending the operator back to the consent screen only
when the refresh token itself is gone or refused.

The whole of it is the standard library plus ``httpx``, which the
transport already depends on, so a server that wants a token costs the
operator no Node, no ``npm``, and no second copy of their refresh token
in a package cache.

The shape of the contract is the one the transport already calls: a
provider is a callable handed to a transport, called with ``False`` for
every request and with ``True`` after a ``401`` to force a new token.
:class:`OAuthTokenProvider` is that callable.

::

    [[servers]]
    name = "gmail"
    transport = "http"
    url = "https://gmailmcp.googleapis.com/mcp/v1"
    auth = "oauth"
    oauth_client_info = "~/.config/torvalds/oauth_client_info.json"
    scopes = ["https://www.googleapis.com/auth/gmail.readonly"]

Category: Infrastructure / MCP
Retriever Keywords: oauth, token, bearer, refresh, pkce, loopback, sign in,
                    authorization, 401, credential
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import time
import webbrowser
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from .errors import McpAuthError

logger = logging.getLogger(__name__)

__all__ = [
    "AuthServerMetadata",
    "ClientInfo",
    "OAuthFlow",
    "OAuthTokenProvider",
    "Token",
    "TokenStore",
    "default_token_dir",
    "discover",
    "pkce_pair",
]

#: Where a server publishes the metadata of its protected resource.
WELL_KNOWN_PROTECTED_RESOURCE = "/.well-known/oauth-protected-resource"

#: Where an authorization server publishes its own endpoints.
WELL_KNOWN_AUTHORIZATION_SERVER = "/.well-known/oauth-authorization-server"

#: The address the consent screen redirects back to.  The port is picked
#: by the kernel, so two agents signing in at once do not collide.
LOOPBACK_HOST = "127.0.0.1"

#: The path of the redirect the loopback answers.
CALLBACK_PATH = "/callback"

#: A token whose remaining life is shorter than this is treated as
#: expired: a request that goes out on a token with two seconds left
#: fails on the far side, where the message is far less clear.
EXPIRY_SKEW = 60.0


# ---------------------------------------------------------------------------
# PKCE
# ---------------------------------------------------------------------------


def _b64url(raw: bytes) -> str:
    """The base64url of a value, without the padding the spec drops."""
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def pkce_pair() -> Tuple[str, str]:
    """The verifier and the challenge of one sign-in.

    The challenge is what travels through the browser and the verifier
    never leaves this machine, so an observer of the redirect cannot
    redeem the code.

    Returns:
        The verifier, and the ``S256`` challenge of it.
    """
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


# ---------------------------------------------------------------------------
# The pieces of the protocol
# ---------------------------------------------------------------------------


@dataclass
class ClientInfo:
    """The registration of the agent with the authorization server.

    Attributes:
        client_id: The public identifier of the client.
        client_secret: The secret of the client, for a server that
            issued one.  A client that is registered as public carries
            none.  It is never written to a log.
    """

    client_id: str
    client_secret: str = ""

    @classmethod
    def from_document(cls, document: Dict[str, Any]) -> "ClientInfo":
        """The registration out of the file the provider downloads.

        The file a provider downloads nests the registration under
        ``installed`` or ``web``; a file written for this client keeps
        the two keys at the top level.  Both are accepted.

        Args:
            document: The parsed file.

        Returns:
            The registration.

        Raises:
            McpAuthError: The document carries no ``client_id``.
        """
        for key in ("installed", "web"):
            nested = document.get(key)
            if isinstance(nested, dict):
                document = nested
                break

        client_id = str(document.get("client_id") or "").strip()
        if not client_id:
            raise McpAuthError(
                "The file of the OAuth client carries no client_id; it is "
                "the file the provider of the server gave you."
            )
        return cls(
            client_id=client_id,
            client_secret=str(document.get("client_secret") or "").strip(),
        )

    @classmethod
    def from_file(cls, path: Path) -> "ClientInfo":
        """The registration out of a file.

        Args:
            path: The path of the file.

        Returns:
            The registration.

        Raises:
            McpAuthError: The file cannot be read or does not parse.
        """
        try:
            document = json.loads(path.expanduser().read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise McpAuthError(
                f"The file of the OAuth client was not found at {path}; it is "
                "the file the provider of the server gave you."
            ) from exc
        except (OSError, ValueError) as exc:
            raise McpAuthError(
                f"The file of the OAuth client at {path} could not be read: {exc}"
            ) from exc
        if not isinstance(document, dict):
            raise McpAuthError(
                f"The file of the OAuth client at {path} is not a JSON object."
            )
        return cls.from_document(document)

    def __repr__(self) -> str:
        return f"ClientInfo(client_id={self.client_id!r}, client_secret=<hidden>)"


@dataclass
class Token:
    """One token, and the refresh token that outlives it.

    Attributes:
        access_token: The bearer token of the requests.
        refresh_token: The token that mints a new access token without
            the operator.  It outlives the access token by weeks or
            months, so it is the one worth keeping.
        expires_at: The moment the access token stops being good, in
            seconds since the epoch.  ``0`` means the server did not
            say, and the token is used until a ``401`` says otherwise.
        token_type: The scheme of the ``Authorization`` header.
        scope: The scopes the server actually granted, which may be
            narrower than the ones asked for.
    """

    access_token: str
    refresh_token: str = ""
    expires_at: float = 0.0
    token_type: str = "Bearer"
    scope: str = ""

    def is_expired(self, skew: float = EXPIRY_SKEW) -> bool:
        """Whether the access token is too old to spend.

        Args:
            skew: The seconds of life a token must have left to be used.

        Returns:
            ``True`` when the token should be refreshed first.
        """
        if not self.expires_at:
            return False
        return time.time() + skew >= self.expires_at

    def to_dict(self) -> Dict[str, Any]:
        """The token as it is written to the store."""
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "token_type": self.token_type,
            "scope": self.scope,
        }

    @classmethod
    def from_dict(cls, document: Dict[str, Any]) -> "Token":
        """The token out of the store."""
        return cls(
            access_token=str(document.get("access_token") or ""),
            refresh_token=str(document.get("refresh_token") or ""),
            expires_at=float(document.get("expires_at") or 0.0),
            token_type=str(document.get("token_type") or "Bearer"),
            scope=str(document.get("scope") or ""),
        )

    @classmethod
    def from_response(
        cls,
        document: Dict[str, Any],
        previous_refresh_token: str = "",
    ) -> "Token":
        """The token out of the answer of a token endpoint.

        A server that rotates its refresh tokens answers with a new one;
        a server that does not leaves the field out, and the one already
        held is kept - dropping it would send the operator back to the
        consent screen for no reason.

        Args:
            document: The parsed answer of the token endpoint.
            previous_refresh_token: The refresh token held before the
                call, when there was one.

        Returns:
            The token.

        Raises:
            McpAuthError: The answer carries no access token.
        """
        access_token = str(document.get("access_token") or "")
        if not access_token:
            raise McpAuthError(
                "The token endpoint answered without an access_token: "
                f"{sorted(document)}"
            )

        try:
            expires_in = float(document.get("expires_in") or 0.0)
        except (TypeError, ValueError):
            expires_in = 0.0

        return cls(
            access_token=access_token,
            refresh_token=str(
                document.get("refresh_token") or previous_refresh_token
            ),
            expires_at=time.time() + expires_in if expires_in else 0.0,
            token_type=str(document.get("token_type") or "Bearer"),
            scope=str(document.get("scope") or ""),
        )

    def __repr__(self) -> str:
        """A token that can be logged without handing over the token."""
        if self.expires_at:
            life = f"{round(max(0.0, self.expires_at - time.time()))}s"
        else:
            life = "unknown"
        return (
            f"Token(access_token=<hidden>, "
            f"refresh_token={'<hidden>' if self.refresh_token else '<none>'}, "
            f"expires_in={life}, scope={self.scope!r})"
        )


@dataclass
class AuthServerMetadata:
    """The endpoints of the authorization server.

    Attributes:
        authorization_endpoint: The address of the consent screen.
        token_endpoint: The address that exchanges a code, and that
            refreshes an expired token.
        registration_endpoint: The address that registers a client on
            the fly, for a server that offers it.
        scopes_supported: The scopes the server can grant.
        issuer: The identifier the server calls itself by.
    """

    authorization_endpoint: str
    token_endpoint: str
    registration_endpoint: str = ""
    scopes_supported: List[str] = field(default_factory=list)
    issuer: str = ""

    @classmethod
    def from_document(cls, document: Dict[str, Any]) -> "AuthServerMetadata":
        """The metadata out of the document the server publishes.

        Args:
            document: The parsed metadata.

        Returns:
            The metadata.

        Raises:
            McpAuthError: The document carries no endpoints.
        """
        authorization_endpoint = str(document.get("authorization_endpoint") or "")
        token_endpoint = str(document.get("token_endpoint") or "")
        if not authorization_endpoint or not token_endpoint:
            raise McpAuthError(
                "The metadata of the authorization server carries no "
                "authorization_endpoint and token_endpoint; the server at "
                "that address is not an OAuth authorization server."
            )
        scopes = document.get("scopes_supported") or []
        return cls(
            authorization_endpoint=authorization_endpoint,
            token_endpoint=token_endpoint,
            registration_endpoint=str(document.get("registration_endpoint") or ""),
            scopes_supported=[str(scope) for scope in scopes]
            if isinstance(scopes, list)
            else [],
            issuer=str(document.get("issuer") or ""),
        )


def _resource_metadata_from_pointer(pointer: str) -> str:
    """The address a ``WWW-Authenticate`` header points at.

    Args:
        pointer: The value of the header.

    Returns:
        The address, or the empty string when the header names none.
    """
    marker = 'resource_metadata="'
    if marker not in pointer:
        return ""
    return pointer.split(marker, 1)[1].split('"', 1)[0]


def discover(
    resource_url: str,
    authorization_server: str = "",
    timeout: float = 30.0,
) -> AuthServerMetadata:
    """The endpoints of the server a resource belongs to.

    The server is asked for a request it will refuse, and the refusal
    names the metadata of the authorization server.  That document names
    the authorization servers, and each of them publishes its own
    endpoints at the well-known address.

    Args:
        resource_url: The address of the MCP server.
        authorization_server: The issuer, when the operator knows it and
            the server is not to be asked.
        timeout: The seconds a single request may take.

    Returns:
        The metadata of the authorization server.

    Raises:
        McpAuthError: The server does not point at an authorization
            server, or the metadata cannot be read.
    """
    if not authorization_server:
        authorization_server = _authorization_server_of(resource_url, timeout)

    issuer = authorization_server.rstrip("/")
    address = issuer
    if not address.endswith(WELL_KNOWN_AUTHORIZATION_SERVER):
        address = issuer + WELL_KNOWN_AUTHORIZATION_SERVER

    document = _get_json(address, timeout, what="the metadata of the authorization server")
    metadata = AuthServerMetadata.from_document(document)
    if not metadata.issuer:
        metadata.issuer = issuer
    return metadata


def _authorization_server_of(resource_url: str, timeout: float) -> str:
    """The issuer named by the ``401`` of the server.

    Args:
        resource_url: The address of the MCP server.
        timeout: The seconds the request may take.

    Returns:
        The issuer of the authorization server.

    Raises:
        McpAuthError: The server answered with something other than a
            ``401`` that points at its metadata.
    """
    body = {
        "jsonrpc": "2.0",
        "id": 0,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "agent-torvalds", "version": "0"},
        },
    }
    try:
        response = httpx.post(resource_url, json=body, timeout=timeout)
    except httpx.HTTPError as exc:
        raise McpAuthError(
            f"The server at {resource_url} could not be reached to ask which "
            f"authorization server it belongs to: {exc}"
        ) from exc

    pointer = response.headers.get("www-authenticate") or ""
    metadata_url = _resource_metadata_from_pointer(pointer)
    if not metadata_url:
        raise McpAuthError(
            f"The server at {resource_url} answered {response.status_code} "
            "without naming the metadata of its authorization server; set "
            "authorization_server for this server in the file of the MCP "
            "servers."
        )

    document = _get_json(metadata_url, timeout, what="the metadata of the resource")
    servers = document.get("authorization_servers") or []
    if not isinstance(servers, list) or not servers:
        raise McpAuthError(
            f"The resource metadata at {metadata_url} names no "
            "authorization_servers, so there is nobody to sign in to."
        )
    return str(servers[0])


def _get_json(address: str, timeout: float, what: str) -> Dict[str, Any]:
    """One document of the protocol.

    Args:
        address: The address of the document.
        timeout: The seconds the request may take.
        what: What the document is, for the message of a failure.

    Returns:
        The parsed document.

    Raises:
        McpAuthError: The document cannot be fetched or does not parse.
    """
    try:
        response = httpx.get(address, timeout=timeout, follow_redirects=True)
        response.raise_for_status()
        document = response.json()
    except httpx.HTTPError as exc:
        raise McpAuthError(f"{what.capitalize()} at {address} could not be read: {exc}") from exc
    except ValueError as exc:
        raise McpAuthError(f"{what.capitalize()} at {address} is not JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise McpAuthError(f"{what.capitalize()} at {address} is not a JSON object.")
    return document


# ---------------------------------------------------------------------------
# Where the token is kept
# ---------------------------------------------------------------------------


def default_token_dir(environ: Optional[Dict[str, str]] = None) -> Path:
    """The directory the tokens are kept in.

    It sits next to the configuration of the agent, so a machine keeps
    all of it in one place - and the tokens do not end up in a cache
    directory that a package manager is free to empty.

    Args:
        environ: The environment to read.  Defaults to ``os.environ``.

    Returns:
        The directory of the tokens.
    """
    env = os.environ if environ is None else environ
    try:
        from components.config import default_config_dir

        return default_config_dir(env) / "oauth"
    except Exception:  # the toolkit stands on its own
        base = env.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config"
        )
        return Path(base) / "torvalds" / "oauth"


class TokenStore:
    """The tokens on disk, one file per server.

    The file holds the refresh token, so it is written with the mode of
    a secret - readable by the operator alone - and it is written
    through a temporary file, so a crash mid-write cannot leave a
    half-written refresh token behind.

    Attributes:
        directory: The directory the files are kept in.
    """

    def __init__(self, directory: Optional[Path] = None) -> None:
        self.directory = Path(directory) if directory else default_token_dir()

    def path_of(self, server: str) -> Path:
        """The file of one server.

        Args:
            server: The name of the server, as the operator wrote it.

        Returns:
            The path of its token file.
        """
        safe = "".join(
            char if char.isalnum() or char in "-_." else "_" for char in server
        )
        return self.directory / f"{safe}.json"

    def load(self, server: str) -> Optional[Token]:
        """The token held for a server.

        A file that cannot be read is treated as no token at all: the
        operator signs in again, which is recoverable, instead of the
        agent refusing to start.

        Args:
            server: The name of the server.

        Returns:
            The token, or ``None`` when none is held.
        """
        path = self.path_of(server)
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            logger.warning(
                "The token of the MCP server %s could not be read (%s); a new "
                "sign-in is needed.",
                server,
                exc,
            )
            return None
        if not isinstance(document, dict):
            return None
        token = Token.from_dict(document)
        return token if token.access_token else None

    def save(self, server: str, token: Token) -> Path:
        """Write the token of a server.

        Args:
            server: The name of the server.
            token: The token to keep.

        Returns:
            The path it was written to.

        Raises:
            McpAuthError: The file cannot be written.
        """
        path = self.path_of(server)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            os.chmod(path.parent, 0o700)
            temporary = path.with_suffix(".tmp")
            descriptor = os.open(
                temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600
            )
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(token.to_dict(), handle, indent=2)
                handle.write("\n")
            os.replace(temporary, path)
            os.chmod(path, 0o600)
        except OSError as exc:
            raise McpAuthError(
                f"The token of the MCP server {server} could not be written to "
                f"{path}: {exc}"
            ) from exc
        return path

    def clear(self, server: str) -> None:
        """Forget the token of a server.

        Args:
            server: The name of the server.
        """
        try:
            self.path_of(server).unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            logger.warning("The token of the MCP server %s was not removed: %s", server, exc)


# ---------------------------------------------------------------------------
# The loopback the consent screen redirects to
# ---------------------------------------------------------------------------


class _CallbackHandler(BaseHTTPRequestHandler):
    """The one request the browser makes back."""

    #: The path the redirect is expected on.
    expected_path = CALLBACK_PATH

    def do_GET(self) -> None:  # noqa: N802 - the name http.server wants
        """Take the code out of the redirect, or say why there is none."""
        parsed = urlsplit(self.path)
        if parsed.path != self.expected_path:
            self.send_response(404)
            self.end_headers()
            return

        self.server.result = parse_qs(parsed.query)  # type: ignore[attr-defined]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            b"<html><body><h1>Signed in</h1>"
            b"<p>The agent has what it needs. You can close this window.</p>"
            b"</body></html>"
        )

    def log_message(self, format: str, *args: Any) -> None:
        """Keep the redirect out of the log of the agent."""


class _Loopback:
    """A server on the loopback that waits for one redirect.

    The port is chosen by the kernel: an installed application may use
    any port for its redirect, and a fixed one would collide with a
    second sign-in.  The path is fixed, so a request for a favicon does
    not end the wait.
    """

    def __init__(self, timeout: float = 300.0) -> None:
        self.timeout = timeout
        self._server: Optional[HTTPServer] = None
        self.redirect_uri = ""

    def __enter__(self) -> "_Loopback":
        self._server = HTTPServer((LOOPBACK_HOST, 0), _CallbackHandler)
        self._server.result = None  # type: ignore[attr-defined]
        port = self._server.server_address[1]
        self.redirect_uri = f"http://{LOOPBACK_HOST}:{port}{CALLBACK_PATH}"
        return self

    def __exit__(self, *exc_info: Any) -> None:
        if self._server is not None:
            self._server.server_close()
            self._server = None

    def wait(self) -> Dict[str, List[str]]:
        """The parameters of the redirect.

        Returns:
            The parsed query of the redirect.

        Raises:
            McpAuthError: Nothing came back in time.
        """
        assert self._server is not None, "the loopback is not running"
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            self._server.timeout = max(0.1, min(1.0, deadline - time.monotonic()))
            self._server.handle_request()
            result = self._server.result  # type: ignore[attr-defined]
            if result:
                return result  # type: ignore[no-any-return]
        raise McpAuthError(
            "The consent screen did not redirect back within "
            f"{int(self.timeout)} seconds, so there is no code to exchange. "
            "Run the sign-in again when a browser is at hand."
        )


# ---------------------------------------------------------------------------
# The flow
# ---------------------------------------------------------------------------


class OAuthFlow:
    """One sign-in: the consent screen, the code, the token.

    The pieces are separate methods, so a test can drive them without a
    browser: :meth:`authorization_url` builds the address,
    :meth:`exchange_code` redeems the code, and :meth:`refresh` mints a
    new token from the refresh token.

    Attributes:
        client: The registration of the agent.
        metadata: The endpoints of the authorization server.
        scopes: The scopes to ask for.
        timeout: The seconds a request, or the wait for the redirect,
            may take.
        opener: The callable that shows the address to the operator.  It
            is ``webbrowser.open`` by default, and a test hands its own.
    """

    def __init__(
        self,
        client: ClientInfo,
        metadata: AuthServerMetadata,
        scopes: Sequence[str] = (),
        timeout: float = 300.0,
        opener: Optional[Callable[[str], Any]] = None,
    ) -> None:
        self.client = client
        self.metadata = metadata
        self.scopes = list(scopes)
        self.timeout = timeout
        self.opener = opener or webbrowser.open

    def authorization_url(
        self,
        redirect_uri: str,
        state: str,
        code_challenge: str,
        extra: Optional[Dict[str, str]] = None,
    ) -> str:
        """The address of the consent screen.

        Args:
            redirect_uri: Where the browser is sent back to.
            state: The value that proves the redirect belongs to this
                sign-in.
            code_challenge: The ``S256`` challenge of the verifier.
            extra: The parameters a provider wants on top - Google needs
                ``access_type=offline`` to issue a refresh token, and
                ``prompt=consent`` to issue it again on a second
                sign-in.

        Returns:
            The address to open.
        """
        parameters: Dict[str, str] = {
            "response_type": "code",
            "client_id": self.client.client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        if self.scopes:
            parameters["scope"] = " ".join(self.scopes)
        parameters.update(extra or {})

        separator = "&" if "?" in self.metadata.authorization_endpoint else "?"
        return f"{self.metadata.authorization_endpoint}{separator}{urlencode(parameters)}"

    def sign_in(
        self,
        extra: Optional[Dict[str, str]] = None,
    ) -> Token:
        """Send the operator through the consent screen.

        Args:
            extra: The parameters a provider wants on top.

        Returns:
            The token the provider issued.

        Raises:
            McpAuthError: The operator refused, the provider answered
                with an error, or nothing came back.
        """
        verifier, challenge = pkce_pair()
        state = _b64url(secrets.token_bytes(16))

        with _Loopback(self.timeout) as loopback:
            address = self.authorization_url(
                loopback.redirect_uri, state, challenge, extra
            )
            logger.info(
                "The MCP server needs a sign-in: open %s if no browser opens.",
                address,
            )
            try:
                opened = self.opener(address)
            except Exception as exc:  # the operator can still open it by hand
                opened = False
                logger.warning("The browser could not be opened: %s", exc)
            if not opened:
                # ``webbrowser.open`` answers False when it cannot start a
                # browser, and saying nothing would leave the operator at a
                # command that appears to hang while the socket waits.
                logger.warning(
                    "The browser was not opened.  Open this address by hand "
                    "to finish the sign-in:\n\n    %s\n",
                    address,
                )
            parameters = loopback.wait()

        _refuse_error(parameters)

        returned_state = (parameters.get("state") or [""])[0]
        if not secrets.compare_digest(returned_state, state):
            raise McpAuthError(
                "The redirect carried a state that does not belong to this "
                "sign-in; the code was not redeemed."
            )

        code = (parameters.get("code") or [""])[0]
        if not code:
            raise McpAuthError("The redirect carried no code to exchange.")

        return self.exchange_code(code, verifier, loopback.redirect_uri)

    def exchange_code(self, code: str, verifier: str, redirect_uri: str) -> Token:
        """Redeem the code for a token.

        Args:
            code: The code the redirect carried.
            verifier: The verifier the challenge was made from.
            redirect_uri: The address the code was issued for.

        Returns:
            The token.

        Raises:
            McpAuthError: The provider refused the code.
        """
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": self.client.client_id,
            "code_verifier": verifier,
        }
        if self.client.client_secret:
            form["client_secret"] = self.client.client_secret
        return Token.from_response(self._post_token(form))

    def refresh(self, token: Token) -> Token:
        """Mint a new access token from the refresh token.

        Args:
            token: The token that holds the refresh token.

        Returns:
            The new token, carrying the refresh token it kept.

        Raises:
            McpAuthError: The provider refused the refresh token, which
                means only a new sign-in helps.
        """
        if not token.refresh_token:
            raise McpAuthError(
                "The token of the server carries no refresh_token, so a new "
                "sign-in is needed."
            )

        form = {
            "grant_type": "refresh_token",
            "refresh_token": token.refresh_token,
            "client_id": self.client.client_id,
        }
        if self.client.client_secret:
            form["client_secret"] = self.client.client_secret
        return Token.from_response(self._post_token(form), token.refresh_token)

    def _post_token(self, form: Dict[str, str]) -> Dict[str, Any]:
        """One POST to the token endpoint.

        Args:
            form: The form of the request.

        Returns:
            The parsed answer.

        Raises:
            McpAuthError: The endpoint refused the answer, with the
                reason the provider gave.
        """
        try:
            response = httpx.post(
                self.metadata.token_endpoint,
                data=form,
                headers={"Accept": "application/json"},
                timeout=max(self.timeout, 30.0),
            )
        except httpx.HTTPError as exc:
            raise McpAuthError(
                f"The token endpoint at {self.metadata.token_endpoint} could "
                f"not be reached: {exc}"
            ) from exc

        try:
            document = response.json()
        except ValueError:
            document = {}

        if response.status_code >= 400 or "error" in document:
            raise McpAuthError(
                "The token endpoint refused the request: "
                f"{_error_text(document, response)}"
            )
        if not isinstance(document, dict):
            raise McpAuthError(
                "The token endpoint answered with something that is not a JSON "
                "object."
            )
        return document


def _refuse_error(parameters: Dict[str, List[str]]) -> None:
    """Raise when the provider answered the redirect with an error.

    Args:
        parameters: The parsed query of the redirect.

    Raises:
        McpAuthError: The redirect carried an error.
    """
    error = (parameters.get("error") or [""])[0]
    if not error:
        return
    description = (parameters.get("error_description") or [""])[0]
    raise McpAuthError(
        f"The provider refused the sign-in: {error}"
        + (f" - {description}" if description else "")
    )


def _error_text(document: Dict[str, Any], response: Any) -> str:
    """The reason a token endpoint gave, in the words of the operator.

    Args:
        document: The parsed answer.
        response: The answer itself, for the cases it could not parse.

    Returns:
        The reason.
    """
    error = str(document.get("error") or "").strip()
    description = str(document.get("error_description") or "").strip()
    if error and description:
        return f"{error} - {description}"
    if error:
        return error
    return f"HTTP {response.status_code}: {response.text[:200]}"


# ---------------------------------------------------------------------------
# The callable the transports take
# ---------------------------------------------------------------------------


class OAuthTokenProvider:
    """The token of one server, minted and refreshed on demand.

    It is the callable a transport is handed: ``False`` for a request
    that may use the token already held, ``True`` after a ``401`` to
    force a new one.

    A provider that is asked for a token it cannot produce without the
    operator returns ``None`` rather than opening a browser in the
    middle of a turn - unless it was built as interactive, which is the
    case when the operator asked for the sign-in themselves.

    Attributes:
        server: The name of the server, for the messages and the file.
        interactive: Whether a sign-in may be started on demand.
    """

    def __init__(
        self,
        server: str,
        client_info_path: Optional[Path] = None,
        *,
        client: Optional[ClientInfo] = None,
        scopes: Sequence[str] = (),
        resource_url: str = "",
        authorization_server: str = "",
        store: Optional[TokenStore] = None,
        interactive: bool = False,
        opener: Optional[Callable[[str], Any]] = None,
        extra_authorize_params: Optional[Dict[str, str]] = None,
        metadata: Optional[AuthServerMetadata] = None,
        timeout: float = 300.0,
    ) -> None:
        self.server = server
        self.client_info_path = (
            Path(client_info_path).expanduser() if client_info_path else None
        )
        self._client = client
        self.scopes = list(scopes)
        self.resource_url = resource_url
        self.authorization_server = authorization_server
        self.store = store or TokenStore()
        self.interactive = interactive
        self.opener = opener
        self.extra_authorize_params = dict(extra_authorize_params or {})
        self.timeout = timeout
        # The endpoints may be handed in, which is what the discovery of
        # the server produces when it is not: a test drives the flow
        # without asking a server it does not have.
        self._metadata: Optional[AuthServerMetadata] = metadata

    # The contract of the transports -------------------------------------

    def __call__(self, force_refresh: bool = False) -> Optional[str]:
        """The bearer token of the next request.

        Args:
            force_refresh: Whether the token already held must be
                replaced, which is what a ``401`` means.

        Returns:
            The access token, or ``None`` when there is none and the
            sign-in is not to be started here.

        Raises:
            McpAuthError: The server needs a sign-in and this provider
                may not start one - the message says how.
        """
        token = self.store.load(self.server)

        if token is not None and not force_refresh and not token.is_expired():
            return token.access_token

        if token is not None and token.refresh_token:
            try:
                refreshed = self.flow().refresh(token)
            except McpAuthError as exc:
                logger.info(
                    "The refresh token of the MCP server %s was refused (%s); "
                    "a sign-in is needed.",
                    self.server,
                    exc,
                )
            else:
                self.store.save(self.server, refreshed)
                logger.info(
                    "The token of the MCP server %s was refreshed.", self.server
                )
                return refreshed.access_token

        if not force_refresh and not self.interactive:
            # The request goes out without a token: the 401 that comes
            # back is a far better explanation than a refusal here, and
            # the transport will call us again with force_refresh.
            return None

        if not self.interactive:
            raise McpAuthError(
                f"The MCP server {self.server} needs a sign-in, and this "
                "provider was not allowed to start one. Run this from the "
                "root of the repository:\n\n"
                f'    python -c "from toolkits.mcp_toolkit.oauth import main; '
                f'raise SystemExit(main())" --server {self.server}\n',
                server=self.server,
            )

        return self.sign_in()

    # The rest -----------------------------------------------------------

    def sign_in(self) -> str:
        """Start a sign-in and keep what comes back.

        Returns:
            The access token that was minted.

        Raises:
            McpAuthError: The provider refused, or nothing came back.
        """
        token = self.flow().sign_in(self.extra_authorize_params)
        path = self.store.save(self.server, token)
        logger.info(
            "The MCP server %s is signed in; the token is kept at %s",
            self.server,
            path,
        )
        return token.access_token

    def flow(self) -> OAuthFlow:
        """The flow, with the metadata it needs.

        Returns:
            The flow of this server.

        Raises:
            McpAuthError: The client or the metadata cannot be had.
        """
        if self._metadata is None:
            self._metadata = discover(
                self.resource_url,
                self.authorization_server,
                timeout=min(self.timeout, 30.0),
            )
        return OAuthFlow(
            self.client(),
            self._metadata,
            scopes=self.scopes,
            timeout=self.timeout,
            opener=self.opener,
        )

    def client(self) -> ClientInfo:
        """The registration of the agent with the authorization server.

        Returns:
            The registration.

        Raises:
            McpAuthError: There is no file, and no client was given.
        """
        if self._client is not None:
            return self._client
        if self.client_info_path is None:
            raise McpAuthError(
                f"The MCP server {self.server} wants OAuth and the file of the "
                "MCP servers names no oauth_client_info for it."
            )
        self._client = ClientInfo.from_file(self.client_info_path)
        return self._client

    def __repr__(self) -> str:
        return (
            f"OAuthTokenProvider(server={self.server!r}, "
            f"interactive={self.interactive}, scopes={len(self.scopes)})"
        )


# ---------------------------------------------------------------------------
# The command that signs in ahead of time
# ---------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Sign in to one server without starting the agent.

    The agent may run where a browser is not at hand, and a sign-in that
    starts in the middle of a turn is a surprise.  This command does the
    same work at the moment the operator asks for it.

    Args:
        argv: The arguments.  Defaults to ``sys.argv[1:]``.

    Returns:
        The exit status.
    """
    import argparse
    import logging as _logging

    from .config import default_config_path, read_servers

    # The documented way to run this is ``python -c "from ... import main"``,
    # where the module is never ``__main__``: the configuration of logging
    # belongs here, not in the block at the foot of the file.  Without it the
    # address of the consent screen is logged to nobody, and a sign-in that
    # wants a browser looks exactly like a command that hangs.
    #
    # The root logger stays at WARNING: at INFO it echoes every request
    # httpx makes, and a consent screen buried under "HTTP Request: GET
    # ... 200 OK" is a consent screen the operator scrolls past.
    _logging.basicConfig(level=_logging.WARNING, format="%(message)s")
    _logging.getLogger(__name__).setLevel(_logging.INFO)

    parser = argparse.ArgumentParser(
        prog="mcp-oauth",
        description=(
            "Sign in to an MCP server that wants OAuth.  Run it from the root "
            "of the repository as: python -c \"from toolkits.mcp_toolkit.oauth "
            'import main; raise SystemExit(main())" --server NAME'
        ),
    )
    parser.add_argument("--server", required=True, help="the name of the server")
    parser.add_argument(
        "--config",
        default=None,
        help="the file of the MCP servers (default: the one of the agent)",
    )
    arguments = parser.parse_args(argv)

    path = Path(arguments.config) if arguments.config else default_config_path()
    servers = read_servers(path)
    chosen = next((one for one in servers if one.name == arguments.server), None)
    if chosen is None:
        logger.error(
            "The file of the MCP servers at %s has no server named %s.",
            path,
            arguments.server,
        )
        return 2

    client_info = getattr(chosen, "oauth_client_info", "")
    provider = OAuthTokenProvider(
        chosen.name,
        Path(client_info).expanduser() if client_info else None,
        scopes=getattr(chosen, "scopes", []) or [],
        resource_url=chosen.url,
        authorization_server=getattr(chosen, "authorization_server", "") or "",
        extra_authorize_params=getattr(chosen, "auth_params", {}) or {},
        interactive=True,
    )
    try:
        provider.sign_in()
    except McpAuthError as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover - the entry point
    raise SystemExit(main())
