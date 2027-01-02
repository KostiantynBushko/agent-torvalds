# The shell — `\$` in, `\exit` out

**Status**: final — this is the documentation of the feature, not a proposal
**Applies to**: `agent-torvalds.py` (the multi-window console, which draws it in
two panes) and `agent-torvalds-cli.py` (the classic console, which gives it the
line of the REPL)
**Opened by**: #177

**Audience**: **Part 1** is written for the operator — it says what the mode
does, what a key does, and what is deliberately not supported.  **Part 2** is
written for the developer — it says where the code lives and why it is shaped
the way it is.

---

# Part 1 — The operator's guide

## 1. What the mode is

The console of the agent has one route to the shell that the **model** takes:
the agent calls `execute_shell_command`, and the operator watches the tool in
the progress pane.  The shell mode is the **second** route — the operator's
own:

> By typing `$` in the command line view, the command line view and the
> Markdown Document Viewer are switched into the shell mode.  All commands
> typed in the command line view go directly to shell execution.
>
> — the operator

**The word that opens the mode is `\$`, and not the bare `$` of the
words above.**  The quote is the request that opened the issue; the words of
the console carry the backslash — `\exit`, `\clear`, `\keys` — and the
key to a shell is not a character to be typed by accident.  A line that
begins with a dollar sign is a request to the model, as it always was.

Nothing of the model takes part in it: no request, no tool call, no timeout of
the toolkit, no permission prompt, no tokens.

**Both interfaces carry it.**  The multi-window console draws the shell in the
two panes it has, and the classic console of `agent-torvalds-cli.py` gives it
the line of its REPL: `\$` alone at the prompt enters the shell, and `\exit`
alone gives the console back — exactly as in the TUI.  The shell is one
library; what differs is only what an interface has to show it with, a pane
under a header or a line under a prompt.

## 2. The words that switch

| the line | what happens |
| :--- | :--- |
| `\$` + Enter, at the console | the **document pane** and the **command bar** become the shell's |
| `\exit` + Enter, in the shell | the console comes back, whole: the document it was showing, at the place it was showing it |
| `\exit` + Enter, at the console | ends the run — what it always did |

**The word is the whole line.**  `\$` alone opens the shell; `\$ ls -la` is a
request to the model, as it always was.  `\exit` alone leaves the shell;
`echo '\exit'` is a line the shell **runs**, and the word is printed on the
screen instead of being taken.

**One word, two purposes.**  `\exit` gives the console back inside the shell,
and it ends the run at the console: the operator accepted the share, and the
line of the shell says which of the two is in front of him while he types.
The operator who gives the word twice leaves the shell and then the run.

## 3. The two views

```
┌──────────────────────────────────────────────────────────────────────┐
│ ⚡ TORVALDS AGENT   Model: …   Mem: … msgs   HITL: ON   Uptime: …    │  header
├──────────────────────────────────────────────────────────────────────┤
│ 🐚 shell                                                  /home/<user>  │
│                                                                      │
│ ❯ ls -la                                                             │
│ total 128                                                            │
│ drwxr-xr-x  12 the-operator users 4096 .                              │
│ · now in /home/<user>/<project>                                       │
│                                                                      │
│                                              PgUp/PgDn to scroll    │
├──────────────────────────────────────────────────────────────────────┤
│ 🐚 shell                                                              │
│ $ ls -la                                         [Enter to run]      │
│                                        \exit + Enter gives the       │
│                                        console back                   │
└──────────────────────────────────────────────────────────────────────┘
```

The **transcript** takes the place of the *Markdown Document Viewer*: the line
of every command, the output of every command under it, and the notes of the
mode — the exit code of a command that did not end well, the directory a `cd`
moved the shell to, the interrupt the operator gave.  The window follows the
end of the transcript, and `PgUp` / `PgDn` walk it.

The **line of the shell** takes the place of the command bar: the same keys
edit it as the command bar, and the invitation in its lower right corner says
what Enter does.  The subtitle says what the word does here.

