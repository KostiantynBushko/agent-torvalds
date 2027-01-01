# `core.shell`

The operator's own route to the shell — a line typed by a person, run as it
is typed, with nothing of the model in it.

The module runs a line the operator gave **directly**: no request to the
model, no tool call, no timeout of a toolkit, no permission prompt and no
tokens.  It streams what the command writes while the command runs, it
carries the working directory from one line to the next, and `Ctrl+C` stops
the command and everything it started.

It is a **plain Python library**: no `rich`, no TUI, no LlamaIndex, no agent
framework, no third-party dependency.  Any application can use it — the
multi-window console of this project draws it with two views of its own
(`components/tui/shell_transcript.py` and `components/tui/shell_input.py`),
and the classic CLI can give it a line and print what it says.

## The interface

```python
from core.shell import ShellMode

shell = ShellMode(start_dir=".")       # the directory of the first line

shell.enter()                          # the operator typed "\$"
shell.submit("git status")             # a line of his own
...
shell.submit("\\exit")                  # the operator typed "\exit"
print(shell.active)                    # False — the console is back

shell.interrupt()                      # Ctrl+C, from wherever it is read
shell.close()                          # let go of what still runs
```

The keys of the line are given to the shell by name — the names the reader of
an interface already uses:

```python
shell.handle_key("ENTER")       # run the line
shell.handle_key("BACKSPACE")   # and LEFT, RIGHT, HOME, END, DELETE
shell.handle_key("UP")          # the history of the shell
shell.insert_text("a paste")    # a paste is text, and not a key
```

## The rules

* **The output arrives while the command runs.**  A library that answered
  when the command was over would be the toolkit's `execute_shell_command`
  again, and the operator would watch a frozen screen.
* **One command at a time.**  A second line given while the first one runs is
  refused, and the transcript says why.  A refused line stays in the bar: it
  can be run with one key when the command is over.
* **The directory is kept, the environment is not.**  A `cd` on one line is in
  force on the next one; an `export` is gone.
* **The word is the whole line.**  `\exit` alone gives the console back;
  `echo '\exit'` is a line the shell **runs**.
* **The terminal is not the command's.**  The command is started with its
  input closed: a command that read from the terminal would take the keys the
  console is waiting for, and a command that wants input (`ssh`, an editor, a
  `sudo` that would ask for a password) is not supported here.  A command
  that stopped on a question — `Do you want to continue? [Y/n]` — is
  explained by the transcript, because a prompt and an exit code read like a
  refusal of the operator's own line (see below).
* **A `sudo` line goes through polkit.**  It is one program and its
  arguments, authorised by the polkit authority and run by `pkexec` as its
  target user; a line that needs a shell to read it is refused, with the
  reason (see below).
* **Nothing is drawn, and nothing of a terminal is known.**  The transcript is
  a list of lines; the window over it, the wrapping and the page keys belong
  to whatever shows it.

## The privilege of a line

`core/shell/privilege.py` is the route of a line that begins with `sudo`.  It
is not the path of the model — `toolkits/linux-toolkit/privilege.py` serves
`execute_shell_command`, and nothing of it is imported here — because the two
have opposite jobs.  That one rewrites every `sudo` inside a command line that
a shell will read next; this one **owns** the line, and it tells the operator
what it will do with it.

```python
from core.shell.privilege import plan_command

plan = plan_command("sudo apt install -y foo")
plan.escalated     # True
plan.argv          # ('/usr/bin/pkexec', '--disable-internal-agent',
                   #  '--keep-cwd', '--user', 'root', 'apt', 'install', '-y', 'foo')
plan.summary       # 'polkit · root · apt install -y foo'

plan_command("sudo dmesg | tail").reason
# 'a pipeline is not a line the shell elevates - polkit runs a program, not a shell'
```

Three decisions are worth the words:

**Polkit decides, `pkexec` runs.**  The authority answers *may this process do
this?*; it executes nothing.  The program that turns a polkit *yes* into a
process of another user is `pkexec` — polkit's own root-owned helper — and the
alternative would be a setuid helper of this library, which is the last thing
a shell should own.

**One program, never a shell.**  A pipe, a redirection, an expansion, a glob or
a brace is refused, and the reason goes into the transcript.  Wrapping
everything after `sudo` in `sh -c` would make `sudo cat /etc/shadow | grep root`
run `grep` as root: a privilege route may not grant **more** than the operator
wrote.  Characters **inside quotes** are data, so `sudo grep 'a|b' file` is
elevated.

