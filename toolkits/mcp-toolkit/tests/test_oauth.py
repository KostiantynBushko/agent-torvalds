"""
Tests of the OAuth flow of a server that wants a bearer token.

The flow has four pieces that can each be wrong on their own: the PKCE
pair, the token and its expiry, the store on disk, and the walk through
the consent screen.  The first three are pure and are tested as such.

The walk is tested against a **fake authorization server** on the
loopback - two endpoints, ``/authorize`` and ``/token`` - and a stand-in
for the browser, so the whole road from the challenge to the token is
travelled without leaving the machine and without a real consent
screen.  What the fake server enforces is what matters: the verifier
must match the challenge that travelled through the browser, and the
code may be redeemed once.

They live inside the hyphenated package directory, so they use relative
imports (``from ..oauth import ...``).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from ..oauth import (
    AuthServerMetadata,
    ClientInfo,
    OAuthFlow,
    OAuthTokenProvider,
    Token,
    TokenStore,
    pkce_pair,
)
from .. import oauth as oauth_module
from ..errors import McpAuthError


class _LoopbackThatNeverAnswers:
    """The socket of the sign-in, so a test need not wait for a timeout."""

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        self.redirect_uri = "http://127.0.0.1:9/callback"

    def __enter__(self) -> "_LoopbackThatNeverAnswers":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def wait(self) -> Dict[str, List[str]]:
        raise McpAuthError("nothing came back from the browser")


class _FakeAuthorizationServer:
    """Two endpoints, on the loopback, that behave like the real thing.

    Attributes:
        auth_endpoint: The address of the consent screen.
        token_endpoint: The address that exchanges the code.
        grants: The codes that may still be redeemed, with the
            challenge each was issued for.
        refused_refresh: Whether a refresh is answered with
            ``invalid_grant``, which is what a revoked token looks like.
        answer: The parameters the consent screen redirects with.
    """

    def __init__(self) -> None:
        self.grants: Dict[str, str] = {}
        self.refused_refresh = False
        self.answer: Optional[Dict[str, str]] = None
        self.tokens_issued = 0
        self._server: Optional[HTTPServer] = None

    def __enter__(self) -> "_FakeAuthorizationServer":
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlsplit(self.path)
                if parsed.path != "/authorize":
                    self.send_response(404)
                    self.end_headers()
                    return
                query = parse_qs(parsed.query)
                challenge = (query.get("code_challenge") or [""])[0]
                redirect_uri = (query.get("redirect_uri") or [""])[0]
                state = (query.get("state") or [""])[0]
                answer = dict(outer.answer or {"code": "the-code"})
                answer.setdefault("state", state)
                if "code" in answer:
                    outer.grants[answer["code"]] = challenge
                self.send_response(302)
                self.send_header(
                    "Location", f"{redirect_uri}?{urlencode(answer)}"
                )
                self.end_headers()

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("content-length") or 0)
                form = {
                    key: values[0]
                    for key, values in parse_qs(
                        self.rfile.read(length).decode("utf-8")
                    ).items()
                }
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(outer._answer(form)).encode("utf-8"))

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        port = self._server.server_address[1]
        self.base = f"http://127.0.0.1:{port}"
        return self

    def __exit__(self, *exc_info: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def _answer(self, form: Dict[str, str]) -> Dict[str, Any]:
        """What the token endpoint answers."""
        grant_type = form.get("grant_type")

        if grant_type == "refresh_token":
            if self.refused_refresh:
                return {"error": "invalid_grant", "error_description": "revoked"}
            self.tokens_issued += 1
            return {
                "access_token": f"refreshed-{self.tokens_issued}",
                "expires_in": 3600,
                "token_type": "Bearer",
            }

        code = form.get("code") or ""
        verifier = form.get("code_verifier") or ""
        challenge = self.grants.pop(code, None)
        if challenge is None:
            return {"error": "invalid_grant", "error_description": "unknown code"}
        expected = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        if expected != challenge:
            return {
                "error": "invalid_grant",
                "error_description": "the verifier does not match the challenge",
            }
        self.tokens_issued += 1
        return {
            "access_token": f"access-{self.tokens_issued}",
            "refresh_token": "the-refresh-token",
            "expires_in": 3600,
            "token_type": "Bearer",
            "scope": "scope-one scope-two",
        }

    @property
    def metadata(self) -> AuthServerMetadata:
        """The metadata of this server."""
        return AuthServerMetadata(
            authorization_endpoint=f"{self.base}/authorize",
            token_endpoint=f"{self.base}/token",
        )


def _browser(server: "_FakeAuthorizationServer") -> Any:
    """A stand-in for the browser: it follows the address it is given.

    It runs on a thread of its own, because the flow is waiting on the
    loopback while the browser would be travelling: a browser that
    blocked here would deadlock the test instead of finishing the
    sign-in.
    """

    def open_address(address: str) -> bool:
        def travel() -> None:
            time.sleep(0.05)
            try:
                import httpx

                # The consent screen answers 302; the redirect has to be
                # followed, or the loopback never hears about the code.
                httpx.get(address, follow_redirects=True, timeout=5.0)
            except Exception:
                pass

        threading.Thread(target=travel, daemon=True).start()
        return True

    return open_address


class _Directory(unittest.TestCase):
    """A test case with a temporary directory, removed afterwards."""

    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.directory = Path(self._directory.name)


class TestPkce(unittest.TestCase):
    """The pair that makes the code useless to an observer."""

    def test_the_challenge_is_the_rfc_vector(self) -> None:
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        expected = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        self.assertEqual(challenge, expected)

    def test_every_pair_is_different(self) -> None:
        first, second = pkce_pair(), pkce_pair()
        self.assertNotEqual(first[0], second[0])

    def test_the_pair_has_no_padding_and_is_url_safe(self) -> None:
        verifier, challenge = pkce_pair()
        for value in (verifier, challenge):
            self.assertNotIn("=", value)
            self.assertNotIn("+", value)
            self.assertNotIn("/", value)
        self.assertEqual(len(verifier), 43)


class TestToken(unittest.TestCase):
    """What the token knows about itself, and what it never says."""

    def test_a_token_without_an_expiry_is_not_expired(self) -> None:
        self.assertFalse(Token(access_token="a").is_expired())

    def test_a_token_about_to_expire_is_treated_as_expired(self) -> None:
        self.assertTrue(Token(access_token="a", expires_at=time.time() + 30).is_expired())

    def test_a_token_with_an_hour_left_is_fresh(self) -> None:
        self.assertFalse(Token(access_token="a", expires_at=time.time() + 3600).is_expired())

    def test_the_repr_carries_neither_token(self) -> None:
        printed = repr(
            Token(access_token="SECRET-A", refresh_token="SECRET-R", expires_at=0)
        )
        self.assertNotIn("SECRET-A", printed)
        self.assertNotIn("SECRET-R", printed)

    def test_a_refresh_that_is_not_reissued_is_kept(self) -> None:
        token = Token.from_response(
            {"access_token": "new", "expires_in": 3600}, previous_refresh_token="old"
        )
        self.assertEqual(token.refresh_token, "old")

    def test_a_reissued_refresh_replaces_the_old_one(self) -> None:
        token = Token.from_response(
            {"access_token": "new", "refresh_token": "rotated"}, "old"
        )
        self.assertEqual(token.refresh_token, "rotated")

    def test_an_answer_without_an_access_token_is_a_failure(self) -> None:
        with self.assertRaises(McpAuthError):
            Token.from_response({"expires_in": 3600})


class TestClientInfo(unittest.TestCase):
    """The registration, in both shapes a provider hands it over."""

    def test_the_nested_shape_of_a_downloaded_file(self) -> None:
        info = ClientInfo.from_document(
            {
                "installed": {
                    "client_id": "the-id.apps.googleusercontent.com",
                    "client_secret": "GOCSPX-secret",
                }
            }
        )
        self.assertEqual(info.client_id, "the-id.apps.googleusercontent.com")
        self.assertTrue(info.client_secret.startswith("GOCSPX-"))

    def test_the_flat_shape_of_a_file_written_by_hand(self) -> None:
        info = ClientInfo.from_document({"client_id": "id", "client_secret": "s"})
        self.assertEqual((info.client_id, info.client_secret), ("id", "s"))

    def test_a_file_without_a_client_id_is_a_failure(self) -> None:
        with self.assertRaises(McpAuthError):
            ClientInfo.from_document({"client_secret": "s"})

    def test_the_repr_hides_the_secret(self) -> None:
        printed = repr(ClientInfo(client_id="id", client_secret="GOCSPX-secret"))
        self.assertNotIn("GOCSPX-secret", printed)

    def test_a_missing_file_is_a_failure_that_names_the_path(self) -> None:
        with self.assertRaises(McpAuthError) as raised:
            ClientInfo.from_file(Path("/nonexistent/oauth_client_info.json"))
        self.assertIn("oauth_client_info.json", str(raised.exception))


class TestAuthServerMetadata(unittest.TestCase):
    """The endpoints, and the document that must carry them."""

    def test_a_document_without_endpoints_is_a_failure(self) -> None:
        with self.assertRaises(McpAuthError):
            AuthServerMetadata.from_document({"issuer": "https://example.test"})

    def test_the_scopes_are_read(self) -> None:
        metadata = AuthServerMetadata.from_document(
            {
                "authorization_endpoint": "https://a.test/auth",
                "token_endpoint": "https://a.test/token",
                "scopes_supported": ["one", "two"],
            }
        )
        self.assertEqual(metadata.scopes_supported, ["one", "two"])


class TestTokenStore(_Directory):
    """The file on disk: its shape, its mode, and its failures."""

    def test_a_saved_token_comes_back(self) -> None:
        store = TokenStore(self.directory)
        saved = Token(access_token="a", refresh_token="r", expires_at=1234.5)
        store.save("gmail", saved)
        loaded = store.load("gmail")
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.access_token, "a")
        self.assertEqual(loaded.refresh_token, "r")
        self.assertEqual(loaded.expires_at, 1234.5)

    def test_the_file_is_readable_by_the_operator_alone(self) -> None:
        store = TokenStore(self.directory)
        path = store.save("gmail", Token(access_token="a"))
        mode = stat.S_IMODE(os.stat(path).st_mode)
        self.assertEqual(mode, 0o600, f"the token file is {oct(mode)}")

    def test_the_directory_is_readable_by_the_operator_alone(self) -> None:
        store = TokenStore(self.directory / "oauth")
        store.save("gmail", Token(access_token="a"))
        mode = stat.S_IMODE(os.stat(self.directory / "oauth").st_mode)
        self.assertEqual(mode, 0o700, f"the token directory is {oct(mode)}")

    def test_no_token_is_not_a_failure(self) -> None:
        self.assertIsNone(TokenStore(self.directory).load("nothing-here"))

    def test_a_broken_file_is_a_new_sign_in_and_not_a_crash(self) -> None:
        store = TokenStore(self.directory)
        store.path_of("gmail").write_text("{not json", encoding="utf-8")
        self.assertIsNone(store.load("gmail"))

    def test_a_name_with_a_slash_stays_inside_the_directory(self) -> None:
        store = TokenStore(self.directory)
        path = store.path_of("../../etc/passwd")
        self.assertEqual(path.parent, self.directory)
        self.assertNotIn("/", path.name)

    def test_forgetting_a_token_leaves_the_others(self) -> None:
        store = TokenStore(self.directory)
        store.save("one", Token(access_token="a"))
        store.save("two", Token(access_token="b"))
        store.clear("one")
        self.assertIsNone(store.load("one"))
        self.assertIsNotNone(store.load("two"))


class TestTheSignIn(_Directory):
    """The whole road: consent screen, redirect, code, token."""

    def test_the_code_is_redeemed_for_a_token_that_is_kept(self) -> None:
        with _FakeAuthorizationServer() as server:
            flow = OAuthFlow(
                ClientInfo("the-client", "the-secret"),
                server.metadata,
                scopes=["scope-one"],
                timeout=10.0,
                opener=_browser(server),
            )
            token = flow.sign_in()

        self.assertTrue(token.access_token.startswith("access-"))
        self.assertEqual(token.refresh_token, "the-refresh-token")
        self.assertEqual(token.scope, "scope-one scope-two")

        store = TokenStore(self.directory)
        store.save("gmail", token)
        self.assertEqual(store.load("gmail").access_token, token.access_token)  # type: ignore[union-attr]

    def test_a_refused_consent_is_reported_with_its_reason(self) -> None:
        with _FakeAuthorizationServer() as server:
            server.answer = {"error": "access_denied", "error_description": "no"}
            flow = OAuthFlow(
                ClientInfo("c"), server.metadata, timeout=10.0, opener=_browser(server)
            )
            with self.assertRaises(McpAuthError) as raised:
                flow.sign_in()
        self.assertIn("access_denied", str(raised.exception))

    def test_a_code_whose_verifier_does_not_match_is_not_accepted(self) -> None:
        with _FakeAuthorizationServer() as server:
            flow = OAuthFlow(ClientInfo("c"), server.metadata, timeout=10.0, opener=_browser(server))
            with self.assertRaises(McpAuthError) as raised:
                flow.exchange_code("the-code", "wrong-verifier", "http://127.0.0.1/cb")
        self.assertIn("refused", str(raised.exception))

    def test_the_address_asks_for_offline_access_when_told_to(self) -> None:
        metadata = AuthServerMetadata(
            authorization_endpoint="https://a.test/auth",
            token_endpoint="https://a.test/token",
        )
        flow = OAuthFlow(ClientInfo("id"), metadata, scopes=["s"])
        address = flow.authorization_url(
            "http://127.0.0.1:1/callback", "state", "challenge", {"access_type": "offline"}
        )
        self.assertIn("code_challenge_method=S256", address)
        self.assertIn("access_type=offline", address)
        self.assertIn("scope=s", address)


class TestTheProvider(_Directory):
    """The callable the transport already knows how to call."""

    def _provider(self, server: _FakeAuthorizationServer, **kwargs: Any) -> OAuthTokenProvider:
        store = kwargs.pop("store", None) or TokenStore(self.directory)
        return OAuthTokenProvider(
            "gmail",
            None,
            client=ClientInfo("the-client", "the-secret"),
            metadata=server.metadata,
            store=store,
            timeout=10.0,
            **kwargs,
        )

    def test_the_browser_is_sent_the_address_of_the_consent_screen(self) -> None:
        opened: List[str] = []
        with _FakeAuthorizationServer() as server:
            provider = self._provider(
                server, opener=lambda url: (opened.append(url), True)[1]
            )
            with patch.object(oauth_module, "_Loopback", _LoopbackThatNeverAnswers):
                with self.assertRaises(McpAuthError):
                    provider.sign_in()
        self.assertEqual(len(opened), 1)
        self.assertIn("/authorize?", opened[0])
        self.assertIn("code_challenge_method=S256", opened[0])

    def test_a_browser_that_does_not_open_is_told_the_address_to_use(self) -> None:
        # ``webbrowser.open`` answers False when no browser starts.  Saying
        # nothing there leaves the operator watching a command that hangs.
        with _FakeAuthorizationServer() as server:
            provider = self._provider(server, opener=lambda url: False)
            with patch.object(oauth_module, "_Loopback", _LoopbackThatNeverAnswers):
                with self.assertLogs("toolkits.mcp-toolkit.oauth", level="WARNING") as logs:
                    with self.assertRaises(McpAuthError):
                        provider.sign_in()
        text = "\n".join(logs.output)
        self.assertIn("Open this address by hand", text)
        self.assertIn("/authorize?", text)
        self.assertIn("code_challenge=", text)

    def test_a_fresh_token_is_handed_over_without_the_network(self) -> None:
        with _FakeAuthorizationServer() as server:
            store = TokenStore(self.directory)
            store.save("gmail", Token(access_token="kept", expires_at=time.time() + 3600))
            provider = self._provider(server, store=store)
            self.assertEqual(provider(False), "kept")
            self.assertEqual(server.tokens_issued, 0)

    def test_an_expired_token_is_refreshed_and_saved(self) -> None:
        with _FakeAuthorizationServer() as server:
            store = TokenStore(self.directory)
            store.save(
                "gmail",
                Token(access_token="stale", refresh_token="r", expires_at=time.time() - 10),
            )
            provider = self._provider(server, store=store)
            self.assertTrue(provider(False).startswith("refreshed-"))  # type: ignore[union-attr]
            self.assertTrue(store.load("gmail").access_token.startswith("refreshed-"))  # type: ignore[union-attr]

    def test_a_refused_refresh_is_a_new_sign_in_and_not_a_crash(self) -> None:
        with _FakeAuthorizationServer() as server:
            server.refused_refresh = True
            store = TokenStore(self.directory)
            store.save(
                "gmail",
                Token(access_token="stale", refresh_token="r", expires_at=time.time() - 10),
            )
            provider = self._provider(server, store=store, interactive=False)
            # Not interactive: the request goes out without a token, and
            # the 401 that comes back explains it better than we could.
            self.assertIsNone(provider(False))
            with self.assertRaises(McpAuthError) as raised:
                provider(True)
        message = str(raised.exception)
        self.assertIn("from toolkits.mcp_toolkit.oauth import main", message)
        self.assertIn("--server gmail", message)

    def test_an_interactive_provider_signs_in_when_forced(self) -> None:
        with _FakeAuthorizationServer() as server:
            provider = self._provider(server, interactive=True, opener=_browser(server))
            token = provider(True)
            self.assertTrue(token.startswith("access-"))  # type: ignore[union-attr]
            self.assertIsNotNone(TokenStore(self.directory).load("gmail"))

    def test_the_provider_never_prints_the_token(self) -> None:
        with _FakeAuthorizationServer() as server:
            provider = self._provider(server)
        self.assertNotIn("access", repr(provider))
        self.assertIn("gmail", repr(provider))


class TestTheWiring(_Directory):
    """The file, the configuration and the transport, joined up."""

    def _config(self, body: str) -> "Any":
        path = self.directory / "mcp.toml"
        path.write_text(body, encoding="utf-8")
        from ..config import read_servers

        return read_servers(path)

    def test_the_fields_of_the_credential_are_read(self) -> None:
        servers = self._config(
            """
