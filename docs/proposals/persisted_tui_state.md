# Proposal: the state of the TUI — `~/.local/state/torvalds/state.json`

## 1. The problem

The operator hides the panes of the sidebar with `Ctrl+T`, `Ctrl+P` and
`Ctrl+R`. The panes come back on the next start **in the state the
project shipped them in**: the processes are hidden again, whatever the
operator was reading when the agent was closed.

That is not a small thing. The *Agent Processes & Cost* pane was added
on 2026-11-19, and the operator asked for it because the tree of the
agent is worth watching while a long command runs. The pane is opened
with a key, it is read for a while, and then the agent is closed — and
the next start hides it again. The operator presses `Ctrl+R` at the
start of every session, and the key that was meant to be a shortcut
became a ritual.

The state of the panes is the one piece of the interface of the TUI
that is **not** remembered. Everything else the operator sets is: the
chords live in `~/.config/torvalds/config.toml`, and the file is read
when the agent starts.

There is no place to put it today. The configuration file is the
operator's — the agent reads it, and the operator writes it — and a
*session* is not a configuration: it is what the last run left behind.
The state belongs in the file the XDG standard calls **state**, and it
belongs in a file of its own.

## 2. The goal

A state file that:

* is written by the agent when the operator changes the panes, and read
  by it when the agent starts;
* survives the runs, and is **per machine** — the panes of the TUI are
  a property of the screen and not of the repository;
* can be **overridden by a project**, so that a repository that wants
  its own layout of the sidebar says so, in a file it owns;
* is written **atomically**, and a broken file is a warning and not a
  failed boot — the rule the whole configuration already keeps;
* is **never** written by the agent into the configuration file of the
  operator.

## 3. What the code does today

Three findings shape the design, and they come out of the source.

### 3.1 The state is one set

The panes of the TUI live in one place — `TuiState.hidden_panes`
(`components/tui/state_bridge.py`):

```python
self.hidden_panes: Set[str] = {"process_pane"}
```

Three methods write it, and they are the three keys of the operator:

| the key | the method | the pane |
|---|---|---|
| `Ctrl+T` | `toggle_sidebar_view("telemetry_pane")` | *Agent Telemetry & State* |
| `Ctrl+R` | `toggle_sidebar_view("process_pane")` | *Agent Processes & Cost* |
| `Ctrl+P` | `toggle_pane("progress_pane")` | *Workflow & Tool Progress* |

The names of the panes are already a shared vocabulary:
`SIDEBAR_PANES` in `components/tui/layout_manager.py`, and
`SIDEBAR_VIEWS` in `components/tui/state_bridge.py`.

### 3.2 The two views of the bottom are exclusive — and both can be hidden

The docstring of `toggle_sidebar_view()` says that the telemetry and the
processes "share the place, and only one of them is on the screen at a
time". The **implementation** is more careful than the docstring, and
the tests pin it: hiding a view that is on the screen adds it to the
hidden panes **without** giving the place back to its sibling, so
**both** of them can be hidden at once. `tests/test_tui_hidden_panes.py`
holds the case down — "one of them, or the other ones, or *all of
them*" — because a Rich partition whose children are all invisible is
drawn as *itself*, and the layout then draws itself for ever.

The state of the bottom of the sidebar therefore has **three** values,
not two:

| the operator | the hidden panes |
|---|---|
| the telemetry is on the screen | `{"process_pane"}` |
| the processes are on the screen | `{"telemetry_pane"}` |
| neither of them is on the screen | `{"telemetry_pane", "process_pane"}` |

The progress pane is independent of them: it is on the screen, or it is
not. Six states in all.

### 3.3 The configuration file is the operator's, and the agent does not write it

`components/config.py` reads `~/.config/torvalds/config.toml` when the
module is imported, and it **never** writes it on its own: the only
writer is the `\config <setting> <value>` command, and it edits the
file — the comments and the order of the operator survive.

That is exactly the boundary a *state* file must not cross. The panes
of the last session are not a setting of the operator, and they change
while the agent runs.

## 4. The model

Three files, three owners.

