# The panes of the TUI are remembered — the state of the agent is a file

**The operator asked on 2026-12-02** for the panes of the TUI to be
remembered between the runs:

> *the next step is to create a new TUI view like "Agent Telemetry &
> State" for process info representation, this new window will be
> hiden by default and will be present only by hitting specifiec
> hotkey combination*

The pane was hidden by default, and it stayed hidden — on the next
start, on the next day, on the next machine. The operator had to press
`Ctrl+R` again, every time, to read what the agent was doing. A choice
the operator made once and had to make again is a choice the agent does
not remember.

This report is the evidence: what was measured, what was built, and
what the tests hold together.

---

## What was measured

The probe — `investigate/tui-persisted-state/probe_persisted_state.py` —
drives the **real** application: the real `TuiApp`, the real hot-keys,
the real store. It writes into a temporary directory of its own, so the
files of the operator are never touched.

### A session, and the next one

```
THE FIRST SESSION
  the session opens with      : telemetry (the progress pane is on)
  after Ctrl+R                : process (the progress pane is on)
  the global file carries     : {"sidebar_view": "process"}
  after the progress pane     : process (the progress pane is hidden)
  the global file carries     : {"progress_pane": false, "sidebar_view": "process"}

THE NEXT START
  the session opens with      : process (the progress pane is hidden)
  the processes are on screen  : True
```

The pane the operator opened is on the screen the next time, without a
key pressed.

### The six states, through the file and back

The bottom of the sidebar has three states — the telemetry, the
processes, or neither of them — and the progress pane is on the screen
or it is not. Six states in all, and every one of them comes back as
it was:

| the panes that are hidden | the file carries | and back it is |
| :--- | :--- | :--- |
| `process_pane` | `{"progress_pane": true, "sidebar_view": "telemetry"}` | the same |
| `telemetry_pane` | `{"progress_pane": true, "sidebar_view": "process"}` | the same |
| `telemetry_pane`, `process_pane` | `{"progress_pane": true, "sidebar_view": "none"}` | the same |
| `process_pane`, `progress_pane` | `{"progress_pane": false, "sidebar_view": "telemetry"}` | the same |
| `telemetry_pane`, `progress_pane` | `{"progress_pane": false, "sidebar_view": "process"}` | the same |
| `telemetry_pane`, `process_pane`, `progress_pane` | `{"progress_pane": false, "sidebar_view": "none"}` | the same |

The names in the file are the ones the operator reads — `telemetry`,
`process`, `none` — and not the names of the panes in the layout. The
file may be written by hand, and it has to be readable by a human.

### A project of its own

```
A PROJECT OF ITS OWN
  the project asks for        : telemetry
  the session opens with      : telemetry (the progress pane is hidden)
  the global file says        : {"progress_pane": false, "sidebar_view": "process"}
  after the progress pane     : telemetry (the progress pane is on)
  the project file carries    : {"progress_pane": true, "sidebar_view": "telemetry"}
  the global file carries     : {"progress_pane": false, "sidebar_view": "process"}
  the inherited value was not copied into the file of the project
```

The file of the project wins over the global one, and the global file
is left alone. The last line is the rule that matters: the value the
project **inherited** (`sidebar_view: "process"`, from the global file)
was **not** copied into the file of the project when the operator
changed the progress pane. The moment it was copied there, it would
have shadowed the global file, and a change of the global file would
have stopped reaching the project — for a value nobody had changed.

### A value that cannot be used

```
A VALUE THAT CANNOT BE USED
  the file carries            : {"sidebar_view": "the-view-that-is-not-there"}
  the session opens with      : telemetry (the progress pane is on)
  the operator is told        : ["the state asks for the view
                                  'the-view-that-is-not-there' — it is not one of
                                  telemetry, process, none — the default stands"]
```

A file written by hand can carry a value the panes do not know. The
default stands, the TUI starts, and the operator is told what was
refused and why.

## What was built

### The store — `components/state.py`

The state of the agent is a **file of its own**. The configuration file
is the operator's, and the state of the agent is not a setting of the
agent: it is what the agent remembers.