The sidebar is not part of the mode: the progress, telemetry and process panes
are the agent's, and they stay where they are.  A question the agent asks
while the shell is on the screen **takes the bar back** — the shell is left,
the header says so, and the question waits in the command bar, because the run
is stopped until it is answered.

## 4. What the mode does with a command

| | |
| :--- | :--- |
| **the output** | arrives while the command runs, in the order the command wrote it — the error stream and the output are one stream here, so a line of `stderr` stands where it was written |
| **the exit code** | a command that ended well says nothing; a command that did not says `exit 7 · 1.2 s` under its output. A command that was **elevated** is the exception: it says how it ended either way, `root · exit 0 · 1.2 s` (§5) |
| **the answer of a command** | a command that stopped on `Do you want to continue? [Y/n]` is **waiting for a line**: the question stays on the screen, the line the operator types is written into the command, and the transcript shows it (`› y`), under the question it answered — the pipe does not echo, so the question is put into the transcript when the answer is given, and never above it. Nothing is added to it — an empty line is the line break he gave, and the default of the tool is the tool's own rule (see §6) |
| **the working directory** | **kept**: the first command runs in the directory the console was started in, and `cd /tmp` on one line is in force on the next one — the transcript says `now in /tmp` |
| **the environment** | **not kept**: an `export` on one line is gone on the next one; `VAR=value command` works |
| **the interrupt** | `Ctrl+C` stops the command that runs, and everything it started |
| **one at a time** | a line given while a command runs is refused, and the transcript says why — unless the command asked a question and is waiting for the answer (§6) |
| **the history** | `Up` / `Down` walk the commands of the shell, and not the requests of the console |

A command that **writes over its own line** — the percentage of a copy, a bar,
the count of a download — is one line of the transcript and not a column of
them: a carriage return sends the cursor back to the start of the row, and the
transcript keeps the last version of it, the way a terminal does.

## 5. `sudo`, through polkit

A line that begins with `sudo` is **elevated**: polkit is asked, `pkexec` runs
the program as the target user, and the transcript says what will run before
its first line of output:

```
sudo apt install -y foo
polkit · root · apt install -y foo
```

| the line | what runs |
| :--- | :--- |
| `sudo cmd args` | `pkexec … --user root cmd args`, as root |
| `sudo -u alice cmd` | `pkexec … --user alice cmd` — `-uNAME`, `--user NAME` and `--user=NAME` too |
| anything else after `sudo` | refused: `-E`, `-i`, `-s`, `-n`, `-b`, `-g`, `-p` and the rest name a behaviour `pkexec` does not have, and dropping one would run a command that was not written |

**What polkit asks with.**  Nothing is written onto the drawn screen.  The
mode starts `pkexec` with `--disable-internal-agent`, so an absent
authentication agent is an **error** rather than a password prompt typed by
pkexec's own text agent straight into the console's frame.  Where a polkit
agent runs — a desktop session — the question is the agent's window, as it is
for every other polkit program.

**Where it runs.**  With `--keep-cwd`, in the directory the shell stands in;
without it, `pkexec` would start the program in `/root`, and `sudo make
install` would install from the wrong tree.

**What it says when nothing runs.**

| the code | the line of the transcript |
| :--- | :--- |
| `126` | `polkit did not authorise it — the question was dismissed, or no authentication agent runs in this session` |
| `127` | `the program was not found — pkexec could not access it` |

**What it says when it ends.**  An elevated command writes how it ended even
when it ended well: the line of the plan above its output, and the line of its
end under it — `root · exit 0 · 1.2 s`.  The window, the password and the run of
the program are three things the console did not see, and the silence of a
plain command would leave the operator reading the output to find out whether
anything ran at all.

A `pkexec` on the machine that lacks either flag is refused before a line is
run: a version that asked on the terminal, or started in `/root`, would be
wrong in a way the operator could not see coming.

## 6. What is not supported

