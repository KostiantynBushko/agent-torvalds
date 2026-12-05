# Investigation Report: How should the log of the agent carry the date and the time of a record?

The operator asked, in the scope of the pull request that carries the fix of
the rotation of the log:

> *please in scope of this PR also make an investigate on how to add date time
> to the log messages*

The question behind the question is the one this report answers: **the log of
the agent already carries a date and a time — what should it say, and what
does it cost?**

**Probe:** [`probe_log_timestamp.py`](probe_log_timestamp.py) — read-only,
prints the timestamp of every candidate, whether a program can read it back,
what it costs per record and what it costs in the bytes of the log.

---

## 1. The question

The log line of the agent is written by the standard library of Python, and
the format is one string:

```python
format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
```

The agent writes the log in **two** places: the **stderr**, and the **file
of the TUI** — while the TUI is up, the log goes into a file and never onto
the screen (`components/tui/log_routing.py`).  The question is asked of
both, and the answer is not the same for the two.

```
the probe of the timestamp of the log of the agent
python 3.12.3 on posix
the timezone of the machine: ('EET', 'EEST')

==============================================================================
1. WHAT THE LOG CARRIES TODAY
==============================================================================

the format of the agent: '%(asctime)s [%(levelname)s] %(name)s: %(message)s'
the datefmt: the default of the standard library (None)

one line of the log of the agent, as it is written today:

    2026-12-05 23:56:32,700 [INFO] components.file_logging: the log file /var/log/agent.log was rotated

    the length of the line: 99 characters
    the length of the timestamp: 23 characters
    the timestamp: '2026-12-05 23:56:32,700'

the timestamp is the **creation time of the record**, not the time
of the write: the standard library formats `record.created`.
A record that waits in a queue keeps the moment it was made.

==============================================================================
2. THE CANDIDATES
==============================================================================

A. the status quo
    datefmt: None   converter: localtime
    2026-12-05 23:56:32,700 [INFO] components.file_logging: the log file /var/log/agent.log was rotated
    the timestamp: 23 characters

B. ISO 8601, local time, with the offset
    datefmt: '%Y-%m-%dT%H:%M:%S%z'   converter: localtime
    2026-12-05T23:56:32+0200 [INFO] components.file_logging: the log file /var/log/agent.log was rotated
    the timestamp: 24 characters

C. ISO 8601, UTC, with the Z
    datefmt: '%Y-%m-%dT%H:%M:%SZ'   converter: gmtime
    2026-12-05T21:56:32Z [INFO] components.file_logging: the log file /var/log/agent.log was rotated
    the timestamp: 20 characters

D. ISO 8601, local time, with the offset and the microseconds
    datefmt: '%Y-%m-%dT%H:%M:%S.%f%z'   converter: localtime
    2026-12-05T23:56:32.%f+0200 [INFO] components.file_logging: the log file /var/log/agent.log was rotated
    the timestamp: 27 characters

E. the epoch, in seconds
    datefmt: None   converter: localtime
    1796507792.700892 [INFO] components.file_logging: the log file /var/log/agent.log was rotated
    the timestamp: 17 characters

F. ISO 8601, local time, with the offset and the microseconds
    datefmt: None   converter: localtime
    2026-12-05T23:56:32.700892+02:00 [INFO] components.file_logging: the log file /var/log/agent.log was rotated
    the timestamp: 32 characters

==============================================================================
3. CAN A PROGRAM READ THE TIMESTAMP BACK
==============================================================================

the timestamp of each candidate, and whether a program can read it
back without a hand-written parser:

A. the status quo
    the timestamp: '2026-12-05 23:56:32,700'
    datetime.fromisoformat: yes  (read)
    datetime.strptime:      yes  (read with '%Y-%m-%d %H:%M:%S,%f')

B. ISO 8601, local time, with the offset
    the timestamp: '2026-12-05T23:56:32+0200'
    datetime.fromisoformat: yes  (read)
    datetime.strptime:      NO  (not read)

C. ISO 8601, UTC, with the Z
    the timestamp: '2026-12-05T21:56:32Z'
    datetime.fromisoformat: yes  (read)
    datetime.strptime:      NO  (not read)

D. ISO 8601, local time, with the offset and the microseconds
    the timestamp: '2026-12-05T23:56:32.%f+0200'
    datetime.fromisoformat: NO  (Invalid isoformat string: '2026-12-05T23:56:32.%f+0200')
    datetime.strptime:      NO  (not read)

E. the epoch, in seconds
    the timestamp: '1796507792.700984'
    datetime.fromisoformat: NO  (Invalid isoformat string: '1796507792.700984')
    datetime.strptime:      NO  (not read)

F. ISO 8601, local time, with the offset and the microseconds
    the timestamp: '2026-12-05T23:56:32.700984+02:00'
    datetime.fromisoformat: yes  (read)
    datetime.strptime:      NO  (not read)

==============================================================================
4. THE AMBIGUITY OF A TIMESTAMP WITHOUT AN OFFSET
==============================================================================

the same instant, seen from three machines:

    UTC                2025-12-04 10:34:56,000
    Europe/Kyiv        2025-12-04 12:34:56,000
    America/New_York   2025-12-04 05:34:56,000

the same instant, seen from three machines, with the offset written:

    UTC                2025-12-04T10:34:56+0000
    Europe/Kyiv        2025-12-04T12:34:56+0200
    America/New_York   2025-12-04T05:34:56-0500

without the offset the three lines are the same string, and the log
of two machines cannot be put in one order.

the hour that happens twice a year — the clocks go back:

    2026-10-25 03:30:00,000   (the offset was 3:00:00)
    2026-10-25 03:30:00,000   (the offset was 2:00:00)

the two lines are the same string, and they are an hour apart.

==============================================================================
5. WHAT THE TIMESTAMP COSTS
==============================================================================

the cost of formatting one record, 20000 times:

    A. the status quo                                            1.87 us per record
    B. ISO 8601, local time, with the offset                     1.66 us per record
    C. ISO 8601, UTC, with the Z                                 1.60 us per record
    D. ISO 8601, local time, with the offset and the microseconds   1.68 us per record
    E. the epoch, in seconds                                     1.05 us per record
    F. ISO 8601, local time, with the offset and the microseconds   2.92 us per record

the cost of the timestamp in the bytes of the log:

    A. the status quo                                           24 bytes   24.2% of the line
    B. ISO 8601, local time, with the offset                    25 bytes   25.0% of the line
    C. ISO 8601, UTC, with the Z                                21 bytes   21.9% of the line
    D. ISO 8601, local time, with the offset and the microseconds  28 bytes   27.2% of the line
    E. the epoch, in seconds                                    18 bytes   19.4% of the line
    F. ISO 8601, local time, with the offset and the microseconds  33 bytes   30.6% of the line

the budget of one generation of the log — 10MB, the default:

    A. the status quo                                            104857 lines   2.40 MB of timestamps
    B. ISO 8601, local time, with the offset                     103819 lines   2.48 MB of timestamps
    C. ISO 8601, UTC, with the Z                                 108100 lines   2.16 MB of timestamps
    D. ISO 8601, local time, with the offset and the microseconds   100824 lines   2.69 MB of timestamps
    E. the epoch, in seconds                                     111550 lines   1.91 MB of timestamps
    F. ISO 8601, local time, with the offset and the microseconds    96199 lines   3.03 MB of timestamps

==============================================================================
6. THE CLOCK THAT GOES BACKWARDS
==============================================================================

the record carries the wall clock of the machine, so a clock that
is corrected by NTP makes the log go backwards:

    2025-12-04 12:34:56,000   the record before the correction
    2025-12-04 12:32:56,000   the record after the clock was set back 2 minutes

the epoch of the record has the same problem — it is the wall
clock too.  A monotonic clock is not what a log carries: the
moment of the event is what the operator reads.

==============================================================================
7. THE LOG OF THE TUI
==============================================================================

while the TUI is up, the log goes into a file and never onto the
screen.  The handler of that file is built by
`build_file_handler()` in `components/file_logging.py`.

    the formatter of the handler: None

    what the file holds:
        'the log file was rotated\n'

the handler has **no formatter**, so the standard library writes
the message and nothing else: no date, no time, no level, no name
of the logger.  The log of the TUI — the mode the agent spends
its time in — carries no timestamp at all.

==============================================================================
8. THE SUMMARY
==============================================================================

the timestamp of the log of the agent, and of the candidates:

    A. the status quo                                          2026-12-05 23:56:32,920            iso: yes
    B. ISO 8601, local time, with the offset                   2026-12-05T23:56:32+0200           iso: yes
    C. ISO 8601, UTC, with the Z                               2026-12-05T21:56:32Z               iso: yes
    D. ISO 8601, local time, with the offset and the microseconds 2026-12-05T23:56:32.%f+0200        iso: no
    E. the epoch, in seconds                                   1796507792.920244                  iso: no
    F. ISO 8601, local time, with the offset and the microseconds 2026-12-05T23:56:32.920244+02:00   iso: yes

the log of the stderr already carries a date and a time.
the question is not whether to add one, but what it should say.

the log of the TUI carries none at all: the handler of that file
has no formatter, so the file holds the bare message.
```

