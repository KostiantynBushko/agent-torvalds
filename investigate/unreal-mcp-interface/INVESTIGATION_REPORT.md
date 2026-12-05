# Investigation Report: can the agent drive the Unreal Engine Editor through Unreal MCP, and what does it cost

**Status:** measured and designed.  Nothing is implemented — the work that
follows the report is a separate change, with its own branch.
**Branch:** the branch the operator named — the current one,
`fix/log-rotation-symlink-target`.  No branch was created.
**Probe:** [`probe_unreal_mcp_costs.py`](probe_unreal_mcp_costs.py) — read-only.
It starts a mock of the server of the plugin on the loopback interface,
speaks the Streamable HTTP transport to it with a client that uses nothing
but `httpx`, and prints the numbers below.
**Sources:** the documentation of Epic Games — *"Unreal MCP in Unreal
Editor"* and *"Run External AI Agents in the Unreal Assistant Panel"* (Unreal
Engine 5.9 documentation), and the specification of the Model Context
Protocol (transports, lifecycle, tools), revision `2025-06-18`.

---

## 1. The question

The operator's note points at three pages of Epic Games: the plugin
**Unreal MCP**, the **Unreal Assistant panel** that runs an external agent
inside the editor, and the **setup of the editor**.  The plugin embeds a
Model Context Protocol server inside the Unreal Editor process, and any
MCP-compatible agent can drive the editor over it.

The question this report answers is therefore:

> Can `agent-torvalds` reach the Unreal Engine Editor through that server,
> and what does the integration cost on the window the model actually has?

Two things have to be answered together, because they decide each other:

1. **What does the agent have to implement?**  The server speaks one
   transport, and the agent speaks none of them yet.
2. **How do the tools of the editor reach the model?**  The editor has
   hundreds of them, and the model of the operator has an 8192-token
   window.

The second question is the one that decides the design, and it is the one
that is easy to get wrong: the plugin has a **tool-search mode** that
hides the tools of the editor behind four meta-tools, and the four
meta-tools are described in the language of the **protocol**, not in the
language of the **editor**.  Section 3.4 measures what that costs.

---

## 2. The measurement

### 2.1 What the server is

From the documentation of the plugin:

| | |
|---|---|
| the transport | **Streamable HTTP** and SSE only — the stdio and the WebSocket transports are **not** supported |
| the endpoint | `http://127.0.0.1:8000/mcp` — the port and the path are settings |
| the binding | the loopback interface, by default |
| the authentication | **none** — "any local process, and any browser page served from `localhost`, `127.0.0.1` or `[::1]`, can call the editor's tools" |
| the origin | checked against an allow-list — `localhost`, `127.0.0.1`, `[::1]`, and whatever the operator adds |
| the concurrency | **one tool call at a time**, on the game thread |
| the long calls | the client sends a `progressToken` in `_meta`, and the server answers with `notifications/progress` |
| the identity | `serverInfo.name` is `unreal-mcp`, and the answer of `initialize` carries the instance — the id, the pid, the engine version, the branch, the changelist and the project — in `_meta["com.epicgames.unrealengine/instance"]` |
| the resources | supported, but the engine ships none |
| the prompts | **not** supported |
| the state | the plugin is **experimental**; the APIs and the data formats may change |

The plugin is enabled by default, and it starts its server with the editor
(`Auto Start Server`, on by default).  The server can also be started by
hand — `ModelContextProtocol.StartServer [port]` in the editor console — and
a commandlet needs `-ModelContextProtocolStartServer`.

### 2.2 The handshake

The probe speaks the transport of the specification: one JSON-RPC message
per POST, the `Accept` header with `application/json` and
`text/event-stream`, the session id in the `Mcp-Session-Id` header, and the
`MCP-Protocol-Version` header on every request after the handshake.