* **A command that wants input.**  The input of a command is a **pipe**, and
  not the terminal: the terminal belongs to the console, and a command that
  read from it would eat the keys meant for the console and leave the screen
  in a state the console did not draw.  A command that asks a **question** is
  answered — `apt` asking `Do you want to continue? [Y/n]` stops on its
  question, the question stays on the screen, and the line typed while it
  waits is written into the pipe:

  ```
  Do you want to continue? [Y/n] › y
  Removing jq ...
  ```

  The reading is narrow on purpose: the question is looked for in the one line
  the command has **not ended** (`[Y/n]`, `(yes/no)`, a `?` that follows the
  verb of a prompt), because a tool that waits writes its question and stops
  on it.  Nothing is added to the answer: an empty line is an empty line, and
  what the tool makes of it is the tool's rule, not the shell's.  A command
  that asked nothing is given nothing — the line is refused as it always was,
  and `Ctrl+C` is the way to stop it.

  What the pipe still cannot do is the **terminal itself**: `ssh` and `passwd`
  read the password from `/dev/tty`, an editor and a full-screen viewer draw
  on the terminal, a `sudo` that would ask asks through polkit's agent.  A
  command that closed its own input reads the end of the file at once, and the
  transcript says why it stopped:

  ```
  Do you want to continue? [Y/n] Abort.
  exit 1 · 96 ms
  the question had no answer - the command stopped on it; a line typed while a
  command waits is handed to it (for apt, -y still works)
  ```

  The answer in the line — `sudo apt remove -y jq` — is still the shorter way
  when the line is written after the fact, and it is the only way for a
  command that is not the operator's to answer.
* **A full-screen program.**  `vim`, `top` and `less` draw on the terminal
  itself, and the console is drawing on it: the picture of the console and the
  picture of the program end up on top of each other.  Use the console's own
  keys for the panes, and the toolkit's `execute_shell_command` — through the
  model — for what must run on the whole terminal.
* **A line that needs a shell to read it.**  The privilege route runs a
  **program and its arguments**, so `sudo dmesg | tail`, `sudo echo $HOME` and
  `sudo rm *.log` are refused, with the reason in the transcript.  The narrow
  rule is deliberate: wrapping everything after `sudo` in a shell would run
  more of the line as root than the operator wrote.
* **The shell's own `exit`.**  It ends **the line**, not the mode: the mode
  runs a command in a shell of its own, and the way out is the word `\exit`.
  `Ctrl+D` does not leave the mode either.

## 7. The keys

| the key | what it does in the mode |
| :--- | :--- |
| `Enter` | run the line; while a command waits for an answer, hand the line to it |
| `Backspace`, `Delete`, `Left`, `Right`, `Home`, `End` | edit the line, as in the command bar |
| `Up`, `Down` | walk the commands of the shell |
| `PgUp`, `PgDn` | walk the transcript |
| `Ctrl+C` | stop the command that runs; with nothing running, clear the line |
| `Ctrl+T`, `Ctrl+P`, `Ctrl+R`, `Ctrl+A`, `Tab` | the chords of the console: they carry no text, and they stay live |
| `\exit` + Enter | give the console back |

---

# Part 2 — The design

## 8. The files

| the file | what it is |
| :--- | :--- |
| `core/shell/state.py` | `ShellState` — the transcript, the line, the history, the directory, and the one thing the shell asks of whatever draws it: *follow the end of the transcript*.  It is **the shell's own** state, and not the state of the console. |
| `core/shell/runner.py` | `ShellRunner` — one command at a time, on a thread, streamed line by line; the working directory is read back from the shell, `Ctrl+C` reaches the group of the process, and the **pipe** of the command is where the operator's answer is written. |
| `core/shell/mode.py` | `ShellMode` — the switch, the keys, and the line that becomes a command. |
| `core/shell/privilege.py` | `plan_command` — the line that begins with `sudo`: what polkit will run, as whom, and the reason a line is refused.  It is not the toolkit's `privilege.py`, and it imports nothing of it. |
| `core/shell/question.py` | `asked_in`, `is_question` — the question a command asked on its input.  The **open** line is the question the command waits on and the answer is written into; the last **ended** lines are what the transcript explains a command that stopped on a question nobody answered with. |
| `core/shell/__init__.py` | the library's interface — what an application imports. |
| `components/tui/shell_transcript.py` | `ShellTranscriptView` — the pane in the place of the document, and the window over the transcript: the wrapping, the offset and the page of the page keys. |
| `components/tui/shell_input.py` | `ShellInputView` — the line in the place of the command bar, and the sign of the word. |
| `components/tui/tui_app.py` | where the two views are given the two places of the layout, where the two words of the switch are read, and where the keys and the pastes of the terminal are handed to the shell. |
| `core/shell/tests/` | the tests of the shell itself — the state, the runner, the mode, the privilege route, and the boundary of the library; `test_privilege_live.py` runs a real `pkexec`, and only when the operator asks for it. |
| `components/cli_shell_mode.py` | `CliShellMode` — the classic console's side: the two words of the REPL, the transcript printed as the command writes it, and `Ctrl+C` routed to the command while it runs. |
| `tests/test_tui_shell_mode.py` | the tests of the console's side — the switch, the two panes, the keys, and the question that takes the bar back. |

