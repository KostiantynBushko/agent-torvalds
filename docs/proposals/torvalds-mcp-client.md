# Proposal: a general MCP client for the Torvalds agent

**Status:** proposed.  Nothing is implemented; the evidence is in
[`investigate/unreal-mcp-interface/INVESTIGATION_REPORT.md`](../../investigate/unreal-mcp-interface/INVESTIGATION_REPORT.md)
and the probe
[`probe_unreal_mcp_costs.py`](../../investigate/unreal-mcp-interface/probe_unreal_mcp_costs.py).

## 1. The problem

The agent reaches the world through **twelve toolkits**, and every one of
them is a Python module of this repository: the shell, the git, the
GitHub API, the database, the spreadsheet, the router of MikroTik.  The
toolkits are the agent's hands, and they are all written here.

The world is moving faster than the toolkits.  Programs now embed a
**Model Context Protocol server** in their own process, and any
MCP-compatible agent can drive them through it.  The investigation
measured the door and found it cheap — 90 lines of `httpx`, two round
trips, 467 bytes, no new dependency — and the server it measured is
only the first of its kind: a filesystem server, a database server, a
browser server and a dozen others speak the same protocol.

An integration with one server, proposed as a **toolkit**, is a client
of one server, written for one server, registered like the other
toolkits.  That is the wrong shape.  The protocol is the same for every
server, and a client that speaks it once should speak it for all of
them.  A toolkit per server is a copy of the transport per server, and
the copy drifts.

## 2. The goal

A **general MCP client** that:

* connects to **any** MCP server the operator names — a filesystem, a
  database, whatever runs on the machine;
* speaks the **transports of the specification** — Streamable HTTP,
  stdio, SSE — and not one of them;
* **materializes** the tools of the server as tools of the agent, so that
  the retriever the agent already has finds them;
* **bridges the two vocabularies** — the language of the protocol and
  the language of the task — with one line of configuration per server;
* **costs nothing** when no server is configured: the agent boots as it
  does today, and a server that is not running contributes no tools and
  one line in the log;
* **never** breaks the boot: a server that fails is a warning, not a
  failed run.

An integration with one server becomes **a section of the configuration
file**, not a toolkit.

## 3. What the investigation measured

Three facts, and they shape the whole design.

### 3.1 The transport is generic

The server that was measured speaks the protocol of the specification,
and the protocol does not know what that program is.  The probe speaks
it with `httpx` alone:

| | |
|---|---|
| the transport | Streamable HTTP, revision `2025-06-18` |
| the handshake | two round trips, 467 bytes in, 235 bytes out |
| the session | the id in the `Mcp-Session-Id` header |
| the version | the `MCP-Protocol-Version` header on every request after the handshake |
| the dependency | none — `httpx` is in the lock already, through LlamaIndex |

The client of the probe is a hundred lines.  **One implementation of
this serves every server**, and the one that was measured is not special
in it.

### 3.2 The vocabulary is not

The server describes its tools in the language of the protocol —
*toolsets*, *schemas*, *annotations* — and the model asks in the language
of the task — *tasks*, *projects*, *deadlines*.  The retriever of the
agent searches the name and the description of a tool, and the
measurement is the difference between two worlds:

| what the retriever searches | the tools of the server in the eight it hands out |
|---|---|
| the four meta-tools of the server, as the server names them | **0 of 8**, three times out of three |
| the same four, renamed after the server | **2 to 4 of 8** |
| the tools of the server, materialized as tools of the agent | **7 to 8 of 8** |

The unrelated question — *read the file of the project and count the
lines* — finds **no** tool of the server in any of the three, so the
design does not make the tools of the server appear where they do not
belong.

This is the one thing that does **not** generalize, and section 6 says
what the general feature does about it.

### 3.3 The catalog is not free

| the design | the fixed cost | the turns | the total |
|---|---|---|---|
| the four meta-tools | 551 | 3 | 1269 |
| every tool, up front | 4944 | 1 | 4944 |
| every tool, retrieved | 990 | 1 | 990 |

Forty-six tools of the model cost 4944 tokens — three quarters of the
budget of the prompt (`context_budget(8192)` = 6554) — for a feature
that most requests never touch.  The catalog itself is built **once**,
at the start of the session, and never enters the conversation.

This is the same defect the skills had, and the same one the tool
retriever was built to avoid.  The general client therefore hands its
tools to the retriever, and never to the prompt.

## 4. The shape

### 4.1 The library half — `mcp_client/`

The half that speaks the protocol and imports **no framework**:

```
mcp_client/
├── __init__.py
├── transport.py     # http, stdio, sse — the bytes and the framing
├── session.py       # the handshake, the session id, the version header, the reconnect
├── protocol.py      # tools/list, tools/call, resources/*, prompts/*
├── errors.py        # the JSON-RPC errors → the vocabulary of components/llm_errors.py
└── server.py        # one server: connect, list, call, close
```

The rules the client has to hold, and where they come from:

| the rule | what the client does |
|---|---|
| one call at a time | a lock around every call of a server; the second call waits |
| the session id | the header on every request after the handshake |
| the protocol version | the header on every request after the handshake |
| the server can restart | the session dies with it; the client re-initializes and rebuilds the catalog |
| the long calls | a `progressToken` in `_meta`, and a timeout longer than the timeout of the model |

### 4.2 The adapter half — `toolkits/mcp-toolkit/`

The half that imports LlamaIndex, the way every toolkit of this project
does it:

```
toolkits/mcp-toolkit/
├── README.md
├── __init__.py
├── agent_mcp_toolkit.py   # the adapter: the tools of the agent
└── tests/
```

It plugs into the two registration points that already exist, and both
are hand-written lists of the toolkits of the project:

* `agent_tool_selection.py::_discover_tools()` — the menu of `--select`;
* `agent_tool_retriever.py::collect_tools()` — the corpus of the
  retriever.

The adapter contributes the tools of **every** configured server, and it
follows the rule every toolkit of this project follows: it is imported
behind a guard, and a broken or absent toolkit never breaks the boot.

### 4.3 The configuration

The configuration of the agent is a **flat** file: `components/config.py`
holds one value per option, and a list or a table is refused with the
message *"the setting … must be a single value"*.  A list of servers is
not a flat value, and the chain of the overrides — flag, environment
variable, file, default — does not fit it either: what would
`TORVALDS_MCP_SERVERS` be?

Two shapes are possible:

| | the file | the cost |
|---|---|---|
| **A — a file of its own** | `~/.config/torvalds/mcp.toml` | the configuration of the agent is split in two |
| **B — a new kind of setting** | `[[mcp.servers]]` in `config.toml` | `components/config.py` grows a kind, a coercion, a rendering and a check |

**A is the recommendation.**  The list of servers is a different shape
from every other setting of the agent, the file is optional, and its
absence *is* the "off" state.  `components/config.py` is a core
component with a strict contract and its own tests, and the feature does
not need to change it.

The file of the operator:

```toml
# The MCP servers the agent talks to.  The file is optional: without it
# the agent has no MCP tools and runs as it does today.

[[servers]]
name = "example"
transport = "http"                 # http | stdio | sse
url = "http://127.0.0.1:8000/mcp"
timeout = 120
enabled = true
# The sentence that bridges the two vocabularies.  It is prepended to
# the description of every tool of this server.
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

The `description` is the one field that is not a protocol field, and it
is the one that decides whether the tools of the server are found.  See
section 4.5.

### 4.4 The materialization

`tools/list` returns flat tools with a JSON Schema.  That is **exactly**
the shape the retriever of the agent wants, and the general rule is
therefore short:

> **If the server exposes flat tools, materialize every one of them as a
> tool of the agent, and hand them to the retriever.**

```
the tool of the server          the tool of the agent
{ name, description,            mcp__<server>__<name>
  inputSchema }          ───►    description = <the hint> + the description of the server
                                 fn_schema   = the inputSchema, verbatim
                                 callable    = one generic async function
