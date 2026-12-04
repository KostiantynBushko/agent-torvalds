# `core.proc`

The process monitor — what the tree of the agent costs, and what the
machine it runs on is doing.

The module reads the process tree of a root process — the agent itself,
or any other process — and reports the **CPU**, the **memory**, the
**I/O** and the **state** of the process and of every process below it.

It is a **plain Python library**: no LlamaIndex import, no agent
framework, no third-party dependency.  Any application can use it.

## The interface

```python
from core.proc import ProcessMonitor, read_system

monitor = ProcessMonitor(root_pid=None)      # None — the calling process
snapshot = monitor.sample()

print(snapshot.total.cpu.percent)             # percent of ONE core
print(snapshot.total.memory.pss_bytes)        # the truthful total of the tree
print(snapshot.total.memory.rss_bytes)        # the cheap total — it double counts
print(len(snapshot.processes))                # the process and its children
print(snapshot.total.thread_count)            # the threads of the whole tree

for process in snapshot.processes:
    print(process.pid, process.name, process.state, process.cpu.percent)
```

The monitor:

| Member | What it does |
|---|---|
| `sample()` | reads the tree and reports what it costs |
| `sample_process(pid)` | reports one process, outside the accounting of the tree |
| `children(pid)` | the children of a process, the ones the kernel reports now |
| `track(pid)` / `untrack(pid)` | holds a process on to, whatever the kernel says about it |
| `reset()` | forgets the sample before, so that the next one has no share |
| `stream(interval)` | samples the tree over and over again |

The machine:

```python
from core.proc import read_system, SystemMonitor

sample = read_system()          # one read — the share of the CPU is None
monitor = SystemMonitor()        # keeps the sample before
print(monitor.sample().cpu_percent)
```

## The rules

These are the semantics, and they are the reason the interface looks the
way it does.

1. **A percentage needs two samples.**  The first sample of a monitor
   has `percent = None` and `warm = False`.  The module never invents a
   zero for a number it does not have.
2. **One core is 100 %.**  The convention of `ps` and of `top`.  A
   process that uses two cores fully reads 200 %.
3. **The children of a process are the union of the children files of
   its threads.**  A child that a worker thread started is a child.
4. **A process that was a descendant and is still alive stays in the
   tree**, marked `reparented = True`.  When a process dies the kernel
   gives its children to the nearest subreaper — the child lives on, it
   keeps its memory and its CPU, and it is **no longer below the
   process that started it**.  The module keeps the edges it has seen.
5. **A process that is gone is reported one last time**, with
   `exited = True` and the numbers it had.  A command that ran and
   ended still shows what it cost.
6. **The identity of a process is `(pid, start_time_ticks)`.**  A pid
   that the kernel gave to another process is a different process, and
   the sample of the old one is not attributed to the new one.
7. **A zombie holds nothing.**  Its memory is zero, it is left out of
   the memory total, and the CPU it burned before it died is still its
   own.
8. **A field that may not be read is `None`.**  The sample carries
   `complete = False` and the snapshot carries a warning.  The module
   never raises for a process it may not look into — it raises only when
   `/proc` itself is not there.
9. **The total counts the children.**  `snapshot.total` is the sum over
   the root **and** every descendant.
10. **The threads are counted the way they run.**  `thread_count` is
    the number of the threads of the root and of every descendant of it
    — the tasks the tree runs.  A process that ended holds no thread:
    a zombie is dead and waits to be reaped, and a process that is
    reported one last time is gone.  The threads it had are not among
    them.

## The two numbers of the memory

The tree has **two** memory numbers, and they are not the same number.

| | |
|---|---|
| `rss_bytes` | the **resident set** — the physical memory the process holds.  Cheap, exact for one process, and it **counts the shared pages once per process**.  Summed over a tree, it **overstates** the memory the tree holds: two processes that share the same interpreter counted 19 540 kB of RSS and 7 393 kB of PSS — a factor of **2.6**. |
| `pss_bytes` | the **proportional set size** — the share of the memory that is really the process's own.  The sum of the PSS over a tree **is** the memory the tree really holds.  It is ten times more expensive to read, and it is **refused** for the processes of another user. |

`pss_bytes` is the truthful total, and it is the default.  `rss_bytes` is
the cheap one, and it is carried because it is the one that is always
there.

The total of a number that one of the processes could not give is
`None` — a partial sum that is passed off as a total would be a lie —
and the warning of the snapshot says which process is missing what.

## The logging

The module writes under the **DEBUG** level, and no other.  It is a
**library**: it never configures the logging, never adds a handler.
The application decides the level: `python agent-torvalds.py --log-level DEBUG`.

* `core.proc.monitor` — the tree, the cost of the sample, the warnings
* `core.proc.reader` — the tree read, the processes gone, the fields unreadable
* `core.proc.system` — the machine: CPU, load, memory, swap

At INFO nothing is written: the pane reads the tree every second.

## The seam

The module is built on a **seam**, so that the backend can be replaced
without touching the semantics.

```
core/proc/
├── model.py      the data — the contract, backend-independent
├── reader.py     the seam: the ProcessReader protocol, and the
│                 ProcfsReader — the reference backend
├── monitor.py    the tree, the two samples, the differences
└── system.py     the machine
```

`ProcessReader` is the protocol every backend implements:

| Member | What it does |
|---|---|
| `read_process(pid)` | the facts of one process |
| `read_children(pid)` | the children of one process |
| `read_tree(root_pid)` | the facts of a process and of every descendant of it |
| `clock_ticks()` | the number of the ticks a second is worth |
| `cpu_count()` | the number of the processors of the machine |

The rules that keep the seam honest:

* the reader returns **raw facts** and never an interpretation — it
  does not compute a percentage, does not total a tree, does not
  decide what a zombie means;
* a field that could not be read is `None`, and its name is in
  `unreadable` — the reader never invents a zero.

The model, the monitor and the machine are written against the
protocol, so a backend that is built in another language replaces the
reader and nothing else.

## The cost

Measured on the machine of the operator (see
`investigate/process-monitoring/INVESTIGATION_REPORT.md`):

| | |
|---|---|
| one field (`stat`, `status`, `statm`, `io`) | 0.005 – 0.008 ms |
| one field (`smaps_rollup`) | 0.059 ms |
| the tree of a process, through the children files | 0.016 ms |
| a scan of the whole of `/proc` (≈480 processes) | 8–13 ms |

The module does **not** scan `/proc` — it walks the children files.  A
sample of the tree of the agent costs well under a millisecond, even
with the PSS of every process in it.

## The tests

The tests are of two kinds:

* **against a synthetic `/proc`** — the reader and the parsers, with
  the values written down.  They never start a process.  The root of
  `/proc` is a parameter, which is what makes this possible.
* **against a real tree** — a process that sleeps, a process that burns
  a core, a child that is re-parented.  The CPU that is measured is
  compared with the CPU that `ps` reports, the way the probe of the
  investigation compares them.

They live in `core/proc/tests/` and are part of the gate of the project.