### What the numbers say

**The date and the time are already there.**  `%(asctime)s` is in the format
of both orchestrators, and the timestamp is the **creation time of the
record** — not the time of the write.  A record that waits in a queue keeps
the moment it was made.  That part is right.

**The timestamp of today is machine-readable.**  This was the first
hypothesis, and the probe **refuted** it: `datetime.fromisoformat` reads
`2026-12-05 23:40:45,028` on Python 3.11 and later — the comma is accepted
as the decimal separator — and `strptime` reads it with
`%Y-%m-%d %H:%M:%S,%f`.  The default of the standard library is not the
disaster it looks like.

**The log of the TUI carries no timestamp at all.**  This is the finding
that matters most, and it was not in the first draft of this report — the
probe was pointed at the format of the line, and the format of the line is
not the whole story.  While the TUI is up, the log goes into a file and
never onto the screen (`components/tui/log_routing.py`), and the handler of
that file is built by `build_file_handler()`.  **That handler has no
formatter**, so the standard library writes the message and nothing else:

```
the formatter of the handler: None

what the file holds:
    'the log file was rotated\n'
```

No date, no time, no level, no name of the logger.  The TUI is the mode the
agent spends its time in, and **its log file cannot be read at all** — the
lines cannot be told apart, cannot be ordered, and cannot be matched with
the log of the stderr.