| the file | the owner | the format | who writes it |
|---|---|---|---|
| `~/.config/torvalds/config.toml` | the operator | TOML | only `\config` |
| `~/.local/state/torvalds/state.json` | the agent | JSON | the agent |
| `<project>/.torvalds/state.json` | the operator | JSON | the agent, **and only when the file is already there** |

**The folder of the project is not a new idea.** `.torvalds/` is
already the folder the agent keeps under the root of a project —
`AGENT_PROJECT_DIRNAME` in `project_manager/skills_dir.py` — and it is
already kept out of git (`.gitignore`: `/.torvalds/`). The state file
of a project lives beside the skills of the project, in the folder the
operator already knows.

**The file of the project is opt-in.** The operator creates it — by
hand, or with a copy of the file below — and the agent takes it over
from there. The agent **never creates it**: a file that the agent
writes into a repository on its own is a file that appears in a working
tree nobody asked for, and a repository that wants the file of the
project has the file of the project.

**The format is JSON, and it is not a compromise.** The configuration
file is TOML because a human writes it and a comment in it is worth
something. The state file is written by the agent, on every change, and
read by the agent: `json` is in the standard library, and it round-trips
without a dependency. The two files answer to two different masters.

**The order of things** is the order the rest of the project keeps —
the more specific wins, and the file of the operator is above the file
of the agent:

```
<project>/.torvalds/state.json     the project overrides the keys it carries
~/.local/state/torvalds/state.json  the state of the last run
the built-in default               the processes are hidden, the rest is on
```

The override is **per key**, not per file: the keys the project file
does not carry fall back to the global file. With the two keys of
today that is "the project file is used instead of the global one" —
and it stays true when the third key arrives.

**Where the agent writes** is the file that wins the override:

| the file of the project | the file that is written |
|---|---|
| is there | `<project>/.torvalds/state.json` |
| is not there | `~/.local/state/torvalds/state.json` |

The file that wins has to be the file that is kept current. Otherwise
the operator hides a pane inside a project, the change is written into
the global file, the file of the project shadows it, and the change is
lost in the shadow of a file the operator cannot see.

## 5. The file

```json
{
  "schema_version": 1,
  "updated_at": "2026-01-14T09:12:44Z",
  "ui": {
    "sidebar_view": "process",
    "progress_pane": true
  }
}
```

| the key | the values | the meaning |
|---|---|---|
| `sidebar_view` | `"telemetry"`, `"process"`, `"none"` | which view of the bottom of the sidebar is on the screen |
| `progress_pane` | `true`, `false` | whether the progress pane is on the screen |

Beside them, two keys describe the file and not the state:
`schema_version`, the version of the shape of the file, and
`updated_at`, the moment it was written.

The names are the ones the operator reads on the screen, and not the
names of the layout: a file that says `"process_pane"` is a file that
speaks about the implementation, and a file that says `"process"` is a
file that speaks about the panes. The file of a project may be written
by hand, and it has to be readable by a human.

**`"none"` is a value and not a mistake.** It is the state in which the
operator hid both views of the bottom of the sidebar, and it is the
state the layout has to survive.

**`updated_at`** is written by the agent and read by nobody. It is
there for the operator — `ls -l` answers it, and a file that is older
than the session is a file of a run that is over. It is a property of
the file and not of the panes, and it sits beside `schema_version`
rather than inside the `ui` table.

**A hand-written file of a project needs one key.** The file below is
complete and valid, and the agent keeps it up to date:

```json
{
  "schema_version": 1,
  "ui": {
    "sidebar_view": "process"
  }
}
```

## 6. The module

`components/state.py` — new. It is a **store**, and it knows nothing
about the TUI: the pane names live in `components/tui/`, and the
layering of the project (`components.tui` → `components`) is not
crossed.

```
default_state_dir(environ)     $XDG_STATE_HOME/torvalds, else ~/.local/state/torvalds
default_state_path(environ)     <dir>/state.json
project_state_path(root)        <root>/.torvalds/state.json

class State:
    __init__(path=None, project_root=None, environ=None)
    .data       the global file merged with the project file
    .problems   the problems found — never fatal
    .sources    where every key came from
    .get(key, default=None)
    .set(key, value)
    .save()     the problem, when there was one
```

