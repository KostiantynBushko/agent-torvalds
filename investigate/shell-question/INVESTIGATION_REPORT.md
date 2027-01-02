# Investigation Report: why a `sudo apt remove jq` in the shell said nothing

The operator typed `sudo apt remove jq` in the shell mode of #177.  The
command stopped at the confirmation prompt of `apt`, `Do you want to continue?
[Y/n]`, and the transcript showed the prompt, the `Abort.` of the tool and an
exit code — three lines that do not say what happened.

**Probe:** [`probe_unanswered_question.py`](probe_unanswered_question.py) —
read-only, starts a real `bash` four times and prints the exit code and the
transcript of each line.

## 1. The question

**Why does a command that asks a question stop, and why does the transcript
not say so?**

A command of the shell is started with its input closed: the terminal belongs
to the console, and a command that read from it would eat the keys meant for
the console.  A tool that asks something therefore reads the end of the file
at once.  `apt` is the clear case: its `YnPrompt` reads standard input, gets
end-of-file, takes *no* whatever the default of the marker is, writes `Abort.`
and exits `1`.  The operator is left with a prompt and a refusal that looks
like the judgement of the tool on his own line, and no line of the shell says
that the question was never answered.

A second question came out of proving the first one end to end: **does a line
that fails come back with its own exit code?**  For a line that is not
elevated, it did not.

## 2. The measurement

`false`, run the way the shell runs a plain line — the probe, measurement 0:

```
before the change (the report answers for the shell): 0
now (the code of the line is put aside):              1
```

The shell reports where it stands by writing a report **after** the line:

```
bash -c "<the line>
         printf '\x1e%s\x1e' "$PWD""
```

A shell answers for the **last command it ran**, and the last command it ran is
the `printf`.  The code of the line was thrown away on every plain line of the
shell, and `ShellState.end` — which writes `exit 7 · 1.2 s` when the code is not
zero — could never write it.

An **elevated** line was never affected: `pkexec` is the process the runner
waits for, there is no report after it, and `process.wait()` is the exit code
of the tool.  That is why the operator's own line did show `exit 1`:

```
command  | sudo apt remove jq
output   | Do you want to continue? [Y/n] Abort.
note     | exit 1 · 0 ms
```

and why the whole of what was missing there is the explanation.

And a line that asks, as the pane lists it now:

```
command  | printf 'Continue? [Y/n] '; read answer
output   | Continue? [Y/n]
note     | exit 1 · 1 ms
note     | the question had no answer - a command of the shell is given no
           input; give the answer in the line itself (for apt, -y)
```

## 3. The root cause

*The question.*  The runner gives every command `stdin=subprocess.DEVNULL`,
which is right — a command that read the console's terminal would eat the keys
of the console.  But nothing read the **output** of the command for the
question a tool asks when nobody can answer it, so the prompt and the `Abort.`
stood in the transcript as the whole story, and the reader is given no way to
tell a tool that refused the line from a tool that was never asked.

*The code.*  Two commands and one shell: the report of the directory is
appended to the line that is given to `bash -c`, so the status of the line is
the status of the `printf`.  Nothing caught it because no test of the runner
ever ran a line that fails — the runner tests that check a code run `echo` and
`true`, and every test of the state hands `end()` the code it wants to see.

## 4. The fix

**The code of the line is carried across the report** (`runner.STATUS`):

```
bash -c "<the line>
         __torvalds_status=$?
         printf '\x1e%s\x1e' "$PWD"
         exit $__torvalds_status"
```

A line that leaves the shell itself (`exit 3`) still never reaches the report:
its code is its own, and the directory comes back empty, which the state
already handles by keeping the one it had.  The translation of `pkexec`'s
`126` and `127` in the mode was written against a code that could not arrive on
a plain line; it arrives now.

**A question is read out of the last lines of a command**
(`core/shell/question.py`), and the transcript explains it
(`ShellState.end`).  The reading is deliberately narrow:

| what it reads | why |
| :--- | :--- |
| `[Y/n]`, `[y/N]`, `(yes/no)`, `(Y/n)` | the markers a shell's tools actually write |
| a line that ends with `?` **and** carries the verb of a prompt (`continue`, `remove`, `are you sure`, …) | `rm -i` and `ssh` write no marker at all |
| the last **three** lines only | a tool asks at the end; what follows is the answer it did not get |
| only when the code is not zero | a prompt the command read nothing for and carried on past is not a failure |

The note is written after the exit code and before the directory, and it says
what to do: *give the answer in the line itself (`-y` for `apt`)*.  The answer
is never handed to the prompt — a privilege route may not add meaning the
operator did not write, and the escalated line stays one program with the
arguments it was written with.

## 5. Verification

```
core/shell/tests/test_question.py     25 passed   the reading, the markers, the window
core/shell/tests/test_state.py        36 passed   the line of the transcript, nine of them new
core/shell/tests/test_runner.py       22 passed   `false` → 1, `sh -c "exit 7"` → 7, `exit 3` → 3
core/shell/tests/test_mode.py         34 passed   and one of them is the chain end to end:
                                                 a real bash, its input closed, a prompt, the note
scripts/ci_test_gate.py                         40 known failures in the baseline, 40 in this
                                                run, 0 new
scripts/check_no_user_paths.py files            nothing found
```

The end-to-end test runs `printf 'Continue? [Y/n] '; read answer` — and not
`read -p`, because `bash` writes the prompt of its own `read` only when the
input is a terminal, which the input of a command of the shell never is.  That
is the detail that let the first version of the test pass without ever
producing a prompt.

## 6. What is *not* in this change, and why

* **An answer typed to a running command.**  The operator cannot feed `y` to
  the prompt from the shell: the input of a command is closed by design, and
  the console owns the keys.  A mode that read a line for a command would need
  a pipe of its own, an echo of what was typed into the transcript, and a rule
  for a command that asks twice — a feature, and not this fix.
* **A question the reading does not know.**  A tool that asks in a shape of
  its own (`Password:`, a `[1/2/3]` menu) is not recognised; the transcript
  stays silent about it, which is where the defect started, and no line of the
  shell is put under a command that failed for another reason.
* **The toolkit's `execute_shell_command`.**  The same `[Y/n]` reaches the
  model's route with the same closed input, and the tool has no way to hand
  the answer over either.  It is another surface with another contract — a
  stdin argument belongs there — and it is not the shell of #177.
* **The tests of `tests/` that carry a known failure.**  The gate counts 40
  before this change and 40 after it; none of them is in `core/shell`.

## 7. The recommendation to the operator

Merge the fix with the shell feature: the missing explanation is the behaviour
`docs/shell-mode.md` §6 already promised ("the transcript shows the error") and
did not keep, and the exit code of a plain line is a defect of the same
feature — every plain line that failed was reported as a line that ended well.

The cost of accepting it: four files of `core/shell` changed, one new module of
ninety lines, three runner tests that run a line that fails, and the note
`the question had no answer - a command of the shell is given no input; give
the answer in the line itself (for apt, -y)` written under a prompt the
operator can do nothing about at that moment.
