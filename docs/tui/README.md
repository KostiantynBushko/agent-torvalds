# The Torvalds TUI — the documentation of the multi-window console

`agent-torvalds.py` is the multi-window console agent: a persistent
terminal interface with a document pane, a progress pane, a telemetry
pane, a process pane and a command bar.

The **telemetry pane** and the **process pane** are the two views of the
bottom of the sidebar: they share the place, and only one of them is on
the screen.  `Ctrl+T` brings the telemetry, `Ctrl+R` brings the
processes.

This folder holds the documentation of that interface.

| Document | What it is |
| :--- | :--- |
| **[hotkeys.md](hotkeys.md)** | The hot-keys of the TUI — the panes that scroll, the panes that hide, and how the operator changes a binding.  **Part 1** is the operator's guide, **Part 2** is the design and the implementation. |
| **[../shell-mode.md](../shell-mode.md)** | The **shell** — `\$` opens it and `\exit` leaves it.  The shell itself is a library of the core (`core/shell`), and the console gives it the document pane and the command bar as two views; this document says what a command of the shell does with its output, its directory and its exit code, and what is deliberately not supported.  **Part 1** is the operator's guide, **Part 2** is the design and the implementation. |

## The interface at a glance

```
┌──────────────────────────────────────────────────────────────────────┐
│ ⚡ TORVALDS AGENT   Model: …   Mem: … msgs   HITL: ON   Uptime: …    │  header
├──────────────────────────────────────┬───────────────────────────────┤
│                                      │ ⚡ Workflow & Tool Progress    │
│                                      │                               │
│         Markdown Document Viewer     │   Workflow Iteration: [███] 3/8│
│                                      │                               │
│         (the answer of the agent,    │   Recent Tool Tasks:          │
│          the documents, the logs)    │    ⠹ execute_shell_command     │
│                                      │      └ python scripts/ci.py   │
│                                      │    ✔ execute_shell_command     │
│                                      │      └ pytest tests/ -x       │
│                                      │                               │
├──────────────────────────────────────┤                               │
│                                      │ ⚡ Agent Telemetry & State     │
│                                      │                               │
│                                      │   Mode      On-Demand         │
│                                      │   Cache     12/40 (30%)       │
│                                      │   Prompt    8,240 tok         │
├──────────────────────────────────────┴───────────────────────────────┤
│ >>> [Enter to send]              [\stats | \tools | \keys | \exit]  │  command bar
└──────────────────────────────────────────────────────────────────────┘
```

## The process pane

The *Processes Monitoring* pane is the **second view of the bottom of
the sidebar**.  It takes the place of the *Agent Telemetry & State* pane
when the operator asks for it with `Ctrl+R`, and it is **hidden at the
start**: a pane nobody asked for is a pane that takes the place of the
one they did ask for.

It shows the **tree of the agent** — the agent itself and every process
below it — with the CPU, the memory and the state of every one of them,
and the machine they run on.

| | What it carries |
| :--- | :--- |
| *Machine CPU* | the share of the machine, and the number of its cores |
| *Machine Memory* | the memory it uses, and the memory it has |
| *Load* | the load average of the machine |
| *Agent CPU* | the share of **one core** the tree takes — the convention of `ps` and of `top` |
| *Agent Memory* | the proportional size — the truthful one — and the resident size, the cheap one |
| *Agent I/O* | the bytes the tree read, and the bytes it wrote |
| *Processes* | the number of the processes of the tree |
| *Threads* | the number of the threads that **run** in the tree — the agent and every process below it, the ones that ended left out |
| *the tree* | every process of it: the pid, the name, the state, and what it costs |
| *Update* | the cadence the tree is read with, and what the last read cost |

**A number that is not there is a dash, and not a zero.**  A share of the
CPU is a difference between two samples, and the first sample of the
tree has no sample before it: the pane shows a dash until the second
sample gives the number a real one.

The tree is read in the background, and the read is cheap: a sample of
the tree costs well under a millisecond.  The cadence is a setting of
the configuration file —
`[processes_monitoring] pull_interval_ms = 1000` — and it is in
**milliseconds**: the file speaks in the unit the operator counts in,
and the agent converts it into the seconds its own clock wants.  A
cadence under 10 ms is refused with a warning, and the default stands.

The **Update** row says how fresh the tree is and what it costs to keep
it fresh: the cadence the tree is read with — in seconds when it is a
second or more, and in milliseconds when it is not, so that a cadence of
250 ms is not rounded away to 0.2 s — and what the last pull
cost -- the read of the tree, the read of the machine, and the putting
of both into the state.  Before the first pull the row is a dash: a
cost that has not been measured is not a number.  The painting of the
frame is **not** part of it -- the pane is painted on every frame,
whether a pull happened or not, and that cost belongs to every pane.

## The progress pane

The *Workflow & Tool Progress* pane carries the iteration of the run and
the **recent tool tasks** — the task that runs now is pinned on top of
the pane, and the tasks that are done are below it, the newest one
first.

Under the name of every tool is the **arguments of the call** — the
command of the shell, the path of the file, the text that is written in
it.  Every tool call shows them, and not only the call of the shell.

| the call | what the pane shows |
| :--- | :--- |
| `ls(path="/tmp")` | `/tmp` |
| `write_file(path="/tmp/a.md", content="hello")` | `path=/tmp/a.md` and `content=hello`, one argument per line |
| `execute_shell_command(command="git status")` | `git status` |