[[servers]]
name = "gmail"
transport = "http"
url = "https://example.test/mcp"
auth = "oauth"
oauth_client_info = "~/.config/torvalds/oauth_client_info.json"
scopes = ["scope-one", "scope-two"]
"""
        )
        server = servers[0]
        self.assertEqual(server.auth, "oauth")
        self.assertTrue(server.oauth_client_info.endswith("oauth_client_info.json"))
        self.assertEqual(server.scopes, ["scope-one", "scope-two"])

    def test_a_server_without_auth_builds_no_provider(self) -> None:
        servers = self._config(
            """
[[servers]]
name = "plain"
transport = "http"
url = "https://example.test/mcp"
"""
        )
        self.assertIsNone(servers[0].build_token_provider())

    def test_a_server_with_oauth_builds_a_provider_that_keeps_quiet(self) -> None:
        servers = self._config(
            """
[[servers]]
name = "gmail"
transport = "http"
url = "https://example.test/mcp"
auth = "oauth"
oauth_client_info = "/tmp/oauth_client_info.json"
"""
        )
        provider = servers[0].build_token_provider()
        self.assertIsNotNone(provider)
        # A browser must not open in the middle of a turn.
        self.assertFalse(getattr(provider, "interactive"))

    def test_the_transport_is_handed_the_provider(self) -> None:
        servers = self._config(
            """