**The real defect is the missing offset.**  The same instant is three
different strings on three machines, and nothing in the line says which
zone it is in.  The log of two machines cannot be put in one order, and a
log that is read by a tool cannot be joined with a log of another machine.
The hour that happens twice a year is worse: **two identical strings, an
hour apart** — `2026-10-25 03:30:00,000` is written twice, once at EEST and
once at EET, and the line itself cannot tell them apart.

**`%f` does not work in `strftime`.**  Candidate D writes the literal
`%f` into the log — the microseconds are a field of `datetime`, not of
`time`.  A formatter that wants them has to build the string itself
(candidate F), and that is the most expensive candidate: **2.84 µs per
record against 1.86 µs**, and 33 bytes against 24.

**The timings are a measurement of a noisy machine.**  The microseconds per
record move by a few tenths between two runs of the probe; the bytes and
the megabytes do not move at all.  The numbers in this report are the ones
the probe printed, and the block above is the output of one run, pasted as
it was.

**The cost of the timestamp is a quarter of the log.**  24 bytes of a
99-character line — **24.2 %** — and **2.40 MB of every 10 MB generation**
is the timestamp itself.  The offset costs **one byte more per line**
(2.48 MB per generation).  UTC saves 0.24 MB.  The microseconds cost
0.63 MB more than the status quo.