A call with **one** argument shows the value alone — the name of the
only argument would only add noise.  A call with **several** names them,
so that the operator can tell which argument is which.

A value that carries more lines than the pane shows is **folded**: the
head of it is shown, and the marker says how many lines were left out —
`… 294 more lines …`.  A body of a file is not a line of the pane, and a
pane that carries it whole is a pane that carries nothing else.

The home of the operator is hidden in every argument of every tool — the
path is shown the way a shell writes it, as `~/notes/todo.md`.

## The branch of the project

The *Agent Telemetry & State* pane names the branch a change will land on,
in the row that follows `Project` — the two are read together: which
project, and which branch of it.

| the project | the row |
| :--- | :--- |
| on a branch | `Branch  feat/agent-tui` |
| a detached HEAD | `Branch  feaf0e3 (detached)` |
| no repository | `Branch  not under version control` |
| no project running | no row at all |

A detached HEAD is still under version control, and the parenthetical says
which kind of name the hash is — the way `Project  agent-torvalds (Python)`
says which kind of project it is.

**The value is read when the project is set, and not while the pane is
drawn.**  The pane rebuilds its rows on every frame, and the answer changes a
handful of times in a session: it is read at the load, and read again after a
tool that can move the branch, because the agent can check a branch out
itself during a run.

A project that is not under version control **is given one at the load** — a
repository appears, and the row names its branch.  It stops at `git init`: the
first commit is the operator's decision.  A project inside a parent repository
counts as under version control and is left alone; a repository nested inside
a monorepo is the hazard this spares.  The pane itself never writes, and never
runs `git` to draw itself.

On a machine without `git` the branch is still named — it is read out of
`.git/HEAD`, which is a file, not a command — and the status line carries the
notice:

```
git not found on PATH: the branch is read from .git; initialising, status and commits are unavailable
```

## The report of a request

A run ends with the report of the request, in the document pane and under the
answer: the duration, the number of the calls, the tokens, the tools and the
number of their invocations.  The console of `agent-torvalds-cli.py` prints the
same report as a panel under the rule of its answer, and both windows read it
from one list of rows — they cannot say different things about the same run.

The report is a list in the pane, one line for every measurement of the run,
under a rule that separates it from the answer — with one blank line on either
side of that rule, and no more:

```
You are in the repository root.

---

**Request `711f84f4`**

- **Duration** — 50.67s (50672ms)
- **LLM Calls** — 2
- **Tokens** — total=81742 (📥81486 📤256)
- **Tools** — pwd
- **Tool Calls** — 1 invocation
```

A table of markdown would be the obvious shape, and it was the first one; it is
wrong here three times over.  `rich.markdown` draws its tables with
`box.SIMPLE` — no vertical borders, so a row is a name, a run of spaces and a
value, and on a pane that is two thirds of a wide terminal the value stands at
the left of a hundred empty cells.  A table needs a header, and the report has
none: the empty header was drawn as three blank lines and a rule under them.
And the cells would carry the icons of the panel — `⏱️` is `U+23F1 U+FE0F`, a
narrow code point with the variation selector — which Rich counts as two cells
while a terminal without the emoji presentation draws one, and the frame of the
pane is torn.  That last defect is the one the information sign of the telemetry
pane had on 2026-11-19.  The list has none of the three, and it wraps where the
pane wraps.

The rule between the answer and the report is part of the document, and not a
row of the report: a blank line alone was the whole of the separation until the
operator asked for a line, and the report of the request read as the last
paragraph of the answer.  It is drawn by markdown across the whole of the
pane — the document pane shows it the same way at two thirds of the width and
in the full width of the body — and `format_answer_with_report` is the one
place that builds the document, so the padding of the rule is written once.
The padding is one blank line on either side, and the trailing blanks of the
answer are cut first: four blank lines in front of a rule is a rule that stands
away from the text it closes.

The telemetry pane carries the counters of the session, and it is a picture of
a moment; the report is the one request the operator made, and it stays in the
document with the answer.

## The commands of the TUI

The TUI is a command-driven interface: every command of the classic
console works in it, and it has commands of its own.

| Command | What it does |
| :--- | :--- |
| `\help` | Every command of this session |
| `\keys` | Every key of the TUI — the keys of the command bar and the hot-keys of the panes |
| `\stats` | The request statistics — the tokens, the calls, the errors |
| `\config` | The effective configuration, and where every value came from |
| `\tools` / `\tool-list` / `\tool-select` | The tool selection — the tools the agent holds now, and the tools that are available |
| `\skills` | The skills the agent can load, the root each one came from, and which copy wins when two roots carry the same name |
| `\projects` / `\project-info` / `\project-status` / `\project-summary` | The projects of the workspace |
| `\chat-sessions` / `\chat-select` / `\chat-info` / `\chat-export` | The chat history |
| `\clear` | Clear the document pane |
| `\exit` | Leave the agent |

The commands are described in the
[command registry](../command_registry.py), and the `\help` screen is
rendered from it — so the screen can never name a command that does not
exist.

## Where the rest of the documentation lives

| | |
| :--- | :--- |
| The configuration file | [../configuration.md](../configuration.md) |
| The state file — what the agent remembers | [../state.md](../state.md) |
| The logging | [../logging.md](../logging.md) |
| The skills | [../skills.md](../skills.md) |
| The design proposals | [../proposals/](../proposals/) |
