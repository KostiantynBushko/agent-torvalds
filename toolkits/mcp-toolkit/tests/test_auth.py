"""
Tests of the credential of an MCP server.

A server that wants a bearer token refuses what it is sent without one,
and the client is expected to mint a fresh token and try exactly once
more - then stop, because a second refusal is not a race.

The shape of those refusals is the shape measured on the Gmail MCP
server: ``initialize`` and ``tools/list`` are answered **without** a
token, and only ``tools/call`` asks for one.  So the handshake is tested
here too - a client that checked its credential while it connected would
learn nothing about it, and would report a broken tool instead of a
broken sign-in.

They live inside the hyphenated package directory, so they use relative
imports (``from ..transport import ...``).
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional
from unittest import mock

from ..config import read_servers
from ..errors import McpAuthError, McpProtocolError, describe
from ..transport import HttpTransport
from .mock_server import MockMcpServer, a_tool


def initialize() -> dict:
    """The handshake every session starts with."""
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }


def call_a_tool(name: str = "echo") -> dict:
    """One tool call, the message a server wants a credential for."""
    return {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": name, "arguments": {}},
    }


class TestTheHeadersOfARequest(unittest.TestCase):
    """What the transport puts on the wire, and where it comes from."""

    def test_the_static_headers_of_the_server_travel_with_every_request(self):
        """A server that wants a fixed key gets it, without a token provider."""
        transport = HttpTransport(
            "http://127.0.0.1:1/mcp",
            headers={"X-Api-Key": "k-123"},
        )
        self.addCleanup(transport.close)

        self.assertEqual(transport._headers()["X-Api-Key"], "k-123")
        self.assertNotIn("Authorization", transport._headers())

    def test_the_token_provider_supplies_the_bearer_token(self):
        """The token is the header the specification names."""
        transport = HttpTransport(
            "http://127.0.0.1:1/mcp",
            token_provider=lambda force: "the-token",
        )
        self.addCleanup(transport.close)

        self.assertEqual(transport._headers()["Authorization"], "Bearer the-token")

    def test_a_static_authorization_survives_a_provider_that_has_no_token(self):
        """A server with its own scheme is not overwritten by silence."""
        transport = HttpTransport(
            "http://127.0.0.1:1/mcp",
            headers={"Authorization": "Basic dXNlcg=="},
            token_provider=lambda force: None,
        )
        self.addCleanup(transport.close)

        self.assertEqual(transport._headers()["Authorization"], "Basic dXNlcg==")

    def test_a_provider_that_fails_is_a_request_without_a_token(self):
        """The failure of a provider is not the failure of the transport.

        A request without a token is answered with a ``401``, and that
        says far more to the operator than a transport that refuses to
        send anything at all.
        """

        def explode(force: bool) -> Optional[str]:
            raise RuntimeError("the keychain is locked")

        transport = HttpTransport("http://127.0.0.1:1/mcp", token_provider=explode)
        self.addCleanup(transport.close)

        self.assertNotIn("Authorization", transport._headers())


class TestAServerThatWantsAToken(unittest.TestCase):
    """The handshake, the refusal, the refresh and the second refusal."""

    def setUp(self):
        """Start a mock server that wants one particular token."""
        self.server = MockMcpServer(
            tools=[a_tool("echo", "Echo a value.")],
            require_token="good-token",
        )
        self.url = self.server.start()
        self.addCleanup(self.server.stop)

    def _transport(self, provider=None) -> HttpTransport:
        """One transport against the mock server."""
        transport = HttpTransport(self.url, token_provider=provider)
        self.addCleanup(transport.close)
        return transport

    def test_the_handshake_and_the_catalog_need_no_token(self):
        """The refusal arrives at the call, and not a moment earlier.

        This is the reason the client cannot check its credential while
        it connects: the server is perfectly happy to introduce itself.
        """
        transport = self._transport()

        handshake = transport.send(initialize())
        catalog = transport.send({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})

        self.assertEqual(handshake["result"]["serverInfo"]["name"], "mock-mcp")
        self.assertEqual(len(catalog["result"]["tools"]), 1)

    def test_a_call_without_a_token_is_an_auth_failure(self):
        """With no provider, the ``401`` is reported as what it is."""
        transport = self._transport()
        transport.send(initialize())

        with self.assertRaises(McpAuthError) as caught:
            transport.send(call_a_tool())

        self.assertNotIsInstance(caught.exception, McpProtocolError)
        self.assertEqual(self.server.calls, [], "the refused call must not have run")

    def test_the_failure_carries_the_metadata_the_server_pointed_at(self):
        """``WWW-Authenticate`` is read, so a sign-in can start from it."""
        transport = self._transport()
        transport.send(initialize())

        with self.assertRaises(McpAuthError) as caught:
            transport.send(call_a_tool())

        self.assertEqual(
            caught.exception.resource_metadata,
            "https://example.test/.well-known/oauth-protected-resource/mcp",
        )

    def test_a_stale_token_is_refreshed_once_and_the_call_goes_through(self):
        """The first ``401`` costs one refresh, not the call."""
        asked: List[bool] = []

        def provider(force: bool) -> str:
            asked.append(force)
            return "good-token" if force else "stale-token"

        transport = self._transport(provider)
        transport.send(initialize())

        answer = transport.send(call_a_tool())

        self.assertFalse(answer["result"]["isError"])
        self.assertEqual(self.server.calls, [("echo", {})])
        self.assertIn(True, asked, "the refresh must be asked for, not assumed")
        self.assertEqual(asked.count(True), 1, "one refusal, one refresh")

    def test_a_second_refusal_is_final(self):
        """A token that is still refused is not retried forever."""
        asked: List[bool] = []

        def provider(force: bool) -> str:
            asked.append(force)
            return "stale-token"

        transport = self._transport(provider)
        transport.send(initialize())

        with self.assertRaises(McpAuthError):
            transport.send(call_a_tool())

        self.assertEqual(asked.count(True), 1, "exactly one attempt to refresh")
        self.assertEqual(self.server.calls, [])

    def test_the_call_after_a_good_refresh_is_the_one_that_counts(self):
        """The refusal is not recorded as a call of the tool."""
        transport = self._transport(lambda force: "good-token")
        transport.send(initialize())
        transport.send(call_a_tool())

        self.assertEqual(len(self.server.calls), 1)


class TestWhatTheOperatorIsTold(unittest.TestCase):
    """The wording of the failure, which is the whole point of it."""

    def test_the_message_names_the_credentials_and_the_way_out(self):
        """Not a traceback, and not 'HTTP 401' and nothing else."""
        message = describe(McpAuthError("HTTP 401: no credential"))

        self.assertIn("credentials", message)
        self.assertIn("sign in again", message)


class TestTheHeadersOfTheFile(unittest.TestCase):
    """A header is where a key lives, so the file may name one instead."""

    def _read(self, text: str):
        """Read a file of servers written for the test."""
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(text)
        self.addCleanup(os.unlink, handle.name)
        return read_servers(Path(handle.name))

    def test_the_headers_of_a_server_are_read(self):
        """A plain header arrives as it was written."""
        servers = self._read(
            """
[[servers]]
name = "gmail"
transport = "http"
url = "https://example.test/mcp"
headers = { X-Api-Key = "k-123" }
"""
        )

        self.assertEqual(servers[0].headers, {"X-Api-Key": "k-123"})

    def test_a_header_may_name_an_environment_variable(self):
        """The key stays out of the file, where the next reader would find it."""
        with mock.patch.dict(os.environ, {"TEST_MCP_KEY": "s3cret"}):
            servers = self._read(
                """
[[servers]]
name = "gmail"
transport = "http"
url = "https://example.test/mcp"
headers = { Authorization = "Bearer ${TEST_MCP_KEY}" }
"""
            )

        self.assertEqual(
            servers[0].headers, {"Authorization": "Bearer s3cret"}
        )

    def test_headers_that_are_not_a_table_are_left_out(self):
        """A mistake in the file is a warning, not a failed boot."""
        servers = self._read(
            """
[[servers]]
name = "gmail"
transport = "http"
url = "https://example.test/mcp"
headers = "not-a-table"
"""
        )

        self.assertEqual(servers[0].headers, {})


if __name__ == "__main__":
    unittest.main()