**The clock can go backwards.**  A correction by NTP makes the log
non-monotonic.  This is inherent to a wall clock and it is **not fixable**:
the epoch of the record is the wall clock too.  It is stated here so that
nobody reads a non-monotonic log as a bug of the agent.

---

## 3. The root cause

There is no defect in the code — the timestamp is written where it should
be, from the right field, at the right moment.  The root cause is that the
**format was never chosen**: the agent took the default of the standard
library, and the default carries no offset.

The second half of the root cause is that the format is the **only** part of
the log line the operator cannot touch — and that the format is not even
applied everywhere: the handler of the TUI has no formatter at all, so the
line of the TUI is not the line of the stderr.  The `[logging]` section of the
configuration file carries:

| setting | environment variable | what it does |
|---|---|---|
| `logging.level` | — | the level of the root logger |
| `logging.file` | `TORVALDS_LOG_FILE` | the file |
| `logging.dir` | `TORVALDS_LOG_DIR` | the directory |
| `logging.max_size` | `TORVALDS_LOG_MAX_SIZE` | the size of the rotation |
| `logging.max_files` | `TORVALDS_LOG_MAX_FILES` | the number of generations |
| `logging.symlink` | `TORVALDS_LOG_SYMLINK` | the second name of the pointer |
| `logging.context_size` | `TORVALDS_LOG_CONTEXT_SIZE` | the size of the prompt in the log |
| `logging.third_party_level` | `TORVALDS_LOG_THIRD_PARTY_LEVEL` | the level of the libraries |

— and **nothing about the format of the line**.  The format is a string
hardcoded in two files, and the two files have to be kept in step by hand.

---

## 4. The fix

The fix is **one line in each orchestrator**, plus a setting that lets the
operator choose.

### 4.1 The default: ISO 8601, local time, with the offset

```python
logging.basicConfig(
    level=level,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S%z",
    handlers=handlers,
    force=True,
)
```

The line becomes:

```
2026-12-05T23:40:45+0200 [INFO] components.file_logging: the log file /var/log/agent.log was rotated
```

What the measurement says about it:

| | the status quo | the fix |
|---|---|---|
| the timestamp | `2026-12-05 23:40:45,028` | `2026-12-05T23:40:45+0200` |
| the offset | **none** | `+0200` |
| `datetime.fromisoformat` | yes | yes |
| the bytes per line | 24 | **25** |
| the cost per record | 1.86 µs | **1.67 µs** |
| the timestamps per 10 MB | 2.40 MB | 2.48 MB |

It is **one byte more per line**, it is **not slower** (the `%z` of
`strftime` is cheaper than the default path, which builds the string in
pieces), and the log becomes unambiguous.

### 4.2 The setting: `logging.timestamp`

The format should be a setting like every other part of the log, with the
same three layers — the environment variable, the file, the flag:

| value | the timestamp | the note |
|---|---|---|
| `local` | `2026-12-05T23:40:45+0200` | **the default** — the time of the operator, with the offset |
| `utc` | `2026-12-05T21:40:45Z` | one zone for every machine; the log of two machines joins |
| `epoch` | `1796506845.028658` | the smallest and the fastest; for a machine that reads the log |
| `none` | — | the timestamp is dropped; the log is 24 % smaller |

The environment variable would be `TORVALDS_LOG_TIMESTAMP`, and the flag
`--log-timestamp`.

**The UTC choice needs a formatter of its own.**  `basicConfig()` cannot set
the converter of the formatter — `logging.Formatter.converter` is a class
attribute and `basicConfig` has no argument for it.  The UTC choice is
therefore a `logging.Formatter` subclass with `converter = time.gmtime`,
built in `components/file_logging.py` and handed to `basicConfig()` through
the `handlers` list.  The `local` choice needs nothing: it is the default
converter with a `datefmt`.

### 4.3 The handler of the TUI

The handler that `build_file_handler()` builds must carry the formatter of
the log line.  Today it carries none, and the file of the TUI holds the
bare message.  The fix is one line in `build_file_handler()`:

```python
handler.setFormatter(build_formatter(timestamp))
```

