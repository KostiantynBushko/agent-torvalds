"""
Tests of the configuration of the MCP servers.

The file of the servers is optional, and its absence is the "off"
state.  The tests check that a file that cannot be read is a warning
and not a failed boot.

They live inside the hyphenated package directory, so they use
**relative** imports (``from ..config import ...``).  The module-local
``tests/`` directory must **not** contain an ``__init__.py`` - see the
layout contract in ``test_package_layout.py``.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ..config import (
    CONFIG_ENV_VAR,
    default_config_path,
    load_servers,
    read_servers,
)


class TestReadServers(unittest.TestCase):
    """The reading of the file of the servers."""

    def _write(self, text: str) -> Path:
        """Write a file of the servers and return its path."""
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(text)
        return Path(handle.name)

    def test_a_file_that_is_not_there_is_the_off_state(self):
        """Without the file there are no servers, and that is not a failure."""
        self.assertEqual(read_servers(Path("/nonexistent/mcp.toml")), [])

    def test_a_server_is_read(self):
        """A server of the file is read whole."""
        path = self._write(
            """
[[servers]]
name = "unreal"
transport = "http"
url = "http://127.0.0.1:8000/mcp"
timeout = 120
enabled = true
description = "The Unreal Engine Editor."
"""
        )
        servers = read_servers(path)
        self.assertEqual(len(servers), 1)
        server = servers[0]
        self.assertEqual(server.name, "unreal")
        self.assertEqual(server.transport, "http")
        self.assertEqual(server.url, "http://127.0.0.1:8000/mcp")
        self.assertEqual(server.timeout, 120.0)
        self.assertTrue(server.enabled)
        self.assertEqual(server.description, "The Unreal Engine Editor.")

    def test_a_stdio_server_is_read(self):
        """A server that is a child process is read whole."""
        path = self._write(
            """
[[servers]]
name = "files"
transport = "stdio"
command = "npx"
args = ["-y", "@modelcontextprotocol/server-filesystem", "/srv/projects"]
env = { LOG_LEVEL = "error" }
timeout = 30
description = "The filesystem of the machine."
"""
        )
        servers = read_servers(path)
        self.assertEqual(len(servers), 1)
        server = servers[0]
        self.assertEqual(server.transport, "stdio")
        self.assertEqual(server.command, "npx")
        self.assertEqual(
            server.args, ["-y", "@modelcontextprotocol/server-filesystem", "/srv/projects"]
        )
        self.assertEqual(server.env, {"LOG_LEVEL": "error"})
        self.assertEqual(server.timeout, 30.0)

    def test_a_file_that_cannot_be_parsed_is_a_warning(self):
        """A broken file leaves the agent without MCP tools, and it starts."""
        path = self._write("this is not toml [[[")
        self.assertEqual(read_servers(path), [])

    def test_a_server_without_a_name_is_left_out(self):
        """A table that is not a server is left out."""
        path = self._write(
            """
[[servers]]
transport = "http"
url = "http://127.0.0.1:8000/mcp"
"""
        )
        self.assertEqual(read_servers(path), [])

    def test_a_timeout_that_is_not_a_number_falls_back(self):
        """A timeout that is not a number does not break the file."""
        path = self._write(
            """
[[servers]]
name = "unreal"
timeout = "soon"
"""
        )
        servers = read_servers(path)
        self.assertEqual(servers[0].timeout, 120.0)

    def test_the_tool_search_flag_is_read(self):
        """A server that hides its catalog behind meta-tools says so."""
        path = self._write(
            """
[[servers]]
name = "unreal"
tool_search = true
"""
        )
        self.assertTrue(read_servers(path)[0].tool_search)


class TestLoadServers(unittest.TestCase):
    """The servers the agent talks to."""

    def _write(self, text: str) -> Path:
        """Write a file of the servers and return its path."""
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".toml", delete=False, encoding="utf-8"
        )
        with handle:
            handle.write(text)
        return Path(handle.name)

    def test_a_server_that_is_switched_off_is_not_used(self):
        """A server that is switched off is not contacted at all."""
        path = self._write(
            """
[[servers]]
name = "unreal"
enabled = false

[[servers]]
name = "files"
enabled = true
"""
        )
        servers = load_servers(path)
        self.assertEqual([server.name for server in servers], ["files"])

    def test_the_environment_points_at_another_file(self):
        """The environment variable names the file of the servers."""
        path = self._write(
            """
[[servers]]
name = "unreal"
"""
        )
        servers = load_servers(environ={CONFIG_ENV_VAR: str(path)})
        self.assertEqual([server.name for server in servers], ["unreal"])

    def test_the_default_path_is_next_to_the_configuration(self):
        """The file of the servers sits next to the configuration of the agent."""
        from components.config import default_config_dir

        path = default_config_path({})
        self.assertEqual(path.parent, default_config_dir({}))
        self.assertEqual(path.name, "mcp.toml")


if __name__ == "__main__":
    unittest.main()