```
  the endpoint                                 http://127.0.0.1:45709/mcp
  the protocol version                         2025-06-18
  the server                                   {"name": "unreal-mcp", "version": "5.9.0"}
  the session id                               session-0001
  the instance                                 {"instanceId": "instance-0001", "processId": 4242, "engineVersion": "5.9.0", "branch": "++UE5+Release-5.9", "changelist": 0, "projectName": "MyProject"}
  the instructions                             The tools of the Unreal Editor. Use list_toolsets to find them.
  the round trips of the handshake             2
  the bytes in                                 467
  the bytes out                                235
```

**Two round trips and 467 bytes** buy the whole session: the
`initialize` and the `notifications/initialized` that follows it.  The
client is small — the probe's client is a hundred lines of `httpx`, and the
`mcp` package of Python is **not** needed.

### 2.3 The tools

The plugin runs in **tool-search mode** by default (`bEnableToolSearch =
true`).  In that mode `tools/list` returns **four meta-tools** and nothing
else:

```
  the tools of tools/list                      4
    list_toolsets                              9 tokens of description
    describe_toolsets                          36 tokens of description
    describe_tools                             31 tokens of description
    call_tool                                  34 tokens of description
  the tokens of the four schemas               551
  the tools of the catalog                     46
  the toolsets of the catalog                  14
  the tokens of every schema                   4944
  the tokens of one schema, on average         107
```

The catalog of the probe is a **model** of the real one — fourteen
toolsets and forty-six tools, built from the toolsets the documentation
names (actors, blueprints, widget blueprints, materials, MetaSounds,
Niagara, PCG, level sequences, Slate widgets, automation tests, profiling,
the agent skills of the editor).  The real catalog is larger; the number
that scales is the **107 tokens of one schema**.

### 2.4 The three designs

The three ways of putting the tools of the editor in front of the model,
measured against the budget of the prompt (`context_budget(8192)` = 6554):

```
  design                     fixed cost   turns   the result   the total
  --------------------------------------------------------------------------
  A  the four meta-tools         551       3          718        1269
  B  every tool, up front       4944       1            0        4944
  C  every tool, retrieved       990       1            0         990

  the share of the budget, design A            8.4%
  the share of the budget, design B           75.4%
  the share of the budget, design C           15.1%
  the room left, design A                      5285
  the room left, design B                      1610
  the room left, design C                      5564
```

* **A — the four meta-tools.**  The model asks the server what it has
  (`list_toolsets`), asks for the tools of the toolsets it needs
  (`describe_toolsets`), and calls one (`call_tool`).  The fixed cost is
  the smallest of the three, but the discovery path costs **three turns**
  and the two intermediate answers land in the conversation:

  ```
  the answer of list_toolsets                  413
  the answer of describe_toolsets              305
  the answer with the schemas                  763
  the bytes of the answer of list_toolsets     1830
  ```

* **B — every tool of the editor, up front.**  The model sees all of them
  and calls one in a single turn.  The price is **4944 tokens on every
  request** — three quarters of the window of the operator, for a feature
  that most requests never touch.  This is the same mistake the skills
  made, and the same one the tool retriever was built to avoid
  (`investigate/agent-skills/`).

* **C — every tool of the editor, retrieved.**  The tools of the editor
  become tools of the agent, and the retriever that the agent already has
  hands out the eight that fit the question.  The fixed cost is the eight
  schemas: **990 tokens**, 15% of the budget.

The catalog itself is built **once**, at the start of the session, and it
never enters the conversation:

```
  the round trips to build the catalog         1
  the tokens of the catalog with the schemas   4218
  the bytes of the catalog with the schemas    18531
```

One round trip — `describe_toolsets` with every toolset and
`include_schemas: true` — and the whole catalog, with the arguments of
every tool.

### 2.5 The retriever — the decisive measurement

The retriever of the agent searches the **name and the description** of
the tools.  The probe indexed the 156 tools of the agent together with
each of the three candidate sets, and asked the retriever the same
questions.

**The four meta-tools of the server, with the descriptions the server
gives them:**

```
    the query: add a point light above the selected actor in the level
        tan
        cos
        sin
        power
        add
        correlation_matrix
        git_add_all_changes
        log10
        the Unreal tools in the eight: 0
```