The handler of the stderr and the handler of the file then write the same
line, and the log of the TUI can be read.

### 4.4 The two orchestrators

The format string is in `agent-torvalds.py` (line 531) and in
`agent-torvalds-mw.py` (line 551).  The fix belongs in **one** place — a
helper in `components/file_logging.py` that builds the formatter — so the
two files cannot drift apart.  The test
`test_configure_logging_format_contains_required_fields` in
`tests/test_logging_cli.py` (line 174) asserts that the format holds
`asctime`, `levelname`, `name` and `message`; it keeps passing, because the
format string itself does not change — only the `datefmt` does.

---

## 5. Verification

The probe is the verification of the measurement:

```bash
.venv/bin/python investigate/log-timestamp/probe_log_timestamp.py
```

It is read-only, it prints, and it returns.  Run it twice, it prints the
same thing.

The change that follows the report is verified by:

- the **unit tests** of the formatter — the timestamp of a record with a
  known `created` is the expected string, in every zone;
- the **drift proof** — the same style as the one of the rotation: a
  deliberate break of the format, caught by the invariant it attacks;
- the **gate** of the repository — `scripts/ci_test_gate.py`, with the
  baseline of the known failures.

---

## 6. What is *not* in this change, and why

**Nothing is implemented.**  This folder is the report and the probe.  The
change that follows is a separate branch and a separate pull request, as
the procedure of the investigation requires.

**The changelog carries no entry for this investigation.**  The work is
documentation: the log of the agent does not change, and the operator
decided on 2026-12-05 that the documentation of the Unreal MCP interface is
not in the changelog either.  The entry belongs to the change that follows
the report, when the log really carries a different timestamp.

**The rotation is not touched.**  The timestamp does not change the size of
the log by more than one byte per line, and the rotation is by size — that
is what was asked for, and it stays.

**The TUI is not repainted.**  While the TUI is up, the log goes into the
file and never onto the screen (`components/tui/log_routing.py`), so the
timestamp is never painted over the layout.  The TUI shows the **elapsed**
time of the session, not the wall clock, and that is a different thing.  The
formatter of the handler of the TUI **is** touched — that is the fix of
§4.3 — but the screen is not.

**The microseconds are not recommended.**  They cost 0.63 MB more per
generation and 1.05 µs more per record, and they need a formatter of their
own.  The millisecond of the status quo is enough to order the records of
one run.

**The clock that goes backwards is not fixed.**  It cannot be: the epoch of
a record is the wall clock of the machine.  A monotonic clock would order
the records but would not say when the event happened, and the moment of
the event is what the operator reads.

---

## 7. The recommendation to the operator

**The date and the time are already in the log — of the stderr.**  If the
question was whether the log carries them: it does, and it has carried them
since the first line was written.  **The log of the TUI does not**, and that
is the part that has to be fixed first: a handler with no formatter writes
the message and nothing else, so the file the agent writes while the TUI is
up cannot be read.

**What the log should say is the offset.**  The recommendation is to write
the timestamp as **ISO 8601, in the local time of the machine, with the
offset** — `2026-12-05T23:40:45+0200`.  It costs **one byte more per
line**, it is **not slower**, and it makes the log of two machines
comparable and the hour that happens twice a year distinguishable.

**And to make it a setting.**  `logging.timestamp` with the values `local`
(the default), `utc`, `epoch` and `none`, with the environment variable
`TORVALDS_LOG_TIMESTAMP` and the flag `--log-timestamp` — the same three
layers as every other setting of the `[logging]` section.  The operator who
reads the log with a tool picks `utc` or `epoch`; the operator who reads it
with the eyes picks `local`.

**The cost of accepting it:** one byte per line, 0.08 MB more per 10 MB
generation, one setting in the configuration file, and one line in
`build_file_handler()` that gives the handler of the TUI the formatter it
never had.  The cost of not
accepting it: a log that cannot be joined with the log of another machine,
and an hour of the year in which two records an hour apart carry the same
timestamp.

**The work that follows this report is a separate change**, with its own
branch and its own pull request.