## 9. The shell is a library; the console is one of its interfaces

The shell began as a feature of the console, and it is not one.  **`core.shell`
draws nothing, imports nothing of the console and knows no terminal**: the
agent has two interfaces — the multi-window console of `agent-torvalds.py` and
the classic CLI of `agent-torvalds-cli.py` — and a shell the operator types a
line into is wanted in both.  The views are the console's; the shell is not.

| | the shell — `core/shell` | the console — `components/tui` |
| :--- | :--- | :--- |
| the transcript | the lines, their kinds, the cap on them | the wrapped lines, the window, the scroll |
| the line | the text, the cursor, the history | the cells it takes, the cursor cell, the invitation |
| the words | `\$` and `\exit`, and the rule of the whole line | the key that gives the word, and the sign of its second purpose |
| the process | the runner, the streaming, the group, the directory | nothing |
| a key | a **name** — `ENTER`, `CTRL_C` | the key of the terminal, mapped to the name |
| a paste | the text, put into the line | the text, cleaned of the control characters |

Three rules hold the seam:

* **The window is the drawing side's.**  The lines are wrapped to the width of
  whatever shows them, and a scroll that counted lines *before* the wrapping
  would count lines nobody sees.  The shell asks for the end to be followed —
  when it is entered, and when a command is given — and the drawing side keeps
  the offset, the height and the page the keys move by.
* **A paste is text, and not a key.**  The control characters of a clipboard
  act on a terminal, and a library does not own a terminal: the interface
  cleans the text and hands it over.
* **The keys are names.**  `ENTER`, `BACKSPACE` and `CTRL_C` are what the reader
  of the console calls a key, and an interface maps its own keys to them.  A key
  the shell does not know is left to the caller, so the chords of the console
  stay live in the shell.

`core/shell/tests/test_boundary.py` holds the direction of the dependency: the
library is imported in a process of its own, and the process must bring no
`components` and no `rich` with it.

### The classic console, as the second interface

The classic console reads **whole lines**, and it has no pane.  What it owes
the shell is therefore less than what the TUI owes it — and one thing more:

* **The line, not the keys.**  `Enter` ends the line, and the line arrives
  complete: no `LEFT`, no page key, no history key of its own.  The console
  hands the line over and prints what the library appends to the transcript,
  taking only the lines it has not printed yet — and that is what makes the
  output arrive *while* the command runs instead of after it.
* **`Ctrl+C` is a signal, and it is the command's.**  In the TUI the key is read
  by the reader of the terminal; here it is `SIGINT`, and the handler of the
  agent ends the run.  While a command of the shell runs, the handler is the
  shell's — it reaches the group of the process through the runner — and the
  handler of the agent is given back the moment the command is over.  An
  operator who stops a `sleep` does not stop the agent.
* **The console waits for the command.**  The REPL has one line and one prompt,
  and a prompt written into the middle of an output is unreadable: the loop
  waits for the command to be over before it asks for the next line.  Nothing
  of the shell changed for this — one command at a time is the library's rule,
  and the console honours it.

