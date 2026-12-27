# Logging to a file

The agent logs to **stderr** by default, and that is all it does. This
document is about the second option: writing the log into a **file**, with
a **rotation** at a predefined size and a **pointer** that always names
the file with the highest number.

The operator asked for it on 2026-10-27:

> *"I want be able to redirect logging into file, this solution must have a
> posibility to rotare log when reaching current log file predefined size.
> Inside directory we must have soft link to current log file the files"*

---

## Table of Contents

1. [Quick start](#1-quick-start)
2. [What the directory looks like](#2-what-the-directory-looks-like)
3. [The flags](#3-the-flags)
4. [The environment variables](#4-the-environment-variables)
5. [The size limit](#5-the-size-limit)
6. [The pointer](#6-the-pointer)
7. [The file mode](#7-the-file-mode)
8. [The tee](#8-the-tee)
9. [What degrades and what does not](#9-what-degrades-and-what-does-not)
10. [The known limitations](#10-the-known-limitations)
11. [Verifying the installation](#11-verifying-the-installation)
12. [The size of the context](#12-the-size-of-the-context)
13. [The process monitor](#13-the-process-monitor)
14. [What is not in the log](#14-what-is-not-in-the-log)
15. [The timestamp of the log](#15-the-timestamp-of-the-log)

---

## 1. Quick start

```bash
# The log goes into ~/.torvalds/logs/agent.log, rotates at 10MB and
# keeps five generations.
python agent-torvalds.py --no-tui --log-file agent.log

# A size, a number of generations and a directory of your own.
python agent-torvalds.py --no-tui \
    --log-file agent.log \
    --log-dir /var/log/torvalds \
    --log-max-size 50MB \
    --log-max-files 10

# The same for the multi-window agent.
python agent-torvalds.py --log-file agent.log
```

Without `--log-file` (and without `TORVALDS_LOG_FILE`) **nothing changes**:
the agent logs to stderr exactly as it always did. A file that nobody asked
for is a file nobody cleans up.

---

## 2. What the directory looks like

```
~/.torvalds/logs/
├── agent.log -> agent.log.5     the pointer — it names the newest file
├── agent.log.1                  the oldest generation
├── agent.log.2
├── agent.log.3
├── agent.log.4
└── agent.log.5                  the file that is written now
```

The **number of a file says how recent it is**: the file with the
highest number is the one that is being written, and the pointer always
names it.  A rollover creates the file with the **next** number — the
numbers count upwards.

The pointer sits at the path the operator named, so the path they
already use follows the rotation.  `--log-symlink` gives it a **second**
name, for the operator who wants one of their own next to it.

The directory follows the convention the project already uses:
`~/.torvalds/chat_manager.db` for the chat history and
`~/.cache/torvalds/agent_cache.json` for the cache. The log belongs next
to the chat history and **not** in the working tree — the agent runs from
wherever it is started, and a `logs/` directory in the project would be a
file that must be git-ignored.

The whole directory is created on demand; the *log file* inside it is
`0600` (see [§7](#7-the-file-mode)).

---

## 3. The flags

| Flag | Default | What it does |
|---|---|---|
| `--log-file PATH` | *off* | The log file. A bare name goes into the log directory. |
| `--log-dir DIR` | `~/.torvalds/logs` | The directory that holds the log, the pointer and the rotated files. |
| `--log-max-size SIZE` | `10MB` | The size at which the log is rotated. |
| `--log-max-files N` | `5` | How many generations are kept. `0` is refused. |
| `--log-symlink NAME` | *the log file path* | A **second** name for the pointer.  The word `none` asks for no second name. |
| `--log-timestamp WAY` | `local` | How the date and the time are written: `local`, `utc`, `epoch` or `none`.  See §15. |

The flags exist in **both** orchestrators — `agent-torvalds.py` and
`agent-torvalds-cli.py` — and their defaults are pinned by the parity test.

A `--log-file` that carries a directory of its own (`/var/log/torvalds.log`)
is used as it is; a **bare name** goes into `--log-dir`.

---

## 4. The environment variables

| Variable | Flag | Default |
|---|---|---|
| `TORVALDS_LOG_FILE` | `--log-file` | *off* |
| `TORVALDS_LOG_DIR` | `--log-dir` | `~/.torvalds/logs` |
| `TORVALDS_LOG_MAX_SIZE` | `--log-max-size` | `10MB` |
| `TORVALDS_LOG_MAX_FILES` | `--log-max-files` | `5` |
| `TORVALDS_LOG_SYMLINK` | `--log-symlink` | *the log file path* |
| `TORVALDS_LOG_TIMESTAMP` | `--log-timestamp` | `local` |

The variables matter for the runs the agent does not start itself — a
`systemd` unit, a `supervisord` program, a shell profile.

The order is the one the project already uses for `TORVALDS_OLLAMA_HOST`
(see `components/ollama_config.py`): the **environment variable** first,
the **flag** second, and **the flag wins**.

```bash
# The environment turns it on ...
TORVALDS_LOG_FILE=agent.log python agent-torvalds.py --no-tui

# ... and the flag overrides the environment.
TORVALDS_LOG_FILE=agent.log python agent-torvalds.py --no-tui --log-file other.log
```

### A small size, to watch the rotation

The rotation is easiest to see with a **small** limit — the log turns
over every few seconds instead of every few megabytes:

```bash
# The log rotates at 100KB and keeps five generations.
TORVALDS_LOG_MAX_SIZE=100KB python agent-torvalds.py --no-tui --log-file agent.log

# The same, for one run.
python agent-torvalds.py --no-tui --log-file agent.log --log-max-size 100KB
```

The directory then holds five files of about 100KB each, and the pointer
names the newest one:

```
~/.torvalds/logs/
├── agent.log -> agent.log.5     the pointer — it names the newest file
├── agent.log.1
├── agent.log.2
├── agent.log.3
├── agent.log.4
└── agent.log.5                  the file that is written now
```

The limit is **soft**: the file that is written may exceed it by the
record that crossed it, so the generations are a little over the size
that was asked for.

---

## 5. The size limit

The size is written the way an operator writes it: `--log-max-size 10MB`,
not `--log-max-size 10485760`.

| Unit | Bytes |
|---|---|
| `B` | 1 |
| `KB` | 1024 |
| `MB` | 1024² |
| `GB` | 1024³ |

The one-letter forms (`K`, `M`, `G`) work too, and so does a plain number
(it is a number of bytes).

A unit nobody knows is a **typo that is reported**:

```
$ python agent-torvalds.py --no-tui --log-max-size 10MBB
agent-torvalds.py: error: argument --log-max-size: unknown size unit 'MBB'
in '10MBB' — use B, KB, MB or GB
```

The agent **stops**. A log that never rotates because the size was not
understood is the exact failure this feature exists to prevent, so a typo
is not a degradation.

**The limit is soft.** The handler checks the size *before* it writes a
record, so the live file can exceed the limit by the size of the record
that crossed it. A hard limit would mean truncating a record in half, and
a log that ends in the middle of a line is worse than a log that is 200
bytes over.

---

## 6. The pointer

The pointer is a symlink that always names the file with the **highest**
number — the file that is being written.

The rotation runs **upwards**.  The standard handler numbers the
generations the other way round: it renames the live file to
`agent.log.1` and shifts the rest up, so the *highest* number is the
*oldest* file and the live file is the one without a number.  Here a
rollover creates the file with the **next** number instead, and the
number of a file says how recent it is.

The pointer sits at the path the operator named — `agent.log` — and the
generations are numbered next to it.  The operator does not have to
learn a second name for the log: the path they already use follows the
rotation.

The agent writes **through** the pointer, so the path it writes to never
changes — the pointer is re-pointed at the new file and the stream is
reopened.  The file the agent has open is the file the pointer names.

The pointer is created **atomically**: the new link is built beside the
old one and moved into place with `os.replace()`, so a reader never sees a
half-written link.

The one thing that does need maintenance is a pointer somebody deleted
while the agent was running. The handler re-asserts it after every
rollover, so it comes back.

```bash
# Follow the current log, whatever generation it is.
tail -f ~/.torvalds/logs/agent.log
```

A directory of the **previous** layout is taken over, not thrown away:
the files are renamed once and the content is not touched.  The old live
file held the newest records, so it becomes the highest number.

### When the filesystem cannot hold a symlink

The pointer is a symlink, and a filesystem that cannot hold one — Windows
without the symlink privilege, some network mounts — **degrades**: the
base path holds the log itself, and the generations are numbered the way
the previous version numbered them:

```
~/.torvalds/logs/
├── agent.log                    the live log file — a real file
├── agent.log.1                  the previous generation
└── agent.log.2 ...
```

The path the operator named keeps working — `tail -f
~/.torvalds/logs/agent.log` still follows the log.  The agent says so
once, at startup:

```
the log directory ~/.torvalds/logs cannot hold a symlink — the log stays
at ~/.torvalds/logs/agent.log and the generations are numbered the way the
previous version numbered them
```

---

## 7. The file mode

The log file is `0600` — owner only.

The standard library creates the file with `0666 & ~umask`, which is
`0664` on this machine. A log of this agent carries the system prompt, the
user's requests, the tool output and the model's answers, so it must not
be readable by every account on the box. The handler corrects the mode on
the first open and after every rollover.

---

## 8. The tee

The file **joins** the terminal; it does not replace it. The stderr
handler stays, so the operator still sees the output while the run, and
the file carries the history afterwards.

This was the operator's decision on 2026-10-29:

> *"no let him write to the stderr we can also redirect it into file under
> torvalds log directory"*

---

## 9. What degrades and what does not

The project's rule is that a missing feature **degrades** — it does not
take the agent down.

| Failure | What happens |
|---|---|
| The log directory cannot be created | A warning, the stderr logging continues, the agent boots. |
| The log file cannot be opened | A warning, the stderr logging continues, the agent boots. |
| The pointer cannot be created (Windows without the symlink privilege, a filesystem without symlinks) | A warning, the file logging continues **at the path the operator named**: the base path holds the log itself and the generations are numbered the way the previous version numbered them. |
| The size cannot be parsed | The agent **stops** with the message. A typo is not a degradation. |
| `--log-max-files 0` | The agent **stops** with the message. Zero generations means no rotation at all, and the file grows until the disk is full. |

---

## 10. The known limitations

| Limitation | What it means |
|---|---|
| **Multi-process** | `RotatingFileHandler` has no cross-process lock. Two agents writing to the *same* log file can lose records at the moment of the rotation. Give every agent process its own `--log-file`, or a name that carries the PID. |
| **The size limit is soft** | The live file can exceed the limit by the record that crossed it. A record is never cut in half. |
| **No symlink, no pointer** | A filesystem that cannot hold a symlink falls back to the layout of the previous version: the base path holds the log and the generations are numbered the other way round. The log keeps working; the pointer does not exist. |
| **No compression** | The rotated files are plain text. The disk use is already bounded by `size × files` — the live file is one of the generations. |
| **No time-based rotation** | The rotation is by size only — that is what was asked for. |
| **The log is not redacted** | It carries the prompts, the tool output and the answers. The file is `0600` and it stays in the user's home directory. |

---

## 11. Verifying the installation

```bash
# The invariants of the design, against the shipped implementation.
.venv/bin/python \
    investigate/logging-to-file/verify_implementation.py

# The drift proof: seven deliberate breaks, each caught by the invariant
# it attacks.
.venv/bin/python \
    investigate/logging-to-file/verify_implementation_catches_regressions.py

# The unit tests.
.venv/bin/python -m pytest tests/test_file_logging.py -q
```

The investigation that started all of this — the report, the prototype and
the proofs — is in `investigate/logging-to-file/`.

The rotation that counts **upwards** — the report, the probe and the
proofs — is in `investigate/log-file-rotation/`:

```bash
# The invariants of the upwards rotation.
.venv/bin/python \
    investigate/log-file-rotation/verify_log_rotation.py

# The drift proof.
.venv/bin/python \
    investigate/log-file-rotation/verify_implementation_catches_regressions.py
```

---

## 12. The size of the context

Every request the agent makes to the model is preceded by one line that
says how big the prompt was:

```
Context: 12 messages, 1,200 tokens, 4.5 KB, 14.6% of the 8,192-token window
```

The operator asked for it on 2026-11-04:

> *"I need to see in the log the context size in tokens and size of bytes.
> So when request is made to LLM I want to see current context size"*

The prompt is **chat messages** — the chat memory (the system prompt, the
history of the session, the request of the user) plus the scratchpad of
the run (the assistant turns that asked for a tool, and the tool results
that answered them).  The tool schemas travel with every request too, and
they are counted separately, because they are not messages.

The tokens are counted with the tokenizer the chat memory itself uses, so
the number is the number the token limit is enforced with.  The bytes are
the UTF-8 bytes of the text of the prompt.

The line is written whether the context guard trimmed the prompt or not:
the operator has to see the context grow *before* the guard is needed.

| Setting | How |
|---|---|
| Off | `--no-context-log` |
| Off | `logging.context_size = false` in the configuration file |
| Off | `TORVALDS_LOG_CONTEXT_SIZE=false` |

A tokenizer that cannot be loaded is not a reason to lose the line: the
tokens are then estimated and the line says so.  The bytes are always
exact.

**The same number is on the screen.**  The multi-window console shows
the size of the context in its *Agent Telemetry & State* pane, and it is
the same measurement — the tokens of the prompt, the share of the
context window, the number of messages and the size of the prompt.  The
panel and the log never disagree, because there is only one
measurement.

The row of the panel is called **Prompt**, and it says what the window
is: `41,834 tok (77.5% of 54K window)`.  The number of the panel and
the number of the log are the same number — only the way they are
written differs.

The switches above turn the **log** off.  They do not turn the panel
off: an operator who does not want the size of the prompt in the log
file still wants to see it while the agent works.

---

## 13. The process monitor

The process monitor — `core/proc` — writes to the log under the
**DEBUG** level, and under no other level.

It is a library: it never configures the logging, it never adds a
handler, and it never writes a record above the DEBUG level.  The
records are found when the operator asks for them:

```bash
python agent-torvalds.py --no-tui --log-level DEBUG
```

What is written is the shape of the tree of the agent, the cost of the
sample, the warnings of the snapshot, and the state of the machine.
The pane of the processes shows the same numbers; the log carries them
when the pane is not on the screen.

Nothing is written at the INFO level: the pane reads the tree every
second, and a line per sample would drown the log of the agent.

---

## 14. What is not in the log

The log carries the history of the agent.  It does not carry the trace
of the work of the libraries it uses.

`markdown-it-py` — the parser that `rich` uses to render the markdown of
the document pane — writes a DEBUG line for **every block rule it
tries**:

```
entering fence: StateBlock(line=15,level=2,tokens=18), 15, 52, False
entering blockquote: StateBlock(line=15,level=2,tokens=18), 15, 52, False
```

The TUI renders the document pane on **every frame** — 15 a second — and
the markdown is parsed on every render.  With the root logger at the
level of `--log-level`, those lines went into the file and into the
stderr of the terminal: 759,598 of 776,554 lines of the log of the
user were `entering` lines, and the log rotated every minute.

The level of the `markdown_it` logger tree is therefore lowered to
**`WARNING`**.  The parent covers every child — `markdown_it.rules_block.*`
— and the failures of the parser are still reported.

**The level of the root logger is not touched.**  `--log-level DEBUG`
still writes the debug of the agent; only the debug of the parser is
gone.

`httpx` — the HTTP client under the model server — is lowered as well.
It writes one INFO line for every request, and the agent makes a
request for every call to the model, so that line was in the log at the
**default** level, with no flag asked for.

The list of the lowered loggers is `THIRD_PARTY_LOGGERS` in
`components/third_party_logging.py`, and the helper that lowers them is
`quiet_third_party_loggers()` — called by `configure_logging()` in both
orchestrators.

### The level of the libraries

The level is a **setting of the configuration file**:

```toml
[logging]
third_party_level = "WARNING"
```

`DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`.  The environment
variable `TORVALDS_LOG_THIRD_PARTY_LEVEL` overrides the file.

The user raises it when a third-party library is the thing being
debugged — `TORVALDS_LOG_THIRD_PARTY_LEVEL=DEBUG` brings the trace of
the parser back for one run.

The level of the libraries is **never more verbose than the level of
the agent**.  The cap is not a nicety: the level of a parent does not
filter the records that reach it, so a library left at `WARNING` would
print its warnings under `--log-level ERROR`.  The libraries never speak
louder than the agent itself.

`llama_index` is **not** lowered.  Its loggers describe the workflow of
the agent, and they are what the user reads when the agent
misbehaves.

---

## 15. The timestamp of the log

Every line of the log carries the date and the time of the record:

```
2026-12-05T23:40:45+0200 [INFO] components.file_logging: the log file was rotated
```

The timestamp is **ISO 8601**, in the **local time of the machine**, with
the **offset**.  The offset is what makes it unambiguous: without it the
same instant is three different strings on three machines, and the hour
that happens twice a year — when the clocks go back — is written twice
with the same string, an hour apart.

The timestamp is the moment the **record was made**, not the moment it was
written.  A record that waits in a queue keeps the moment it was created.

### The ways it can be written

| value | the timestamp | when |
|---|---|---|
| `local` | `2026-12-05T23:40:45+0200` | **the default** — the time of the operator, with the offset |
| `utc` | `2026-12-05T21:40:45Z` | one zone for every machine; the log of two machines joins |
| `epoch` | `1796506845.028658` | the smallest and the fastest; for a machine that reads the log |
| `none` | — | no timestamp at all; the log is 24 % smaller |

It is a **setting of the configuration file**:

```toml
[logging]
timestamp = "local"
```

The environment variable `TORVALDS_LOG_TIMESTAMP` overrides the file, and
the flag `--log-timestamp` overrides both:

```bash
torvalds --log-timestamp utc
```

A value that is not one of the four **degrades** to `local` and says so in
the log: the timestamp is how the log *looks*, and a log that does not look
the way the operator asked for is better than an agent that does not start.

### The cost

The timestamp is 24 bytes of a 99-character line — a quarter of the log —
and 2.40 MB of every 10 MB generation.  The offset costs **one byte more**
per line.  The measurement is in `investigate/log-timestamp/`.

### The log of the TUI

While the TUI is up, the log goes into a file and never onto the screen
(§8).  That file carries the **same line** as the stderr — the date, the
time, the level and the name of the logger.  It did not, until the
formatter was given to the handler of the file: without it the standard
library wrote the message and nothing else, and the log of the TUI could
not be read at all.
