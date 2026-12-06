# Proposal: an Unreal toolkit for the agent

**Status:** proposed.  Nothing is implemented; the evidence is in
[`INVESTIGATION_REPORT.md`](INVESTIGATION_REPORT.md) and the probe
[`probe_unreal_mcp_costs.py`](probe_unreal_mcp_costs.py).

## What is proposed

A new toolkit, `toolkits/unreal-toolkit/`, that lets the agent drive the
Unreal Engine Editor through the **Unreal MCP** server of Epic Games — the
server that the plugin embeds in the editor process and that listens on
`http://127.0.0.1:8000/mcp`.

The toolkit has the two halves every toolkit of this project has:

* the **library half** — `mcp_client.py` and `operations.py`: a minimal
  client of the Streamable HTTP transport of the Model Context Protocol,
  written with `httpx`, and the calls of the editor.  It imports no
  framework;
* the **adapter half** — `agent_unreal_toolkit.py`: the tools the agent
  calls.

## Why

The editor is a tool the agent cannot reach today, and the plugin of Epic
Games is the door.  The measurement says the door is cheap:

| | the tokens | when |
|---|---|---|
| the four always-on tools | 551 | every request |
| the eight the retriever hands out | 990 | every request that touches the editor |
| the catalog of the editor | 4218 | once per session, never in the prompt |

The naive design — every tool of the editor in the prompt — costs 4944
tokens on every request, three quarters of the window of the operator.

## The shape of the work

1. the client: the handshake, the session, the protocol version header,
   the lock that keeps the calls one at a time, the re-initialization
   after a restart of the editor;
2. the catalog: one `describe_toolsets` call at the start of the session,
   and the tools of the editor built out of it;
3. the four always-on tools, named after the editor and described in the
   language of the editor;
4. the configuration: `[mcp.unreal]` in the file of the operator, off by
   default;
5. the registration: the adapter behind a guard, the way the other
   toolkits are registered, and the tests in the place the test
   configuration collects them.

## What it does not do

* it does not write toolsets for the editor — the plugin does that, in
  Python or in C++;
* it does not speak the Agent Client Protocol — the Unreal Assistant
  panel is the way in for the agents the panel knows, and this agent is
  not one of them;
* it does not expose the server beyond the loopback interface — the
  server has no authentication, and that is not the agent's to change.

## The branch

The work goes on its own branch, off `master`, and it reaches `master`
through a pull request.  The branch is created with the approval of the
operator, and the name is part of that question.