The rules it keeps — every one of them a rule the configuration file
already keeps:

1. **A file that is not there is not an error.** It is the normal state
   of a fresh installation.
2. **A file that cannot be read is a warning.** The defaults are used,
   and the file is **not** rewritten — the operator's file is left as it
   is, broken or not.
3. **A key the agent does not know is ignored.** An older agent reads a
   file of a newer one without failing.
4. **The write is atomic.** The file is written beside the old one and
   moved over it, and the mode is `0600` — the same way
   `Config._write_text()` does it.
5. **The write is a merge.** The file is read again right before it is
   written, and only the keys of the agent are patched: a second agent
   that runs at the same time does not lose its keys.
6. **Only the keys that changed are written.** A value that was
   inherited from the global file is **not** copied into the file of the
   project: the moment it is copied there, it shadows the global file,
   and a change of the global file stops reaching the project.
7. **The file of the project is never created.** It is written when it
   is there, and it is left alone when it is not.
8. **A write that fails is a warning.** The TUI keeps running, and the
   operator is told.

## 7. The wiring

### 7.1 The TUI

Two methods on `TuiState` (`components/tui/state_bridge.py`):

| the method | what it does |
|---|---|
| `restore_panes(state)` | applies the panes of the state, and returns the problems |
| `pane_state()` | the semantic state of the panes — what is written to the file |

They are **inverses** of each other, and a test holds them to it.

`TuiApp` gains one argument — `state_store: Optional[State] = None` —
and `None` means **no persistence at all**. That is what keeps the
tests of the TUI from ever touching a file of the operator: the tests
build a `TuiApp` with no store, and nothing is written anywhere.

The two methods that change the panes — `_toggle_sidebar_view()` and
`_toggle_pane()` — write the state after the change. The write is
**synchronous** and it is **not debounced**: a pane is toggled by a
deliberate key press, not by a frame, and one write per press costs
nothing. A failure is caught, logged, and shown as a notification — the
TUI never dies because a file could not be written.

**Only the key that changed is written.** The two toggles take the
state of the panes before the change and after it, and the difference
is what is written. A value that was inherited from the global file is
never copied into the file of the project: the moment it is copied
there, it shadows the global file, and a change of the global file
stops reaching the project.

**The panes are restored before the first toggle.** A toggle writes the
state that is on the screen, and the state on the screen is the one
that was restored — a TUI that was not restored writes the default
over the file of the operator.

### 7.2 The orchestrator

`agent-torvalds-mw.py` — two lines and one argument:

* the store is built from the environment and from `project_root`,
  which is resolved early (the path the agent works in);
* the panes are restored right after `TuiState()` is built, and the
  problems the state carried are reported at the start of the session
  with the other notices;
* the store is handed to the `TuiApp`.

**The classic console is not in this change.** `agent-torvalds.py` has
no panes, no layout and no sidebar, and there is nothing for it to
remember. The state file is written by the TUI, and the TUI is the only
thing that writes it.

### 7.3 The isolation

`TORVALDS_STATE_FILE` names the global file, and `XDG_STATE_HOME` names
the directory it lives in. They are what the tests point at a temporary
directory, and they are what an operator uses to keep two installations
apart.

### 7.4 The command

`\state` — the effective state, the files it came from, and **which
file every key came from**. It is the mirror of `\config`, and it
answers the same question: *why is the pane the way it is?*

It is registered in `components/command_registry.py` with the flag of
the TUI, and it is rendered in the document pane like every other
command of the TUI.

## 8. The tests

`tests/test_state.py` — new.

| | |
|---|---|
| **the location** | `XDG_STATE_HOME` is honoured, `TORVALDS_STATE_FILE` is honoured, the default is `~/.local/state/torvalds/state.json` |
| **the override** | the project file wins per key, the global file fills the gaps, and the project file alone is enough |
| **the write** | it is atomic, the mode is `0600`, the merge keeps the keys of somebody else, and the file round-trips |
| **the file of the project** | it is written when it is there, and it is **not created** when it is not; only the keys that changed are written, and an inherited value is never copied into it |
| **the degradation** | a broken JSON is a problem and not a crash, and the file is **not** rewritten; an unknown key is ignored; an unknown `sidebar_view` is refused and the default stands |
| **the TUI** | every one of the six states round-trips; `restore_panes` and `pane_state` are inverses; a `TuiApp` **with** a store writes the file on a toggle; a `TuiApp` **without** one writes nothing |
| **git** | the file of a project stays out of git — the pattern `tests/test_project_skills_dir.py` already uses |