```

The details that decide whether it works:

* **The name is prefixed, never rewritten.**  The measurement shows the
  retriever finds `TaskToolset.CreateTask` because of *tasks*,
  *projects* and *deadlines*.  A prefix does not remove those words; a
  rewrite would.  The name of the server is prepended and the name of
  the tool is kept.
* **The name is sanitized, and the sanitizing is lossy.**  The names of
  the servers carry dots and slashes (`TaskToolset.CreateTask`,
  `github/create_issue`), and the names of the tools of a model want
  `^[a-zA-Z0-9_-]+$`.  LlamaIndex already does it —
  `ToolMetadata._sanitize_name()` replaces every other character with an
  underscore — so the client does not have to.  What the client **does**
  have to do is check the collisions **after** the sanitizing and not
  before: two names of one server that differ only in a dot become one
  name, and the second tool of the two would be unreachable.
* **The schema is the schema of the server.**  It is handed over
  unchanged, so the model sees the arguments the server expects.
* **The result is flattened.**  `content: [{type: "text", text: …}]`
  becomes one string.  The `isError` flag of the answer is **not** an
  exception: a tool that fails is a tool that failed, and the run goes
  on.
* **The pagination of `tools/list`** is read, because some servers
  paginate and a client that reads the first page only sees a part of
  the catalog.

### 4.5 The hint — the bridge between the two vocabularies

The fix the investigation found for the server it measured was to
hand-write a meta-tool and to describe it in the language of the task.
A general client cannot hand-write that for every server — but it does
not have to: **the operator knows what their server is about**, and one
sentence bridges the two vocabularies for every tool of that server at
once.

The `description` of the server is prepended to the description of every
tool of that server.  It is the general form of the fix, and it costs
one line of configuration instead of a hand-written adapter.

### 4.6 The escape hatch

A server can run in **tool-search mode**: `tools/list` returns four
meta-tools and nothing else, and the catalog is behind them.  A general
client cannot know that `list_toolsets` means *tasks and projects*.

The generic mitigation is to keep the meta-tools of the server, to
**prefix them with the name of the server** and to give them the hint:

| the tool of the server | the tool of the agent |
|---|---|
| `list_toolsets` | `mcp__example__list_toolsets` |
| `describe_toolsets` | `mcp__example__describe_toolsets` |
| `describe_tools` | `mcp__example__describe_tools` |
| `call_tool` | `mcp__example__call_tool` |

The measurement says that the prefix and the hint are worth **2 to 4 of
8**, where the names of the server alone are worth **0 of 8**.  The four
are always-on — the model has to be able to ask for a tool it cannot
see, the way the skill tools are always-on — and they cost 551 tokens.

So the general rule has two branches:

| the server | what the client does | the measured quality |
|---|---|---|
| flat `tools/list` | materialize every tool, hand them to the retriever | **7 to 8 of 8** |
| meta-tools (tool-search mode) | prefix them, give them the hint, keep them always-on | **2 to 4 of 8** |
| a server that needs the last of it | a per-server adapter on top of the core | 8 of 8 |

## 5. What it costs

| | the tokens | when |
|---|---|---|
| the tools the retriever hands out | 990 | every request that touches the server |
| the always-on escape hatch | 551 | every request |
| the catalog | 4218 | once per session, in the tool result, never in the prompt |
| the handshake | 467 bytes, two round trips | once per session |

The fixed cost of the integration is the same as the one the
investigation measured, and it is paid by the requests that touch the
server and by nobody else.

## 6. The limits

The limits are stated here because they are the design, not a footnote.

1. **The vocabulary has a floor.**  The general feature gets a server to
   *2 to 4 of 8* when the server hides its tools behind meta-tools, and
   to *7 to 8 of 8* when it does not.  The last of it is per-server
   work, and the general feature does not pretend otherwise.  The hint
   is what moves the first number, and it is one line.
2. **A stdio server is arbitrary code.**  The agent starts a program of
   the operator and gives it the tools of the agent.  The servers are
   **off by default**, they are named in the file of the operator, and
   the log says which ones were started.
3. **The flat-tools path is unproven against a real server.**  The mock
   of the probe is a model of a *meta-tool* server — the harder branch.
   The first thing to do is to run the probe against a real server with
   flat tools, and to measure the path the general feature will use most.
4. **The catalog of a server is not bounded.**  The fixed cost of the
   design grows with the catalog only through the tools the retriever
   hands out, and that number is bounded by the retriever — but a server
   with ten thousand tools is a catalog the retriever has to search, and
   the search is a semantic one over the whole corpus.
5. **The resources and the prompts of MCP are not used yet.**  Some
   servers ship no resources and no prompts; other servers do.  The
   client reads them, and the first version does not turn them into
   tools.

## 7. What it does not do

* **It does not make the agent an MCP server.**  The agent does not
  expose itself to other clients.  That is a different feature, and it
  has a hard problem of its own: the human-in-the-loop question has no
  channel in the protocol.
* **It does not put the model behind MCP.**  The chat model is reached
  the way it is reached today.  A model behind an MCP server is a tool
  call, and the loop of the agent — the streaming, the questions, the
  statistics, the context guard — would have to be rebuilt on top of a
  tool result.
* **It does not write a toolkit per server.**  That is the thing this
  proposal replaces.
* **It does not depend on the `mcp` package of Python.**  The transport
  is a hundred lines of `httpx` for HTTP, and the same amount for
  stdio.  The package earns its place when OAuth, sampling and
  elicitation are needed, and not before.
* **It does not change the security posture of a server.**  A server
  that has no authentication of its own keeps none, and the client does
  not make it reachable: the loopback interface is the default, and a
  remote server is the operator's decision.

## 8. The shape of the work

1. **Generalize the probe.**  Turn the mock of the server that was
   measured into a **generic** mock MCP server — flat tools, and a
   tool-search-mode variant — and measure the general path: the cost of materializing
   *N* tools, the hit rate with and without the hint, the cost of the
   always-on escape hatch.  The numbers of the investigation are for one
   server; the general feature needs the numbers as a function of the
   size of the catalog.
2. **`mcp_client/`** — the transport (http, stdio, sse), the session,
   the protocol, the errors.  No framework.
3. **`toolkits/mcp-toolkit/`** — the adapter: read the file of the
   servers, connect, materialize, register.
4. **Wire the two orchestrators** — `agent-torvalds.py` and
   `agent-torvalds-mw.py` both build their tools, and both have to know
   about the servers.
5. **A server becomes a section of the file** — and, if the operator
   wants the 8 of 8 for it, a thin per-server adapter on top of the
   core.

## 9. The branch

**This document** rides the branch it was written on, and it changes
nothing: it is a proposal, and the README and the changelog are not
touched by it.

**The work it proposes** goes on its own branch, off `master`, and it
reaches `master` through a pull request.  The branch is created with the
approval of the operator, and the name is part of that question.