## 10. Why the console is not edited

**R4 of #177**: nothing is added to `MarkdownView`, to `render_footer()` or to
the dispatch of the command registry.  The mode is a **second view in the same
two partitions** of the layout, and it is built the way the precedence in the
sidebar is built: the telemetry pane and the process pane share the bottom of
the sidebar, only one of them is on the screen, and a key moves between them.

The price of borrowing the console's views would have been paid on every
frame: a `render_footer()` that draws a shell sometimes is a function with two
jobs, and the document pane carrying a mode flag is a pane whose markdown
machinery has to know about a shell.  The state is separate for a harder
reason: the document and the line being typed must be **the same two** when the
operator comes back, and a mode that borrowed the buffers would give him his
answer with a command of the shell written into it.

## 11. Why a runner of its own

`execute_shell_command` is the **model's** route to the shell, and it is the
wrong shape for the operator's:

| | `execute_shell_command` | `ShellRunner` |
| :--- | :--- | :--- |
| the answer | when the command is over | every line, while it runs |
| the timeout | 30 seconds, the toolkit's | none: the operator stops it |
| the privilege | `pkexec`, a window | none: a `sudo` fails |
| the input | the terminal | closed |
| the directory | the argument of the call | the one the last command left |
| the caller | a tool call of a workflow | a key of the operator |

What it keeps is the shape of the answer: what the command printed, and what
it returned.  The toolkit's function is untouched, and it stays the route the
model takes.

## 12. How a line becomes a command

```
the line
  │
  ├── `\exit` (the whole line, trimmed, any case) ──► the console comes back
  │
  ├── `sudo ...` ──► plan_command ──┬── refused ──► the reason, and nothing runs
  │                                 │
  │                                 └── pkexec --disable-internal-agent --keep-cwd
  │                                            --user <target> <program> <args>
  │                                        │
  │                                        └── polkit ──► the authority, and its agent
  │
  └── anything else ──► bash -c "<the line>
                                 __torvalds_status=$?
                                 printf '%s' "$PWD" >&3
                                 exit $__torvalds_status"
                            │
                            ├── the output of the line ──► the transcript, line by line
                            ├── fd 3: the directory ──► the directory of the next line
                            └── $? ──► the code of the line, and not the code of the report
```

An elevated line is a **program**, not a line a shell reads, so it reports no
directory and it comes back empty: `--keep-cwd` already runs the program where
the shell stands, and the shell keeps the directory it had.

The report travels on a **channel of the runner's own**: a pipe opened for that
one command, named by its number in the `bash -c` line, and read by the runner
once the shell is over.  Every byte of the stream is the output of the
command, and not one byte of it is the report — the report used to be a byte of
the stream, and a command that printed it ended its own output there, naming a
directory the shell had never stood in (#180).  The directory comes back whole
on that channel — a name that carries a line break is a name like any other —
and the last line of a command that did not end it is still a line.  It is what
keeps a `cd` in force on the next line without a shell that lives between the
lines.

The **exit code** needs the same care, and it is the code of the line and not
of the report: the report is a command of the same shell, and a shell answers
for the last command it ran — so the code of the operator's line is put aside
in `__torvalds_status` before the report is written, and given back as the code
of the shell.  A line that leaves the shell of its own (`exit 3`) never reaches
the report: the code is its own and the directory comes back empty, so the
shell keeps the one it had.

The line is caught **before** the runner is called (R6): `\exit` is never a
command, and `echo '\exit'` always is.

## 13. The interrupt

`Ctrl+C` is read by the console's reader, and the console is the first thing
that sees the key.  In the mode the key is the shell's:

```python
os.killpg(os.getpgid(process.pid), signal.SIGINT)
```

The command is started with `start_new_session=True`, so the shell the line was
given to is the leader of its own group, and the signal reaches the shell **and
everything the line started**.  A signal to the shell alone would leave the
program it waits for running, and the transcript would say the command was
stopped while it still holds the machine.  A group that does not end by itself
within a second is killed (`SIGKILL`), and the console closing does the same to
whatever still runs.