The gate of the project is `python scripts/ci_test_gate.py`. The
`testpaths` of `pytest.ini` already carry `tests`, and the new file is
picked up by them.

## 9. The plan

* **Phase 1 — the store.** `components/state.py` and its tests. The
  location, the override, the merge, the atomic write, the
  degradation. Nothing of the TUI is touched. **— done.**
* **Phase 2 — the wiring.** The two methods of `TuiState`, the argument
  of `TuiApp`, the two call sites of the orchestrator, and the tests of
  the six states. **— done.**
* **Phase 3 — the command and the documentation.** `\state`,
  `docs/configuration.md`, `docs/tui/hotkeys.md`, the changelog.
  **— done.**
* **Phase 4 — the agent forgets on command.** The verb the state file
  is missing, the store, the command, the tests, the documentation.
  **— done.**

### 9.1 What Phase 3 added

* **The command `\state`** — `components/state_view.py`. The effective
  state, the file every key came from, the files themselves, and the
  file that is going to be written. One key in detail with
  `\state <key>`.

  The command **reads**. The panes are changed with their keys, and the
  change is on the screen at once; a second way to do the same thing
  is a second way to be wrong. It belongs to the TUI — the classic
  console has no panes, and it has nothing to remember.

* **The documentation** — `docs/state.md` is the document of the state
  file, and `docs/configuration.md` gained a section that says why the
  state is not in the configuration file. `docs/tui/hotkeys.md` says
  that the panes are remembered, and where to see which file won.

* **The short name of a source** — `Source.short()` in the store. The
  table of the command has a column for the names of the files, and a
  column that says where every key came from; the second one says it
  in one word.

* **The name of the global file** — `state.json`, beside the other
  state the XDG standard keeps there. The question stays open for the
  day the state grows past the TUI.

## 10. What is **not** in this change

* **No configuration setting.** `config.toml` does not learn a
  `[ui]` section. The state file already carries the panes, and a
  third layer — state, then configuration, then the default — creates a
  trap: a remembered value shadows a configured one, and the operator
  changes the configuration and nothing happens. It may come later, and
  it will come with the answer to that trap.
* **No scroll position, and no focus.** The scroll of a pane is
  written on every frame, and the focus follows every key. Neither is
  a state the operator sets; they are a position in a stream.
* **No state for the classic console.** It has no panes.
* **No dependency.** `json` is in the standard library, and the
  configuration file is read with `tomllib`, which is in the standard
  library since 3.11.

## 11. The decisions of the operator

* **The file of the project is opt-in.** The agent writes into it when
  it is there, and it never creates it. The operator creates it.
* **The feature is the TUI alone.** The classic console has no panes,
  and it has nothing to remember.
* **The state is global.** The panes are a property of the screen and
  not of the repository; the file of the project is the way a
  repository has a say in it.

## 12. The questions that were open

Both of them are closed now, and the answers are in the code.

1. **The name of the global file — `state.json`.**  It sits beside the
   other state the XDG standard keeps there, and it carries the panes
   of the last run.  The alternative — `tui.json`, for the day the
   state grows past the TUI — is still the right answer *then*: the
   chat session of the last run and the panes of the last run do not
   belong in the same file forever.  It is not needed today, and the
   file may be renamed when it is: the name is one constant
   (`STATE_FILENAME`).

2. **The branch — `feature/persisted-tui-state`.**  The work happens
   on a branch of its own, and the branch it starts from is
   **`feature/process-monitoring`**, and not `master`: the pane whose
   state is remembered — *Agent Processes & Cost* — and the key that
   shows it (`Ctrl+R`) are on that branch, and `master` carries
   neither.  A branch that starts from `master` would put the state of
   a pane that does not exist there.