```
    the query: create a blueprint for a character and compile it
        git_branch_create
        shodan_raw
        cp
        factorial
        copy_sheet
        write_file
        github_create_pull_request
        git_configure_credentials
        the Unreal tools in the eight: 0
```

```
    the query: what actors do I have selected in the editor
        scan_directory
        shodan_list_scans
        save_request_stats
        find_package_for_command
        check_git_status
        set_cell_value
        git_get_user_info
        git_branch_list
        the Unreal tools in the eight: 0
```

**Zero of eight, three times out of three.**  The model would never see
the tools of the editor, and the editor would be unreachable — not
because the transport is wrong, but because the descriptions of the
meta-tools talk about *toolsets*, *schemas* and *annotations*, and the
question talks about *actors*, *blueprints* and *levels*.

**The same four tools, named after the editor they reach:**

```
    the query: add a point light above the selected actor in the level
        unreal_list_toolsets  <- unreal
        unreal_call_tool  <- unreal
        tan
        cos
        sin
        power
        add
        correlation_matrix
        the Unreal tools in the eight: 2
```

```
    the query: what actors do I have selected in the editor
        unreal_list_toolsets  <- unreal
        unreal_describe_toolsets  <- unreal
        unreal_describe_tools  <- unreal
        unreal_call_tool  <- unreal
        scan_directory
        shodan_list_scans
        save_request_stats
        find_package_for_command
        the Unreal tools in the eight: 4
```

**The tools of the editor, materialized as tools of the agent:**

```
    the query: add a point light above the selected actor in the level
        ActorToolset.SpawnActor  <- unreal
        ActorToolset.ListActors  <- unreal
        ActorToolset.DeleteActor  <- unreal
        ActorToolset.SetActorTransform  <- unreal
        SequencerToolset.AddSequencerTrack  <- unreal
        SequencerToolset.CreateLevelSequence  <- unreal
        ActorToolset.GetActorTransform  <- unreal
        tan
        the Unreal tools in the eight: 7
```

```
    the query: create a blueprint for a character and compile it
        BlueprintToolset.CompileBlueprint  <- unreal
        BlueprintToolset.CreateBlueprint  <- unreal
        BlueprintToolset.AddBlueprintVariable  <- unreal
        BlueprintToolset.AddBlueprintFunction  <- unreal
        BlueprintToolset.ListBlueprints  <- unreal
        WidgetBlueprintToolset.CreateWidgetBlueprint  <- unreal
        WidgetBlueprintToolset.ListWidgets  <- unreal
        WidgetBlueprintToolset.AddWidget  <- unreal
        the Unreal tools in the eight: 8
```

**Seven and eight of eight.**  The retriever is good at finding the tools
of the editor — their names and their descriptions are the domain — and
bad at finding the *protocol* that carries them.  The unrelated question
("read the file of the project and count the lines") finds **no** Unreal
tool in either case, so the design does not make the editor tools appear
where they do not belong.

### 2.6 The posture

```
  a request from a foreign origin              HTTP 403
  a handshake with no credentials              HTTP 200
  the address of the server                    127.0.0.1:45709
  two calls that overlap                       accepted, rejected (HTTP 409: ...)
  the calls the server refused                 1
```

* The **origin check** works: a page that is not on the allow-list is
  refused.
* The **authentication** does not exist: the handshake succeeds with no
  credentials at all.  Anything that can reach the loopback port can
  drive the editor.
* The **one call at a time** is real: the second of two overlapping
  calls is refused with `409 Conflict`.  A client that fires calls in
  parallel will lose the race.

---

## 3. The root cause

There is no defect in the plugin, and there is no defect in the protocol.
The root cause of the cost is a **mismatch of two vocabularies**:

* the **server** describes its tools in the language of the protocol —
  *toolsets*, *schemas*, *annotations*;
* the **model** asks in the language of the task — *actors*, *blueprints*,
  *levels*, *materials*.

