# The state file — what the agent remembers

The agent had **no memory between the runs**. The panes of the TUI
started the way they started the last time — the *Agent Processes &
Cost* pane was hidden, and the operator pressed `Ctrl+R` again, every
time, to read what the agent was doing. A choice the operator made once
and had to make again is a choice the agent does not remember.

This document is about the state of the agent — where it lives, what it
holds, which file wins when two of them disagree, and how to see what
is in it.

It is **not** the configuration file. `~/.config/torvalds/config.toml`
is the operator's, it is read once when the agent starts, and the agent
never writes into it. The state is what the agent remembers, and it is
written while the agent runs.

---

## Table of Contents

1. [The quick start](#1-the-quick-start)
2. [The location](#2-the-location)
3. [What the file holds](#3-what-the-file-holds)
4. [Two files, and the one that wins](#4-two-files-and-the-one-that-wins)
5. [`\state` — where every value came from](#5-state--where-every-value-came-from)
6. [The panes of the TUI](#6-the-panes-of-the-tui)
7. [What happens when the file is broken](#7-what-happens-when-the-file-is-broken)
8. [The environment variables](#8-the-environment-variables)
9. [Verifying the installation](#9-verifying-the-installation)

---

## 1. The quick start

Nothing has to be done. The agent writes the state when the operator
changes something, and reads it when it starts.

```console
$ python agent-torvalds-mw.py
$ # the operator presses Ctrl+R — the processes of the agent come on the screen
$ # the operator leaves the agent
$ python agent-torvalds-mw.py
$ # the processes are on the screen
```

To see what is in the file:

```
\state
```

---

## 2. The location

The file follows the convention of the platform the agent runs on:

| | |
|---|---|
| **Linux and the BSDs** | `~/.local/state/torvalds/state.json` |
| **macOS** | `~/Library/Application Support/torvalds/state.json` |
| **Windows** | `%LOCALAPPDATA%\torvalds\state.json` |

Two environment variables move it:

| Variable | What it does |
|---|---|
| `TORVALDS_STATE_FILE` | names the global file outright |
| `XDG_STATE_HOME` | moves the folder of the state of the application |

`XDG_STATE_HOME` is honoured on **every** platform, and not only on the
ones the XDG Base Directory standard speaks for. It is an explicit
choice of the operator, and it is how the tests point the agent at a
temporary directory on any system.

### The file of the project

A project may have a file of its own, in `.torvalds/state.json` at the
root of the project. The agent **never creates it** — it is opt-in, and
the operator writes it, or asks the agent to write it on purpose.

### The file is private

The state file is created with the mode `0600`. It may hold the paths
of the projects the agent worked in, and it is the operator's business.

---

## 3. What the file holds

The file is JSON, and it is nested:

```json
{
  "schema_version": 1,
  "updated_at": "2026-12-02T10:14:07Z",
  "ui": {
    "sidebar_view": "process",
    "progress_pane": false
  }
}
```

| The key | What it holds |
|---|---|
| `schema_version` | the shape of the file — it is the anchor of the migrations to come |
| `updated_at` | the moment the file was written |
| `ui.sidebar_view` | the view of the bottom of the sidebar that is on the screen: `telemetry`, `process` or `none` |
| `ui.progress_pane` | whether the progress pane is on the screen |

The names are the ones the operator reads — `telemetry`, `process`,
`none` — and not the names of the panes in the layout. The file may be
written by hand, and it has to be readable by a human.

A key the agent does not know is **ignored**. A file of a newer shape is
read by the keys it carries.

---

## 4. Two files, and the one that wins

There are two files, and the **file of the project wins**:

| | The global file | The file of the project |
|---|---|---|
| **Where it is** | `~/.local/state/torvalds/state.json` | `<project>/.torvalds/state.json` |
| **Who creates it** | the agent | the operator |
| **Who writes into it** | the agent | the agent, once it is there |

The two are merged **key by key**. A project that carries one key does
not lose the others:

```
the global file carries   ui.sidebar_view = process
the file of the project   ui.progress_pane = false

the result                ui.sidebar_view = process   (the global file)
                          ui.progress_pane = false   (the project file)
```

A key the file of the project carries as `null` is **unset**: it falls
back to the built-in default, and not to the global file. `null` means
*unset*, and the agent does not know the defaults of the panes — the
TUI does.

### The value that was inherited is not copied

When the operator changes the progress pane in a project, the file of
the project gets **only** that key:

```
the project file after the change    {"ui": {"progress_pane": true}}
```

The value the project inherited from the global file — `ui.sidebar_view`
— is **not** copied into it. The moment it was copied there, it would
have shadowed the global file, and a change of the global file would
have stopped reaching the project — for a value nobody had changed.

---

## 5. `\state` — where every value came from

Two files and a default are three layers, and a layer without
provenance is a mystery box. When a pane is not the way the operator
expected, the only useful question is *"which file won?"* — and it has
to have an answer.

```
\state
```

In the TUI the command is rendered into the document pane:

```
## The state of the agent

| key | value | it came from |
|---|---|---|
| `ui.progress_pane` | `false` | the project file |
| `ui.sidebar_view` | `process` | the global file |

### The files

- the global file: `~/.local/state/torvalds/state.json` — it is there
- the file of the project: `<project>/.torvalds/state.json` — it is there
- the file that is written: `<project>/.torvalds/state.json`
```

The last line matters: it is where a change of a pane goes.

One key in detail:

```
\state ui.sidebar_view
```

### `\state forget` — the agent forgets

A remembered value stays remembered until it is removed. The agent is
the one that writes the file, so the agent is the one that forgets:

```
\state forget ui.sidebar_view
\state forget all
```

A forgotten key is removed from **every file that carries it** — the
operator asks the agent to stop remembering a thing, and the agent
stops, whichever file remembered it. When only one file carried it,
the layer below shows through again: a project that forgets
`ui.sidebar_view` falls back to the global file, and a global file
that forgets it falls back to the default.

The **panes follow the state**: the effective state is applied to the
panes again, so the operator sees the result at once, and the next
start agrees with it.

```
## The state of the agent

`ui.sidebar_view` is forgotten.  It was in the project file, and it is
not remembered any more.
```

`\state forget` on its own asks what to forget — a word that empties
every file of the operator is not typed by accident, and it is not
typed without saying `all`.

The keys that describe the file — `schema_version` and `updated_at` —
are not values of the state, and they are never forgotten.

The command **reads** the state, and it **forgets** it. It does not
change a pane: the panes are changed with their keys — `Ctrl+R` and
`Ctrl+T` — and the change is on the screen at once.

---

## 6. The panes of the TUI

The panes of the TUI are remembered between the runs. The bottom of the
sidebar has three states, and the progress pane is on the screen or it
is not:

| | |
|---|---|
| `Ctrl+T` | the *Agent Telemetry & State* pane — `ui.sidebar_view = telemetry` |
| `Ctrl+R` | the *Agent Processes & Cost* pane — `ui.sidebar_view = process` |
| `Ctrl+P` | the *Workflow & Tool Progress* pane — `ui.progress_pane` |

Both views of the bottom of the sidebar share the place: only one of
them is on the screen at a time.

The keys are in the `[hotkeys]` section of the configuration file, like
every other key of the TUI — see [The hot-keys of the TUI](tui/hotkeys.md).

---

## 7. What happens when the file is broken

**Nothing stops.** A missing file is not an error — it is the normal
state of a fresh installation. A broken file is a **warning**, and the
agent boots with the defaults.

| Problem | What happens |
|---|---|
| The file is absent | The defaults are used. Nothing is printed but the announcement. |
| The file is not valid JSON | A warning. The defaults are used, and the file is **not** rewritten. |
| A key the agent does not know | The key is ignored. |
| A value that cannot be used — a view that does not exist | A warning. The default stands, and the operator is told. |
| A value of the wrong type | A warning. The default stands. |

A typo must be **visible**. A value the agent silently ignores is a
value the operator believes in and that does nothing.

The problems are shown by `\state`, and they are reported **once** — not
again every time a value is resolved.

---

## 8. The environment variables

| Variable | What it does |
|---|---|
| `TORVALDS_STATE_FILE` | names the global state file outright |
| `XDG_STATE_HOME` | moves the folder of the state of the application |

---

## 9. Verifying the installation

```bash
# The unit tests.
.venv/bin/python -m pytest tests/test_state.py tests/test_state_view.py -v

# The CI gate — a new failure breaks the build, a known one does not.
.venv/bin/python scripts/ci_test_gate.py
```

The module is `components/state.py`, and the rendering of the effective
state is `components/state_view.py`.