## 13. Phase 4 — the agent forgets on command

### 13.1 The problem

The state file has two verbs, and one of them is missing.

| the verb | who uses it | today |
|---|---|---|
| **set** | the keys of the operator | `Ctrl+T`, `Ctrl+P`, `Ctrl+R` |
| **read** | the operator | `\state`, `\state <key>` |
| **forget** | the operator | **nothing** |

A remembered value stays remembered until the operator edits the JSON
by hand.  Two situations leave the operator stuck:

1. A project file carries `ui.sidebar_view`, and the operator wants
   the project to stop overriding the global file.
2. The global file carries a value that is not wanted any more — a
   layout that was right last month, a file that was written by hand
   and turned out to be wrong.

In both cases the only way out today is to find the file, open it in
an editor, and remove a line of JSON — while the agent is running and
holding its own copy of the file in memory.  A file the agent writes
every time a pane changes is a file the operator cannot edit by hand:
the next key press puts the value back.

**A file the agent writes is a file the operator must be able to
empty.**  The agent is the writer, so the agent is the one that
forgets.

### 13.2 The shape

```
\state                      the effective state, the files, the problems
\state <key>                one key in detail
\state forget <key>         the key is forgotten
\state forget all           every key is forgotten
```

**A forgotten key is removed from every file that carries it.**  The
operator asks the agent to stop remembering a thing, and the agent
stops — whichever file remembered it.  When only one file carried it,
the layer below shows through again: a project that forgets
`ui.sidebar_view` falls back to the global file, and a global file
that forgets it falls back to the default.

**The keys that describe the file are not keys of the state.**
`schema_version` and `updated_at` stay: they say what the file is,
and not what it remembers.

**The panes follow the state.**  A forget is applied to the screen at
once: the effective state is applied to the panes again, so the
operator sees the result, and the next start agrees with it.  The
screen is what the files say — always.

**The write is the write of the panes**: the same atomic write, the
same `0600`, the same rule that the file of the project is never
created.  A forget never creates a file: it removes a key from a file
that is already there.

**`forget` alone asks what to forget.**  A word that empties every
file of the operator is not typed by accident, and it is not typed
without saying `all`.

### 13.3 The rules the store keeps

9. **A forgotten key is removed from every file that carries it.**
10. **The keys that describe the file survive.**  `schema_version`
    and `updated_at` are not values of the state.
11. **A forget never creates a file.**  The file of the project is
    written when it is there, and it is left alone when it is not.
12. **A forget that fails is a warning**, and the agent goes on.

### 13.4 What Phase 4 added

* **The verb of the store** — `forget(key)` and `forget_all()` in
  `components/state.py`.  A forgotten key is removed from every file
  that carries it, and the keys that describe the file survive.

* **The write of a removal** — `save()` writes the removals into the
  files that carried them, and the changes into the file that is in
  force.  A file is written at most once, even when it carries a
  change and a removal at the same time.

* **The command** — `\state forget <key>` and `\state forget all`.
  `parse_state_command()` tells the two verbs apart, and
  `render_forgotten_markdown()` renders the answer: the key that was
  forgotten, the file it came from, and the state as it is now.

* **The panes follow the state** — `restore_panes()` applies the file
  on top of the **default**, and not on top of the panes that are on
  the screen.  It is called twice: when the agent starts, and when the
  agent forgets.  The second call has to go back to where the first
  one started.

* **The tests** — `tests/test_state.py` (the verb of the store, the
  metadata that survives, the file that is not created, a write that
  cannot happen), `tests/test_state_view.py` (the parse, the answer),
  and `tests/test_tui_state_persistence.py` (the command in the TUI,
  and the panes that follow the state).

### 13.5 What is **not** in this change

* **No confirmation dialog.**  The command is typed by hand, and what
  it loses is a remembered layout — two key presses away.  The word
  `all` is the confirmation.
* **No new key.**  The state carries the panes, and it keeps carrying
  the panes.  The session of the last run is in the database already,
  and the picker of the sessions is a thing the operator asked for.
* **No change to the configuration file.**  It stays the operator's.