- **Two files.** The global one lives in
  `~/.local/state/torvalds/state.json`, and the file of the project
  lives in `<project>/.torvalds/state.json`. The file of the project
  wins over the global one when it is there — a project may want its
  own way — and the two sections are merged key by key, so a project
  that carries one key does not lose the others.
- **The file of the project is never created.** It is opt-in: the
  operator writes it, or an agent writes it on purpose. The global file
  is the one the agent writes on its own.
- **A key that is `null` falls back to the default**, and not to the
  global file: `null` means *unset*, and the agent does not know the
  defaults of the panes — the TUI does.
- **The environment decides the path.** `TORVALDS_STATE_FILE` names the
  global file, and `XDG_STATE_HOME` moves the folder of the state of
  the application.
- **A file that cannot be read is a problem, not a failure.** The
  agent starts with the defaults and tells the operator what was wrong.

### The panes — `components/tui/state_bridge.py`

Two methods on `TuiState`:

- **`pane_state()`** says what is on the screen, in the words of the
  file: the view of the bottom of the sidebar, and whether the progress
  pane is there.
- **`restore_panes(state)`** applies the file to the panes, and returns
  the problems it carried. The panes of the file are applied **on top
  of** the panes the agent starts with: a key the file does not carry
  leaves the default alone.

### The writing — `components/tui/tui_app.py`

The two methods that change the panes write the file after the change.
The write is **synchronous** and it is **not debounced**: a pane is
changed by a deliberate key press, not by a frame, and one write per
press costs nothing.

- **Only the key that changed is written.** The two toggles take the
  state of the panes before the change and after it, and the
  difference is what is written.
- **A file that cannot be written is a warning**, not a failure: the
  TUI keeps running, and the operator is told.
- **A TUI without a store remembers nothing**, and writes nothing —
  the tests of the TUI never touch a file of the operator.

### The start — `agent-torvalds-mw.py`

The store is built from the environment and from the path the agent
works in, the panes are restored **before the first toggle**, and the
store is handed to the application.

The order matters: a toggle writes the state that is on the screen, and
the state on the screen is the one that was restored. A TUI that was
not restored would write the default over the file of the operator.

## The command

`\state` is the mirror of `\config`: it shows the effective state, the
file every key came from, the files themselves, and the file that is
going to be written.  It is the answer to *"why is the pane the way it
is?"* — and the question has to have an answer, or the state file is a
mystery box.

```
THE COMMAND
========================================================================
## The state of the agent

| key | value | it came from |
|---|---|---|
| `ui.sidebar_view` | `process` | the global file |

### The files

- the global file: .../state/state.json — it is there
- the file of the project: .../project/.torvalds/state.json — it is not there
- the file that is written: .../state/state.json
========================================================================
```

The command **reads**.  The panes are changed with their keys — `Ctrl+R`
and `Ctrl+T` — and the change is on the screen at once.  A second way
to do the same thing is a second way to be wrong.

It belongs to the TUI: the classic console has no panes, and it has
nothing to remember.

## The probe

```
python investigate/tui-persisted-state/probe_persisted_state.py
```

## The tests

- `tests/test_state.py` — the store: the two files, the merge, the
  `null`, the problems, the environment, and the rule that the file of
  the project is never created.
- `tests/test_state_view.py` — the table of the `\state` command, the
  file every key came from, the file that is going to be written, and
  the command in the document pane.
- `tests/test_tui_state_persistence.py` — the six states round-trip,
  a value that cannot be used is refused, a key that is not there
  leaves the default alone, only the key that changed is written, a
  TUI without a store writes nothing, and a file that cannot be written
  is a warning and not a crash.

The gate: 40 known failures, 0 new, 0 fixed.

## The decisions

- **The file of the project is never created.** An agent that writes a
  file of the project on its own leaves a file the operator did not ask
  for, in every project the agent works in. The operator writes it, or
  the agent writes it on purpose.
- **The value the project inherited is not copied into it.** Copying it
  would shadow the global file, and the shadow would survive every
  change of the global file.
- **The panes are restored before the first toggle.** A toggle writes
  what is on the screen.
- **The state of the agent is not a setting of the agent.** It is in a
  file of its own, and the configuration file stays the operator's.
- **A value that cannot be used is refused with a word, and not with a
  crash.** The default stands, and the operator is told what was
  refused.