The retriever of the agent bridges the two by the description of the tool.
A tool whose description is about the protocol is invisible to a question
about the editor, and the measurement in section 2.5 is the proof: **0 of
8**, three times out of three.

The second root cause is the **size of the catalog**.  Forty-six tools of
the model cost 4944 tokens; the real catalog is larger, and the cost
grows with it.  A design that puts the catalog in the prompt spends
three quarters of the window of the operator on every request — the same
defect the skills had (`investigate/agent-skills/`, D1) and the same one
the tool retriever was built to avoid.

---

## 4. The fix

**Materialize the tools of the editor as tools of the agent, and let the
retriever that the agent already has find them.**  The four meta-tools
stay as the escape hatch, renamed and described in the language of the
editor.

### 4.1 The shape

```
toolkits/unreal-toolkit/
├── README.md
├── __init__.py
├── mcp_client.py          # the library half: the Streamable HTTP client
├── operations.py          # the library half: the calls of the editor
├── agent_unreal_toolkit.py # the adapter half: the tools of the agent
└── tests/
```

The library half imports **no framework** — it speaks HTTP and JSON-RPC
and nothing else.  The adapter is the only module that imports
LlamaIndex, the way the other toolkits of the project do it.

### 4.2 The client

The client is the part the probe already wrote, and it is small:

* `initialize` → the session id, the protocol version, the instance of
  the editor;
* `notifications/initialized` → the second round trip;
* `tools/list` → the four meta-tools;
* `tools/call` → the tools of the editor.

Four rules come from the documentation and the specification, and the
client has to hold them:

| the rule | where it comes from | what the client does |
|---|---|---|
| one call at a time | the server runs the calls on the game thread | a lock around every call; the second call waits |
| the session id | the specification | the header on every request after the handshake |
| the protocol version | the specification | the header on every request after the handshake |
| the editor can restart | the documentation | the session dies with the editor; the client re-initializes and rebuilds the catalog |

The long calls are the fifth rule: the documentation says that a client
that stops waiting after a timeout loses the call, and that the answer is
a `progressToken` in `_meta`.  The client sends one, and the timeout of
the agent for these calls is longer than the timeout of the model.

### 4.3 The tools of the agent

| the tool | what it does |
|---|---|
| `unreal_list_toolsets` | the toolsets of the editor, with their descriptions |
| `unreal_describe_toolsets` | the tools of the named toolsets, with their arguments |
| `unreal_describe_tools` | the complete schema of the named tools |
| `unreal_call_tool` | calls a tool of the editor and returns the result |

The four are **always-on** tools — the model has to be able to ask for a
tool it cannot see, the same way the skill tools are always-on
(`investigate/agent-skills/`).  Their descriptions name the editor and
what it does, because the retriever searches the descriptions: the
measurement in section 2.5 is the difference between **0 of 8** and
**2 to 4 of 8**.

The tools of the editor itself are **not** always-on.  They are built
from the catalog, at the start of the session, and they are handed to the
retriever, which hands out the eight that fit the question: **990
tokens**, against 4944 for the whole catalog.

### 4.4 The configuration

```toml
[mcp.unreal]
enabled = true
url = "http://127.0.0.1:8000/mcp"
timeout = 120
```

The section is optional, and the toolkit is off when the editor is not
running: the client fails to connect, the toolkit contributes no tools,
and the agent runs as it does now.  The URL is the one the documentation
names, and it is the one the editor writes into the `.mcp.json` of the
other clients.

### 4.5 What the design costs

| | the tokens | when |
|---|---|---|
| the four always-on tools | 551 | every request |
| the eight the retriever hands out | 990 | every request that touches the editor |
| the catalog | 4218 | once per session, in the tool result, never in the prompt |
| the handshake | 467 bytes, 2 round trips | once per session |

The fixed cost of the integration is **990 tokens** — 15% of the budget of
the prompt — and it is paid only by the requests that touch the editor.

---

## 5. Verification

The probe is the evidence, and it is read-only: it starts a mock of the
server on the loopback interface, it writes no file, and it changes no
configuration.

