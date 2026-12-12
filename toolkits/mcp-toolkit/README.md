# MCP Toolkit

The MCP toolkit lets the agent reach any program that speaks the
**Model Context Protocol** — the protocol that lets an agent drive a
program that is not the agent.

A filesystem, a database and a browser are such programs, and so is any
program that embeds an MCP server in itself.  The client does not know
which one it talks to: it speaks the protocol, and the protocol is the
same for all of them.

---

## Table of Contents

1. [Overview](#1-overview)
2. [Installation](#2-installation)
3. [Configuration](#3-configuration)
4. [The tools](#4-the-tools)
5. [How the tools are found](#5-how-the-tools-are-found)
6. [The transports](#6-the-transports)
7. [Limitations](#7-limitations)
8. [Security](#8-security)
9. [Troubleshooting](#9-troubleshooting)
10. [Architecture](#10-architecture)

---

## 1. Overview

The feature has two halves:

```
toolkits/mcp-toolkit/                    the toolkit folder - and the package
├── agent_mcp_toolkit.py                 the LlamaIndex adapter - the only module
│                                        that knows about the framework
├── transport.py, session.py, …          the reusable library - the protocol
│
    ▼
agent-torvalds.py / -mw.py               the orchestrators
```

The **library half** speaks the protocol and imports no framework, so
it is usable - and testable - as a plain Python library:

```python
from toolkits.mcp_toolkit import McpServer, ServerConfig

server = McpServer(
    ServerConfig(
        name="example",
        transport="http",
        url="http://127.0.0.1:8000/mcp",
    )
)
server.connect()
print(server.list_tools())
```

The **adapter half** turns the tools of the servers into the tools of
the agent and hands them to the retriever.

---

## 2. Installation

The toolkit needs `httpx` for the two network transports:

```bash
pip install httpx
```

`httpx` is already in the lock of the project - it comes with
LlamaIndex - but it is declared here because the toolkit imports it
directly.

The **stdio** transport needs nothing beyond the standard library: the
server is a child process, and the messages are newline-delimited JSON
on its standard input and output.

---

## 3. Configuration

The servers live in a file of their own, next to the configuration of
the agent:

```
~/.config/torvalds/mcp.toml
```

The file is **optional**.  Without it the agent has no MCP tools and
runs as it does today - the absence of the file *is* the "off" state,
and nothing has to be switched off.

```toml
# The MCP servers the agent talks to.  The file is optional: without it
# the agent has no MCP tools and runs as it does today.

[[servers]]
name = "example"
transport = "http"                 # http | stdio | sse
url = "http://127.0.0.1:8000/mcp"
timeout = 120
enabled = true
description = "An example server: the tasks it keeps, the projects they belong to."

[[servers]]
name = "files"
transport = "stdio"
command = "npx"
args = ["-y", "@modelcontextprotocol/server-filesystem", "/srv/projects"]
env = { LOG_LEVEL = "error" }
timeout = 30
enabled = true
description = "The filesystem of the machine: read, write and search files and directories."
```

| Field | Default | What it does |
|---|---|---|
| `name` | — | The name of the server.  It is the prefix of the names of its tools, so it has to be short and different from the other names |
| `transport` | `http` | How the messages travel: `http`, `stdio` or `sse` |
| `url` | — | The endpoint of the server, for `http` and `sse` |
| `command` | — | The program to run, for `stdio` |
| `args` | `[]` | The arguments of the program |
| `env` | `{}` | The environment of the program, on top of the environment of the agent |
| `cwd` | — | The working directory of the program |
| `timeout` | `120` | The seconds a single call may take |
| `enabled` | `true` | Whether the server is used at all |
| `description` | `""` | The sentence that says what the server is about - see below |
| `tool_search` | `false` | Whether the server hides its catalog behind meta-tools - see below |

The environment variable `TORVALDS_MCP_CONFIG` points at another file
of the servers.  It exists for the tests, for a second installation,
and for the operator who keeps the configuration of several machines
in one place.

### The `description` is the bridge

The `description` is the one field that is not a field of the
protocol, and it is the one that decides whether the tools of the
server are found.

A server describes its tools in the language of the protocol -
*toolsets*, *schemas*, *annotations* - and the model asks in the
language of the task - *tasks*, *projects*, *deadlines*.  The
retriever of the agent searches the name and the description of a tool,
so a tool whose description talks about *toolsets* is invisible to a
question about the tasks.

The measurement of the investigation says it plainly:

| what the retriever searches | the tools of the server in the eight it hands out |
|---|---|
| the four meta-tools of the server, as the server names them | **0 of 8** |
| the same four, renamed after the server | **2 to 4 of 8** |
| the tools of the server, materialized as tools of the agent | **7 to 8 of 8** |

One sentence of configuration moves the number from zero to two, and
the materialization moves it to seven.

### The `tool_search` flag

A server in **tool-search mode** answers `tools/list` with a few
meta-tools - the tools that describe and call the real ones - and the
real catalog is behind them.  The retriever finds such a meta-tool
only two to four times out of eight, so the meta-tools of such a
server are kept **always on** instead: the model has to be able to ask
for a tool it cannot see, the way the skill tools are always on.

```toml
[[servers]]
name = "example"
transport = "http"
url = "http://127.0.0.1:8000/mcp"
tool_search = true
description = "An example server: the tasks it keeps, the projects they belong to."
```

The cost is the four schemas, and it is paid by every request.  A
server that is not in tool-search mode contributes nothing here: its
tools are found by the retriever, seven to eight times out of eight,
and putting them in the prompt as well would cost the whole catalog on
every request.

The two sets of tools do not overlap.  The agent holds the always-on
tools and the retrieved ones side by side, so a tool that is in both
would be in the prompt twice.

### The servers are not a category of the menu

The startup tool selection menu asks which **toolkits** to load.  The
servers of the operator are not a toolkit choice: the operator has
already made it by writing the file of the servers, and the menu does
not ask about them a second time.

The tools of the servers are therefore always with the agent.  The menu
shows the categories of the other toolkits only, and the summary names
the servers that came along.

---

## 4. The tools

The toolkit contributes **no tools of its own**.  It contributes the
tools of the servers, and the number of them is the number the
servers offer.

A tool of a server carries the name of the server in front of its
own name:

```
mcp__example__TaskToolset.CreateTask
```

The name of the tool is **kept**, not rewritten: the retriever looks
for the words of the name, and a prefix does not remove them.

The description of a tool is the description of the server, then the
description of the tool, then the category:

```
An example server: the tasks it keeps, the projects they belong to. Creates a task in a project. Category: MCP (example)
```

The schema of the server is the schema of the tool, unchanged: the
model sees the arguments the server expects.

---

## 5. How the tools are found

The tools of the servers are handed to the **retriever** of the agent,
not to the prompt.  The model finds the ones that fit the question and
not the whole catalog.

The cost of the catalog is paid **once**, at the start of the session,
and it never enters the conversation:

| | the tokens | when |
|---|---|---|
| the tools the retriever hands out | 990 | every request that touches the server |
| the always-on escape hatch | 551 | every request |
| the catalog | 4218 | once per session, never in the prompt |

The naive design - every tool of the server in the prompt - costs
4944 tokens on every request, three quarters of the window of the
operator, for a feature that most requests never touch.

---

## 6. The transports

The client speaks the three transports of the specification.

| the transport | how it works | when to use it |
|---|---|---|
| `http` | One POST per message, the answer in the body.  The session id and the protocol version travel in headers | The modern default.  The servers that embed one in their process use it |
| `stdio` | The server is a child process, and the messages are newline-delimited JSON on its standard input and output | The most common form in the wild - the `npx` servers |
| `sse` | A long-lived GET carries the answers back, and the requests go out over a POST | The older transport, for the servers that still use it |

---

## 7. Limitations

The limits are stated here because they are the design, not a
footnote.

1. **The vocabulary has a floor.**  The general feature gets a server
   to *2 to 4 of 8* when the server hides its tools behind
   meta-tools, and to *7 to 8 of 8* when it does not.  The last of it
   is per-server work, and the general feature does not pretend
   otherwise.  The `description` is what moves the first number, and
   it is one line.
2. **The resources and the prompts of MCP are not used yet.**  The
   client reads them, and the first version does not turn them into
   tools.
3. **The catalog of a server is not bounded.**  The fixed cost of the
   design grows with the catalog only through the tools the retriever
   hands out, and that number is bounded by the retriever - but a
   server with ten thousand tools is a catalog the retriever has to
   search, and the search is a semantic one over the whole corpus.
4. **The agent is not an MCP server.**  The agent does not expose
   itself to other clients.  That is a different feature, and it has a
   hard problem of its own: the human-in-the-loop question has no
   channel in the protocol.

---

## 8. Security

- **A stdio server is arbitrary code.**  The agent starts a program of
  the operator and gives it the tools of the agent.  The servers are
  **off by default** - the file is optional and its absence is the
  "off" state - and the log says which ones were started.
- **The client does not change the security posture of a server.**  A
  server that has no authentication of its own keeps none, and the
  client does not make it reachable: the loopback interface is the
  default, and a remote server is the operator's decision.
- **The tools of a server are the tools of the agent.**  A server that
  can write files can write files through the agent.  The `description`
  of the server is what the model reads before it calls it.

---

## 9. Troubleshooting

**The agent has no MCP tools.**  The file of the servers is missing, or
every server in it is switched off.  The file is
`~/.config/torvalds/mcp.toml`, and `TORVALDS_MCP_CONFIG` points at
another one.

**A server does not answer.**  The log says which one and why.  The
agent starts anyway, and the tools of the other servers are there.

**The model does not find the tools of a server.**  The `description`
of the server is missing, or it does not name what the server is
about.  The retriever searches the name and the description, and the
words of the task have to be in one of them.

**The tools of a server are found, but the model cannot reach the
catalog behind them.**  The server hides its catalog behind
meta-tools, and `tool_search = true` was not set.  The meta-tools are
then found by the retriever only two to four times out of eight.

---

## 10. Architecture

```
toolkits/mcp-toolkit/
├── README.md                    this file
├── __init__.py                  the public API of the library half
├── transport.py                 http, stdio, sse - the bytes and the framing
├── session.py                   the handshake, the session id, the reconnect
├── protocol.py                  tools/list, tools/call, resources, prompts
├── errors.py                    the JSON-RPC errors -> the words of the operator
├── server.py                    one server: connect, list, call, close
├── config.py                    the file of the servers
├── materialize.py               the tools of a server -> the tools of the agent
├── agent_mcp_toolkit.py         the LlamaIndex adapter - the only module
│                                that imports the framework
├── pyproject.toml               the package metadata
├── py.typed                     the PEP 561 marker
└── tests/                       the tests of the toolkit
```

The library half imports **no framework**.  The adapter is the one
module that knows about LlamaIndex, and it is imported on demand
through the alias that `toolkits/__init__.py` registers:

```python
from toolkits.mcp_toolkit.agent_mcp_toolkit import get_all_tools
```

The evidence of the design is in
[the investigation of the MCP interface](../../investigate/unreal-mcp-interface/),
and the design of record is
[`docs/proposals/torvalds-mcp-client.md`](../../docs/proposals/torvalds-mcp-client.md).

A worked example of a server wired end to end — the OAuth client, the
`mcp.toml` block, the sign-in and the troubleshooting — is
[`docs/gmail-mcp.md`](../../docs/gmail-mcp.md): Google's remote Gmail
server, reached over HTTP with its own OAuth flow.