[[servers]]
name = "gmail"
transport = "http"
url = "https://example.test/mcp"
auth = "oauth"
oauth_client_info = "/tmp/oauth_client_info.json"
"""
        )
        server = servers[0]
        transport = server.build_transport(token_provider=server.build_token_provider())
        self.assertIsNotNone(transport.token_provider)
        self.assertEqual(transport.static_headers, {})

    def test_a_plain_server_transport_has_no_provider(self) -> None:
        servers = self._config(
            """
[[servers]]
name = "plain"
transport = "http"
url = "https://example.test/mcp"
headers = { X-Key = "the-key" }
"""
        )
        server = servers[0]
        transport = server.build_transport(token_provider=server.build_token_provider())
        self.assertIsNone(transport.token_provider)
        self.assertEqual(transport.static_headers, {"X-Key": "the-key"})

    def test_the_parameters_of_the_consent_screen_are_read(self) -> None:
        servers = self._config(
            """
[[servers]]
name = "gmail"
transport = "http"
url = "https://example.test/mcp"
auth = "oauth"
oauth_client_info = "/tmp/oauth_client_info.json"
auth_params = { access_type = "offline", prompt = "consent" }
"""
        )
        server = servers[0]
        self.assertEqual(
            server.auth_params, {"access_type": "offline", "prompt": "consent"}
        )
        provider = server.build_token_provider()
        self.assertEqual(
            provider.extra_authorize_params,  # type: ignore[union-attr]
            {"access_type": "offline", "prompt": "consent"},
        )
