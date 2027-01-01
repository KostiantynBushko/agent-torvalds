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
  console is waiting for, and a command that wants input (`sudo`, `ssh`, an
  editor) is not supported here.
* **Nothing is drawn, and nothing of a terminal is known.**  The transcript is
  a list of lines; the window over it, the wrapping and the page keys belong
  to whatever shows it.

## The two streams

The error stream is handed to the same pipe as the output, so a line of
`stderr` stands in the transcript where the command wrote it, and not at the
end.  What is lost is which of the two wrote the line; what is kept is the
order, and the order is what the operator reads.

## The directory, without a shell that lives between the lines

Every line runs in a shell of its own, and the shell is asked where it ended:

```
bash -c "<the line>
         printf '\x1e%s\x1e' "$PWD""
```

The record separator (`\x1e`) closes the report on both sides, so the reader
knows where the output of the command stops whatever the command printed —
including a last line it did not end with a newline.  The directory comes back
with it, and the next line runs in it.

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
