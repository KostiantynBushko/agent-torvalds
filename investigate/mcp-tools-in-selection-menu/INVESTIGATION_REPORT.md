# Investigation Report: Why does the MCP server appear in the startup tool selection menu?

The operator asked, in the scope of the work on the MCP toolkit:

> *check current configuration on the MCP server, and tell me why [12] MCP
> (gmail) (30 tools) appears in tool selection menu on agent start-up, the
> agent must accept all MCP server available in ~/.config/torvalds/mcp.toml
> silently without needing to select this tool*

The question behind the question is the one this report answers: **the
servers of the operator are not a choice the menu offers — so why did the
menu offer them, and what does it cost the operator to have to pick one?**

**Probe:** [`probe_mcp_menu.py`](probe_mcp_menu.py) — read-only, prints the
servers of the file, the tools they offer, and the categories the menu
shows.

---

## 1. The question

The startup tool selection menu (`--select`, and `\tools` / `\tool-select`
in the TUI) asks the operator which **toolkits** to load.  The menu
groups the tools of the inventory by the category they carry, and every
group is a numbered entry the operator can pick.

The MCP servers are configured in a file of their own:

```
~/.config/torvalds/mcp.toml
```

The operator writes the servers there, and the agent talks to them.  The
question is whether the servers belong in the menu as well.

## 2. The measurement

The probe prints the state of the machine of the operator:

```
the file of the servers: ~/.config/torvalds/mcp.toml

1. THE SERVERS OF THE OPERATOR
  gmail        transport=stdio  enabled=True

2. THE TOOLS OF THE SERVERS
the servers offer 30 tools in total
  the first one: mcp__gmail__create_draft
  its category  : MCP (gmail)
  every one of them is a tool of a server: True

3. WHAT THE MENU SHOWS
the inventory of the agent holds 186 tools
  the tools of the MCP servers  : 30
  the tools of the other toolkits: 156

the categories of the menu, as the operator sees them:
  [1] Mathematics (14 tools)
  ...
  [12] System (7 tools)

the menu carries a category of the MCP servers: False
```

The numbers that matter:

| What | How many |
|---|---|
| The tools of the servers | 30 |
| The tools of the other toolkits | 156 |
| The categories of the menu, before the fix | 13 (one of them the servers) |
| The categories of the menu, after the fix | 12 |

Before the fix, the menu of the operator carried a thirteenth entry:

```
  [12] MCP (gmail) (30 tools)
      Actions: the
```

The `Actions: the` line is the second half of the defect, and it is
worth naming: the summary of a category is built from the verbs of the
tools, and the verbs of the tools of a server are the verbs of the
**protocol** — `tools/list`, `tools/call` — not the verbs of the task.
The summary of the category therefore said nothing at all.

## 3. The root cause

The category of the tools of a server is written by the toolkit itself,
in `toolkits/mcp-toolkit/materialize.py`:

```python
category = f"MCP ({server.name})"
```

The selection module groups the inventory by that tag
(`agent_tool_selection.group_tools_by_category`), and every group becomes
an entry of the menu.  The chain is short and each link is correct on its
own:

1. the toolkit stamps the category on the tools of a server — correct,
   the tools of a server are a group of their own;
2. the selection module groups by the tag — correct, that is what it
   does;
3. the menu renders every group as a pickable entry — **this is the
   defect**.

The defect is in step 3, and it is a defect of the *question*, not of the
code.  The menu asks **which toolkits to load**.  The servers of the
operator are not a toolkit choice: the operator has already made it by
writing the file of the servers.  The file says which servers to talk
to; the menu asks a different question, and it asked the same question
twice.

The cost of the second question was not the keystroke.  It was that the
answer decided whether the agent could reach the mailbox at all: an
operator who picked the twelve other categories and left the thirteenth
alone got an agent with no Gmail tools, and nothing on the screen said
that the tools were there and had been left out.

## 4. The fix

The tools of the servers are taken out of the menu and put back into the
selection whatever the operator picks.

The rule lives in the toolkit that owns it, and the selection module asks
the toolkit — `toolkits/mcp-toolkit/agent_mcp_toolkit.py`:

```python
def is_mcp_tool(tool: FunctionTool) -> bool:
    return tool.metadata.name.startswith(TOOL_NAME_PREFIX)
```

The prefix is the one the toolkit already gives every tool of a server
(`mcp__<server>__<tool>`), and it is now a named constant of the
package (`materialize.TOOL_NAME_PREFIX`) rather than a literal in two
places.

The selection module splits the inventory with it
(`agent_tool_selection.split_mcp_tools`), and every path that offers a
choice uses the split:

| The path | What it does with the servers |
|---|---|
| `select_tools_interactively()` — the `--select` menu | out of the menu, back into the selection |
| `select_tools_by_category()` — the programmatic selection | out of the whitelist, back into the result |
| `select_tools_interactive_tui()` — the `\tools` menu of the TUI | out of the menu, back into the selection |
| `_handle_tool_select_command()` — the `\tool-select` of the TUI | out of the menu, back into the selection |
| `_render_tool_selection_menu()` — the menu of the TUI | out of the menu |

A toolkit that is not installed has no tools at all, and the answer is
then "no" for every tool — the split is a no-op, and the menu is what it
was.

## 5. Verification

The probe of section 2, run after the fix, prints:

```
the menu carries a category of the MCP servers: False
```

and the menu of the operator is the twelve categories of the other
toolkits.

The tests of `tests/test_mcp_tool_selection.py` are **hermetic**: they
point the file of the servers at a mock server of the toolkit, so they
never read the file of the operator and never reach a server that is not
there for the purpose.  They check that

* the rendered menu of the console does not name the servers;
* the rendered menu of the TUI does not name the servers;
* the selection of the console carries the tools of the servers;
* the selection of the TUI carries the tools of the servers;
* the programmatic selection carries the tools of the servers, with and
  without a whitelist.

The tests were checked against the defect: with the servers put back
into the menu, the two tests of the menu fail.

The suite of the project reports the same failures before and after the
change — 39 failures, all of them pre-existing and none of them in the
files the change touches.

## 6. What is *not* in this change, and why

- **The tools of the servers are not always on.**  A server in
  tool-search mode keeps its meta-tools always on, because the model has
  to be able to ask for a tool it cannot see.  The tools of an ordinary
  server are found by the retriever, seven to eight times out of eight,
  and putting the whole catalog in the prompt would cost it on every
  request.  The change is about the **menu**, not about the prompt.

- **The file of the servers is not changed.**  The servers are still
  chosen by writing `~/.config/torvalds/mcp.toml`, and a server that is
  not running is still a warning and not a failed boot.

- **The menu of the other toolkits is not changed.**  The categories, the
  numbers, the order and the summary of every other category are what
  they were.

## 7. The recommendation to the operator

The servers of the operator are now accepted silently: the menu shows the
categories of the toolkits, and the tools of the servers are with the
agent whatever the operator picks.  The summary of the selection names
the servers that came along, so the operator can see that the mailbox is
reachable without having to pick it.

Nothing is asked of the operator, and nothing is taken away.