```console
$ .venv/bin/python investigate/unreal-mcp-interface/probe_unreal_mcp_costs.py
```

The numbers in this report are the numbers the probe prints.  The probe
proves:

1. the transport is speakable with `httpx` alone — two round trips, 467
   bytes, no new dependency;
2. the four meta-tools cost 551 tokens, the catalog costs 4944, and the
   eight the retriever hands out cost 990;
3. the retriever finds **0 of 8** of the meta-tools of the server, **2 to
   4 of 8** of the renamed ones, and **7 to 8 of 8** of the materialized
   tools of the editor;
4. the origin check refuses a foreign origin, the handshake asks for no
   credentials, and the second of two overlapping calls is refused.

**What the probe does not prove**, and what a run against a real editor
would have to prove:

* the **catalog is a model**.  The real one is larger, and the number
  that scales is the 107 tokens of one schema.  The fixed cost of the
  design grows with the catalog only through the eight the retriever
  hands out, and that number is bounded by the retriever, not by the
  catalog.
* the **mock is a model of the server**.  It was built from the
  documentation, and the parts of the protocol that the documentation
  does not spell out — the exact shape of the answer of
  `describe_toolsets`, the pagination of `tools/list` — are the parts
  that a run against a real editor has to confirm.
* the **editor was not on this machine**.  There is no Unreal Engine
  here, and the probe does not pretend otherwise.

---

## 6. What is *not* in this change, and why

* **Nothing is implemented.**  This is an investigation.  The work that
  follows it is a separate change, with its own branch and its own pull
  request, as the procedure of the project says.

* **The Unreal Assistant panel is not the way in.**  The panel runs an
  external agent as a local program and speaks the **Agent Client
  Protocol** with it.  `agent-torvalds` is not an ACP agent, and an ACP
  adapter would be a second protocol to maintain, for a path that the
  MCP server already covers.  The panel is the way in for the agents
  that the panel knows — Claude Code, Codex, Cursor, OpenCode.

* **The client config of the plugin is not reused.**  The plugin writes
  a `.mcp.json` for Claude Code, Cursor, VS Code and Gemini, and a TOML
  file for Codex.  The agent has its own configuration file, and the
  section of section 4.4 is the one that fits it.

* **The resources and the prompts of MCP are not used.**  The server
  supports resources, and the engine ships none; it does not support
  prompts at all.

* **The cooked build is not touched.**  A packaged game can host the
  server, and only the tools tagged `AIRuntimeCallable` are in it.  That
  is a different feature, for a different question.

* **The security posture is not changed.**  The server has no
  authentication, and the agent must not make it reachable: the client
  talks to the loopback interface, and the toolkit is off by default.

* **The tools of the editor are not written.**  The plugin lets the
  operator write toolsets in Python or in C++, and the agent does not
  need to: the toolsets of the editor are already there.

---

## 7. The recommendation to the operator

**The integration is worth building, and it is cheap.**  The fixed cost
is 990 tokens — 15% of the budget of the prompt — against 4944 for the
naive design, and the transport is 90 lines of `httpx` with no new
dependency.

The recommendation is the design of section 4:

1. the **tools of the editor are materialized** and handed to the
   retriever that the agent already has — the measurement says it finds
   seven and eight of the eight;
2. the **four meta-tools stay**, renamed and described in the language of
   the editor, and they are always-on — they are the way out when the
   retriever misses the tool the question needs;
3. the **toolkit is off when the editor is not running**, and the agent
   runs as it does now.

The cost to accept: one more toolkit, one more section in the
configuration file, `httpx` declared in `requirements.txt` (it is in the
lock already, through LlamaIndex), and the editor has to be running for
the tools of the editor to exist at all.

The risk to accept: the retriever is the only thing that finds the tools
of the editor, and it is a semantic search over 200 tools.  The four
meta-tools are the answer to that risk, and they are cheap — 551 tokens,
paid by every request.

The first thing to do with a real editor is to run the probe against it:
the mock is a model, and the catalog of the real editor is the number
that decides the fixed cost.
