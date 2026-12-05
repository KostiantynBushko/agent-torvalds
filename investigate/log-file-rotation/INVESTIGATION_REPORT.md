# The pointer of the log names the file with the highest number

## What the operator asked for

Issue #133 — the symlink of the log points to the file that is written,
and the numbers of the generations count backwards: the pointer must
name the file with the highest number.

The operator's expectation, in their own words:

```
.
├── agent.log -> ~/.torvalds/logs/agent.log.4
├── agent.log
├── agent.log.1
├── agent.log.2
├── agent.log.3
└── agent.log.4
```

- the logging goes into the file with the higher number;
- once a file reaches the size limit, a file with the **next** number is
  created and the logging goes into that new file;
- the symlink always points at the file with the highest number;
- the agent always operates with the symlink.

### A note on the structure above

The expected structure names the symlink `agent.log` and lists `agent.log`
as a file of the directory as well.  The two cannot both hold: a name in
a directory is either the symlink or a file, never both.  The change
reads the intent as — the symlink is named `agent.log`, and the
generations are `agent.log.1` … `agent.log.N`.

---

## The current state

The file logging was built on `logging.handlers.RotatingFileHandler`,
which numbers the generations the **other** way round.  On every
rollover it renames the live file to `agent.log.1` and shifts the rest
up:

| Name | What it holds |
|---|---|
| `agent.log` | the file that is written **now** |
| `agent.log.1` | the generation **before** it |
| `agent.log.2` | the one before that |
| `agent.log.4` | the **oldest** of them |

The number of a file therefore says nothing about how recent it is, and
the pointer — which named the path of the live file — could only ever
name the file *without* a number.  The pointer could not name the
newest generation by its number, because the newest generation was the
one with the number **1**.

### The evidence

**Probe:** `investigate/log-file-rotation/probe_log_rotation.py` —
read-only; it writes into a temporary directory of its own and prints the
directory.

```
the directory after the rotation
--------------------------------
  agent-current.log    -> <tmp>/agent.log   (pointer)
  agent.log                  1330 bytes
  agent.log.1                3990 bytes
  agent.log.2                3990 bytes
  agent.log.3                3990 bytes
  agent.log.4                3990 bytes

where the pointer points
------------------------
  the pointer names      : agent.log
  the file being written : agent.log
  the highest number is  : agent.log.4
  the pointer names the newest file: False
```

The pointer names `agent.log` while the highest number is `agent.log.4`
— the pointer does not name the newest generation.

---

## The change

The rotation now runs **upwards**.  The file that is written is the one
with the **highest** number, a rollover creates the file with the
**next** number instead of renaming the live one away, and the pointer
always names the file with the highest number.

```
.
├── agent.log -> agent.log.4
├── agent.log.1
├── agent.log.2
├── agent.log.3
└── agent.log.4
```

The number of a file says how recent it is.

### The pointer is the log file path

The pointer sits at the path the operator named — `agent.log` — and the
generations are numbered next to it.  The operator does not have to
learn a second name for the log: the path they already use is the one
that follows the rotation.

`--log-symlink` gives the pointer a **second** name, for the operator
who wants one of their own next to it.  The word `none` asks for no
second name.

### The agent operates with the pointer

The handler opens the file **through** the pointer, so the path it
writes to never changes: the pointer is re-pointed at the new file and
the stream is reopened.  The file the agent has open is the file the
pointer names — the same file, reached through the link.

### The old layout is taken over

A directory of the previous layout is **migrated**, not thrown away: the
files are renamed once, the content is not touched.  The old live file
held the newest records, so it becomes the highest number; the old
generations were numbered the other way round, so they are reversed.

The rename goes through a **staging directory** whose name carries the
number of the generations.  A run that dies halfway leaves the directory
behind, and the next run finishes the job from it: the count is in the
name, so the mapping is known without guessing.

### The filesystem that cannot hold a symlink

The pointer is a symlink.  A filesystem that cannot hold one — Windows
without the symlink privilege, some network mounts — **degrades**: the
base path holds the log itself and the generations are numbered the way
the previous version numbered them.

The path the operator named keeps working.  That is the point of the
degradation: the pointer is a convenience, the log is not.  The agent
says so once, at startup, and the directory is **not** migrated — it is
already the layout the degraded mode uses.

---

## The invariants

The shared harness of the file logging
(`investigate/logging-to-file/verify_logging_to_file.py`) checks the
invariants that hold for **every** design of the family — the records
reach the file, the rotation happens at the size limit, the pointer
names the file that is written, the retention is bounded, a pointer that
cannot be created degrades the pointer and not the logging, the file is
appended to and is private, and the size is parsed the way an operator
writes it.

Those invariants are deliberately **design agnostic** — they hold for the
old layout and for the new one.  The invariant of this issue is not: it
is about the *direction* of the numbering.  It has a harness of its own.

| Path | What it is |
|---|---|
| `probe_log_rotation.py` | The **probe** — what the directory looks like, and where the pointer points. |
| `verify_log_rotation.py` | The **harness** — five invariants of the upwards rotation, against the shipped implementation. |
| `verify_implementation_catches_regressions.py` | The **drift proof** — five deliberate breaks, each caught by the invariant it attacks. |

### The invariants of the upwards rotation

| | Invariant |
|---|---|
| **R1** | the pointer names the file with the **highest** number |
| **R2** | the agent operates **with** the pointer — the file it has open is the file the pointer names |
| **R3** | the numbers count **upwards** — a rollover creates the file with the next number, and the file that is written is the one with the highest number |
| **R4** | the pointer is re-pointed at the new file after a rollover |
| **R5** | a directory of the old layout is taken over, not thrown away |

### The drifts

| | Drift | Caught by |
|---|---|---|
| **D1** | the pointer names a rotated file, not the one with the highest number | R1 |
| **D2** | the pointer is not re-pointed after a rollover | R4 |
| **D3** | the numbers count backwards: the file that is written is the one with the lowest number | R3 |
| **D4** | the agent writes to a file that is not the one the pointer names | R2 |
| **D5** | the old layout is thrown away instead of taken over | R5 |

---

## How to run it

```bash
# The probe — what the directory looks like.
.venv/bin/python investigate/log-file-rotation/probe_log_rotation.py

# The invariants of the upwards rotation.
.venv/bin/python investigate/log-file-rotation/verify_log_rotation.py

# The drift proof.
.venv/bin/python \
    investigate/log-file-rotation/verify_implementation_catches_regressions.py

# The shared invariants, against the shipped implementation.
.venv/bin/python \
    investigate/logging-to-file/verify_implementation.py

# The unit tests.
.venv/bin/python -m pytest tests/test_file_logging.py -q
```

---

## What was deliberately left out

- **The prototype of the old investigation** (`investigate/logging-to-file/`)
  was **not** changed.  It is the evidence of the design that was
  investigated then, and the shared harness still runs against it — the
  invariants it checks are design agnostic, and they hold for both
  layouts.  The invariant of this issue is design specific, and it lives
  in the harness above.

- **The number of generations** is unchanged: `--log-max-files N` keeps
  N generations, and the live one is the highest of them.  The disk use
  is therefore bounded by `size × N` rather than `size × (N + 1)` — the
  live file is one of the generations now, not a file of its own.

- **The multi-process case** is unchanged and still a known limitation:
  two agents writing to the same log file can lose records at the
  moment of the rotation.

- **The degraded layout** is not a design of its own: it is the layout
  of the previous version, kept for the filesystems that cannot hold a
  symlink.  The invariants R1–R5 do not hold there — the pointer does
  not exist — and the harness does not claim they do.
