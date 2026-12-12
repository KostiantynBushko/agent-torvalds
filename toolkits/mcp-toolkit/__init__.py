"""
MCP Toolkit - core package.

Home directory for the MCP toolkit.  This package is the **reusable
library** half of the feature:

* The library half contains **no LlamaIndex imports** so it stays
  independently testable and can be used as a plain library by any
  Python application.
* The LlamaIndex adapter is a **submodule of this package** -
  ``agent_mcp_toolkit.py`` - and imports this package.  It is the one
  module of the feature that knows about LlamaIndex, and it is
  imported on demand, so importing the library never pulls LlamaIndex
  in.

The library half speaks the **Model Context Protocol** - the protocol
that lets an agent reach a program that is not the agent.  A
filesystem, a database and a browser are such programs, and so is any
program that embeds an MCP server in itself.  The client does not know
which one it talks to: it speaks the protocol, and the protocol is the
same for all of them.

Importing this package
-----------------------
The directory name contains a hyphen, which is not a valid Python
identifier.  Use the alias registered by ``toolkits/__init__.py``::

    from toolkits.mcp_toolkit import McpServer, ServerConfig

or load it explicitly::

    import importlib
    mcp_toolkit = importlib.import_module("toolkits.mcp-toolkit")

Public API
----------
The server
    ``McpServer`` - one server: connect, list, call, close.
    ``ServerConfig`` - how one server is reached.

The session
    ``McpSession`` - the handshake, the session id, the reconnect.

The protocol
    ``list_tools`` - every tool of a server, the cursor followed.
    ``call_tool`` - one tool of a server.

The transports
    ``HttpTransport`` - Streamable HTTP.
    ``StdioTransport`` - the server as a child process.
    ``SseTransport`` - the older HTTP+SSE transport.

The configuration
    ``load_servers`` - the servers of the file of the operator.
    ``default_config_path`` - where that file is.

The errors
    ``McpError`` and its kinds, with ``describe`` and ``log_failure``.

Layout contract
---------------

::

    toolkits/
    |-- __init__.py                 # package root + import alias shim
    `-- mcp-toolkit/                 # <-- this directory
        |-- __init__.py             # public API surface (this file)
        |-- transport.py             # http, stdio, sse - the bytes and the framing
        |-- session.py               # the handshake, the session id, the reconnect
        |-- protocol.py              # tools/list, tools/call, resources, prompts
        |-- server.py                # one server: connect, list, call, close
        |-- config.py                # the file of the servers
        |-- materialize.py           # the tools of a server -> the tools of the agent
        |-- agent_mcp_toolkit.py     # the LlamaIndex adapter - the only
        |                            # LlamaIndex-dependent module in here
        |-- py.typed                 # PEP 561 marker
        `-- tests/                   # module-local tests (no __init__.py!)

Import rules
    * Use **relative imports** inside the package (``from .transport
      import ...``).  They are the only form that works when the
      package is loaded through ``importlib.import_module("toolkits.mcp-toolkit")``.
    * Nothing in the **library half** of this package may import
      LlamaIndex.  The agent adapter is the single, named exception - it
      is the only module that knows about LlamaIndex, and it is
      imported on demand through the alias::

          from toolkits.mcp_toolkit.agent_mcp_toolkit import get_all_tools

Test placement
    * The module-local ``tests/`` directory must **not** contain
      ``__init__.py``.  With it, pytest resolves the test module against
      the *root* ``tests`` package, the relative imports fail with
      "attempted relative import beyond top-level package", and a
      basename collision with a root test file aborts the whole
      collection.
    * The suite must run with ``--import-mode=importlib`` (set in
      ``pytest.ini``) and the test directory must be listed in
      ``testpaths``.
"""

from __future__ import annotations

#: The canonical, import-safe alias for this package.
#:
#: The directory name contains a hyphen, so the package cannot be reached
#: with a plain ``import`` statement.  ``toolkits/__init__.py`` registers
#: the alias ``toolkits.mcp_toolkit`` for it.  This attribute is the
#: **code-level** reference to that canonical name: a static reader - an
#: IDE, an import resolver, a linter, a packaging tool - can find the
#: import path here without having to execute the alias shim.
__toolkit_alias__ = "mcp_toolkit"

# The submodules are imported with *relative* imports.  That is the only
# form that works when the package is loaded through
# ``importlib.import_module("toolkits.mcp-toolkit")`` - an absolute import
# would contain the hyphen and be a SyntaxError.
from .config import (
    CONFIG_ENV_VAR,
    CONFIG_FILENAME,
    default_config_path,
    load_servers,
    read_servers,
)
from .errors import (
    McpError,
    McpProtocolError,
    McpRpcError,
    McpSessionExpired,
    McpTimeoutError,
    McpToolError,
    McpTransportError,
    describe,
    log_failure,
)
from .oauth import (
    AuthServerMetadata,
    ClientInfo,
    OAuthFlow,
    OAuthTokenProvider,
    Token,
    TokenStore,
    discover,
    pkce_pair,
)
from .protocol import (
    call_tool,
    list_prompts,
    list_resources,
    list_tools,
    read_resource,
)
from .server import McpServer, ServerConfig
from .session import McpSession
from .transport import (
    HttpTransport,
    SseTransport,
    StdioTransport,
    Transport,
)

__version__ = "0.1.0"

__all__ = [
    # The server
    "McpServer",
    "ServerConfig",
    # The session
    "McpSession",
    # The protocol
    "call_tool",
    "list_prompts",
    "list_resources",
    "list_tools",
    "read_resource",
    # The transports
    "HttpTransport",
    "SseTransport",
    "StdioTransport",
    "Transport",
    # The credential
    "AuthServerMetadata",
    "ClientInfo",
    "OAuthFlow",
    "OAuthTokenProvider",
    "Token",
    "TokenStore",
    "discover",
    "pkce_pair",
    # The configuration
    "CONFIG_ENV_VAR",
    "CONFIG_FILENAME",
    "default_config_path",
    "load_servers",
    "read_servers",
    # The errors
    "McpError",
    "McpProtocolError",
    "McpRpcError",
    "McpSessionExpired",
    "McpTimeoutError",
    "McpToolError",
    "McpTransportError",
    "describe",
    "log_failure",
    # Logging
    "__version__",
]
