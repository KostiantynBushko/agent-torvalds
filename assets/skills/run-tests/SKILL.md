---
name: run-tests
description: Run the test suite of this project and read the result. Use it when the user asks to run the tests, to check that a change did not break anything, or before a commit, a push or a pull request.
---

# Run the tests

The run that decides is the **gate** of the project: the command it runs
in its CI, the script it keeps for that purpose, or the target of its task
runner.  Find it before the run — the workflow files, the task file, the
scripts folder — and use it.  A project with no gate has its test command
as the run that decides.

**A suite may carry known failures.**  That is the normal state of a
project that has a baseline, and it is not a regression.  The baseline of
the project says which failures are known — the file the gate names, or the
list it compares against — and the gate is what compares.  The count of
known failures moves on its own; the count of the **new** failures must be
`0`.

Never report a suite as green because the tests were not run.  If the run
could not happen at all, say that.

## The run that decides

What the gate prints and what its exit code means is the contract of the
gate of the project.  The line that counts the failures that are new
decides:

| the line | the meaning |
|---|---|
| new failures: `0` | the build may proceed |
| new failures above `0` | the build must not proceed |
| the run could not happen | the state of the suite is unknown — say so |

The other numbers move on their own: a non-zero count of known failures is
the state of the project, and a count of fixed failures is good news — it
means a known failure was repaired and the baseline can be tightened.

## Working on one thing

The test command of the project, narrowed — the command the project runs
in CI, or the test runner of the project:

```bash
<the test command> <one file>          # one file
<the test command> -k "<expression>"   # a subset
```

Plain pytest gives the better output when reading a failure; the gate is
the run that decides whether the build may proceed.

## Where the known failures are

In the baseline of the project — the file the gate names, or the list it
compares against.  Read it when a failure has to be judged: a failure that
is in the baseline is known, and a failure that is not in it is new.

## When a known failure is fixed

The gate reports it.  Tighten the baseline the way the project tightens
it — the gate may carry a flag that rewrites the baseline, and the diff of
the baseline is the proof that it shrank.  The baseline is a ratchet: it
should only get shorter.

## Before you report a result

1. Run the gate.
2. The new failures must be `0`.
3. If the gate could not run at all, say that.  Do not report the suite as
   green because the tests were not run.