**Two flags protect the console.**  `--disable-internal-agent` stops `pkexec`
from falling back to its text agent, which writes its question onto `/dev/tty`
— inside a frame the console is drawing.  `--keep-cwd` stops the program from
starting in `/root`, where every relative path the operator typed would mean
another file.  A `pkexec` without the two is refused rather than used:
`probe_pkexec()` reports the version, and the `--version`/`--help` answer is
cached for the life of the process.

The exit codes of `pkexec` are translated by the mode: `126` is "polkit did not
authorise it", `127` is "the program was not found" — a number the operator
would otherwise have to look up.

`core/shell/tests/test_privilege.py` reads lines and starts nothing.
`core/shell/tests/test_privilege_live.py` runs a real `pkexec` and is skipped
unless the operator sets `TORVALDS_LIVE_PRIVILEGE=1`: a test that can ask for a
password is not a unit test.

## The two streams

The error stream is handed to the same pipe as the output, so a line of
`stderr` stands in the transcript where the command wrote it, and not at the
end.  What is lost is which of the two wrote the line; what is kept is the
order, and the order is what the operator reads.

## The question a command asks

A command of the shell is given **no input**, so a command that asks something
reads the end of the file at once and stops.  What the operator is left with is
a prompt, the `Abort.` of the tool and an exit code, and none of the three says
the one thing that happened: the shell never gives a command any input, so the
question was never answered.

`core/shell/question.py` reads the last lines a command wrote for the shapes a
shell's tools use — `[Y/n]`, `(yes/no)`, `[y/N]`, a `?` that follows the verb of
a prompt (`remove …?`, `Are you sure …?`) — and the transcript says the rest:

```
Continue? [Y/n] Abort.
exit 1 · 96 ms
the question had no answer - a command of the shell is given no input; give
the answer in the line itself (for apt, -y)
```

The window of the reading is three lines, and not the whole output: a tool
writes its question at the end, and what follows it is the answer it did not
get.  A question that is further back is a question the transcript stays
silent about, which is where it started; a false one would put a line of the
shell under a command that failed for another reason.

An answer is given **in the line**, and not to the question: `sudo apt remove
-y jq` is one program and its arguments, and the privilege route runs it as it
was written.

## The directory and the code, without a shell that lives between the lines

Every line runs in a shell of its own, and the shell is asked where it ended
and what the line returned:

```
bash -c "<the line>
         __torvalds_status=$?
         printf '\x1e%s\x1e' "$PWD"
         exit $__torvalds_status"
```

The record separator (`\x1e`) closes the report on both sides, so the reader
knows where the output of the command stops whatever the command printed —
including a last line it did not end with a newline.  The directory comes back
with it, and the next line runs in it.

The **code** of the line needs the same care: the report is a command of the
same shell, and a shell answers for the last command it ran, so the code of
the operator's line is put aside before the report is written and given back
as the code of the shell (`runner.STATUS`).  Without it every line came back as
a line that ended well — no `exit 7` in the transcript, and no note of a
question that stopped a command.

## The interrupt

The command is started with `start_new_session=True`, so the shell the line
was given to leads a group of its own, and the interrupt goes to the **group**:

```python
os.killpg(os.getpgid(process.pid), signal.SIGINT)
```

A signal to the shell alone would leave the program it waits for running, and
the transcript would say the command was stopped while it still holds the
machine.  A group that does not end by itself within a second is killed.

## The seam with an interface

| | the shell | the interface |
| :--- | :--- | :--- |
| the transcript | the lines, their kinds, the cap on them | the wrapped lines, the window, the scroll |
| the line | the text, the cursor, the history | the cells it takes, the cursor cell, the invitation |
| a key | a **name** — `ENTER`, `CTRL_C` | the key of the terminal, mapped to the name |
| a paste | the text, put into the line | the text, cleaned of the control characters |

The window is the interface's because the lines are wrapped to the width only
it knows.  The shell asks for the end of the transcript to be followed —
`ShellState.take_follow_request()` — when it is entered and when a command is
given, and the interface keeps the offset.  A paste is text and not a key: the
control characters of a clipboard act on a terminal, and this library does not
own a terminal.

## The tests

`core/shell/tests/` — the state, the runner against a real `bash`, the mode
with a runner that starts no process, and the boundary: the library is
imported in a process of its own, and no `components` and no `rich` module may
come with it.

```bash
python -m pytest core/shell/tests -v
```

The console's side — the switch, the two panes, the keys — is tested in
`tests/test_tui_shell_mode.py`.  The feature is documented for the operator and
the developer in [`docs/shell-mode.md`](../../docs/shell-mode.md).
