# Proposal: the process monitor — `core/proc`

## 1. The problem

The agent runs commands. It starts a shell, the shell starts a program,
the program starts a program of its own. Nothing in the project knows
what that costs:

* **The agent itself** — the CPU and the memory of the process the
  operator is talking to are never measured. The only thing the project
  knows about the machine comes from
  `toolkits/linux-toolkit/operations.py::get_system_info()`, which
  answers "how is the machine doing" by **starting four processes**
  (`uname -a`, `lscpu`, `free -h`, `df -h`) — it pays for the answer it
  gives.
* **The children** — the process the agent starts, and the process that
  the process starts, are counted nowhere. A tool that runs for ninety
  seconds and eats two gigabytes leaves no trace.
* **The tree** — the project already knows how to walk a process tree
  (`_descendants()` in the linux toolkit), but it does it by **scanning
  all of `/proc`** (8–13 ms on the machine of the operator, ≈480
  processes) and it does it only to kill it.

The kernel already has every answer in `/proc`. What is missing is a
module that reads it — once, in one place, with an interface that says
plainly what each number means.

## 2. The goal

A module at `core/proc` that:

* reads the **CPU**, the **memory**, the **I/O** and the **state** of a
  process, and of the **child processes** below it;
* counts the children **with** the process — the total of the tree is
  the total of the agent and of everything it started;
* says **what each number means**, and says when it does not know one;
* costs **less than a millisecond** for the tree of the agent, so that a
  panel can show it once a second.

The evidence for every claim in this proposal is in
`investigate/process-monitoring/INVESTIGATION_REPORT.md`, and the probe
that produced it is
`investigate/process-monitoring/probe_proc_capabilities.py`.

## 3. What the kernel gives

| the question | the file | the note |
|---|---|---|
| who is it, what is its state, how much CPU has it burned | `/proc/<pid>/stat` | the CPU is in **clock ticks** (`CLOCK_TCK = 100` here) and is cumulative |
| how much memory does it hold | `/proc/<pid>/status` | `VmRSS`, `VmHWM`, `RssAnon`, `RssFile`, `RssShmem` — in **kibibytes**, separated by a **tab** |
| how much of that memory is its own | `/proc/<pid>/smaps_rollup` | `Pss` — the truthful share; **refused** for another user |
| what did it read and write | `/proc/<pid>/io` | bytes and characters; **refused** for another user |
| what did it start | `/proc/<pid>/task/<tid>/children` | **one file per thread**; `/proc/<pid>/children` does **not** exist on this kernel |
| how many threads does it have | `/proc/<pid>/status` | `Threads` |
| how often did it wait | `/proc/<pid>/status` | `voluntary_ctxt_switches`, `nonvoluntary_ctxt_switches` |
| what is the machine doing | `/proc/stat`, `/proc/meminfo`, `/proc/loadavg` | the CPU of the machine is a difference of two samples, like the CPU of a process |

Three findings shape the interface, and they are the reason a naive
reading of `/proc` is wrong:

1. **A percentage needs two samples.** The kernel counts the CPU in
   cumulative ticks. A process that has just been read has a number of
   ticks and no percentage. The interface must make the difference
   visible instead of inventing a zero.
2. **The sum of the RSS of a tree is not the memory of the tree.** Two
   processes that share the same interpreter counted **19 540 kB** of RSS
   and **7 393 kB** of PSS — the sum overstates the truth by a factor of
   **2.6**, because every process counts the shared pages in full. Both
   numbers have to be carried, and the interface has to say which is
   which.
3. **The tree is a forest.** When a process dies, the kernel gives its
   children to the nearest subreaper (`systemd --user`, pid 5540 on the
   machine of the operator) — the child lives on, it keeps its memory and
   its CPU, and it is **no longer below the process that started it**. A
   monitor that reads the tree from the kernel at every sample loses the
   child at the moment its parent dies — which is exactly the child that
   keeps working.

## 4. The module

### 4.1 The place

```
core/
├── __init__.py            the package of the runtime core of the agent
└── proc/
    ├── __init__.py        the public interface — the only module a caller imports
    ├── model.py           the data: what a sample holds
    ├── reader.py          the reading of the files under /proc — and the seam
    ├── monitor.py         the tree, the two samples, the differences
    ├── system.py          the machine: /proc/stat, /proc/meminfo, /proc/loadavg
    ├── README.md          the module, and the two numbers of the memory
    ├── py.typed
    └── tests/             the tests of the module
```

### 4.1.1 The seam

The module is built on a **seam**, so that the backend can be replaced
without the semantics being rewritten:

* `reader.py` holds the **protocol** — `ProcessReader` — and the
  **reference backend**, `ProcfsReader`, which reads `/proc`;
* the reader returns **raw facts** and never an interpretation: it
  does not compute a share, does not total a tree, does not decide
  what a zombie means;
* a field that could not be read is `None`, and its name is in the
  `unreadable` of the record — the reader never invents a zero;
* the model, the monitor and the machine are written against the
  protocol, not against the reader.

A backend that is built in another language — in C++, for example —
replaces the reader and nothing else.  The seam is what makes the
choice of the backend a decision that can be taken later.

The rules the module keeps, taken from the rules the project already
keeps for the half of a toolkit that is a library:

* **No LlamaIndex import.** The module is a plain Python library, and
  any application — with or without an agent framework — can use it.
* **No path of the machine is written down.** The root of `/proc` is a
  **parameter** with the default `/proc`; it is never a literal in the
  source. The rule the project enforces on the source is the rule the
  module follows by construction.
* **The root of `/proc` is a parameter** — which is also what makes the
  module testable: the tests read a **synthetic** `/proc` that is a
  directory of files, and they never start a process to do it.

`core/proc/tests/` has to be added to the `testpaths` of `pytest.ini`,
the way the tests of the toolkits are.

### 4.2 The interface

```python
from core.proc import ProcessMonitor, read_system

monitor = ProcessMonitor(root_pid=None)      # None — the calling process
snapshot = monitor.sample()

print(snapshot.total.cpu.percent)             # 12.5 — percent of ONE core
print(snapshot.total.memory.pss_bytes)        # the truthful total of the tree
print(snapshot.total.memory.rss_bytes)        # the cheap total — it double counts
print(len(snapshot.processes))                # the process and its children
print(snapshot.total.thread_count)            # the threads of the whole tree

for process in snapshot.processes:
    print(process.pid, process.name, process.state, process.cpu.percent)
```

The data:

```python
@dataclass(frozen=True)
class CpuUsage:
    utime_ticks: int
    stime_ticks: int
    total_ticks: int
    percent: Optional[float]          # percent of ONE core; None before the second sample
    percent_of_machine: Optional[float]
    start_time_ticks: int             # half of the identity of the process


@dataclass(frozen=True)
class MemoryUsage:
    rss_bytes: Optional[int]
    pss_bytes: Optional[int]          # the share that is really its own
    vsz_bytes: Optional[int]
    hwm_bytes: Optional[int]          # the high water mark
    swap_bytes: Optional[int]
    anon_bytes: Optional[int]
    file_bytes: Optional[int]
    shmem_bytes: Optional[int]


@dataclass(frozen=True)
class IoCounters:
    read_bytes: Optional[int]
    write_bytes: Optional[int]
    read_chars: Optional[int]
    write_chars: Optional[int]


@dataclass(frozen=True)
class ProcessSample:
    pid: int
    ppid: int
    name: str                          # the command — the kernel truncates it to 15 characters
    cmdline: str                       # the whole command line, NUL-separated in the kernel
    state: str                         # R, S, D, Z, T …
    uid: Optional[int]
    gid: Optional[int]
    threads: int
    cpu: CpuUsage
    memory: MemoryUsage
    io: IoCounters
    voluntary_switches: Optional[int]
    involuntary_switches: Optional[int]
    depth: int                         # 0 is the root of the tree
    children: Tuple[int, ...]
    reparented: bool                   # it was below a process that died
    exited: bool                       # it was seen and is gone now
    complete: bool                     # every field could be read


@dataclass(frozen=True)
class Totals:
    cpu: CpuUsage
    memory: MemoryUsage
    io: IoCounters
    process_count: int
    thread_count: int


@dataclass(frozen=True)
class TreeSnapshot:
    taken_at: float                    # the monotonic clock
    wall_time: float
    root_pid: int
    processes: Tuple[ProcessSample, ...]   # depth first, the root first
    total: Totals
    duration_ms: float                 # what the sample cost
    warnings: Tuple[str, ...]          # what could not be read
    warm: bool                         # the CPU of this sample is a real number
```

The monitor:

```python
class ProcessMonitor:
    def __init__(
        self,
        root_pid: Optional[int] = None,       # None — this process
        *,
        proc_root: Path = Path("/proc"),
        include_io: bool = True,
        include_pss: bool = True,
    ) -> None: ...

    def sample(self) -> TreeSnapshot: ...
    def sample_process(self, pid: int) -> Optional[ProcessSample]: ...
    def children(self, pid: int) -> List[int]: ...
    def track(self, pid: int) -> None: ...      # hold on to a pid that left the tree
    def untrack(self, pid: int) -> None: ...
    def reset(self) -> None: ...                # the next sample has no percentage
    def stream(self, interval: float = 1.0) -> Iterator[TreeSnapshot]: ...
```

And the machine:

```python
@dataclass(frozen=True)
class SystemSample:
    cpu_percent: Optional[float]
    cpu_count: int
    load_average: Tuple[float, float, float]
    memory_total_bytes: int
    memory_available_bytes: int
    memory_used_bytes: int
    swap_total_bytes: int
    swap_used_bytes: int
    uptime_seconds: float


def read_system(proc_root: Path = Path("/proc")) -> SystemSample: ...
```

### 4.3 The rules the interface keeps

These are the semantics, and they are the reason the interface looks the
way it does.

1. **A percentage needs two samples.** The first sample of a monitor has
   `percent = None` and `warm = False`. The module never invents a zero
   for a number it does not have.
2. **One core is 100 %.** The convention of `ps` and of `top`. A process
   that uses two cores fully reads 200 %. `percent_of_machine` is the
   same number divided by the number of the cores.
3. **The children of a process are the union of the children files of its
   threads.** A child that a worker thread started is a child.
4. **A process that was a descendant and is still alive stays in the
   tree**, marked `reparented = True`. Its resource is the resource of
   the agent, and the kernel moved it — the module does not.
5. **A process that is gone is reported one last time**, with
   `exited = True` and the numbers it had. A command that ran and ended
   still shows what it cost.
6. **The identity of a process is `(pid, start_time_ticks)`.** A pid that
   is reused is a different process, and the sample of the old one is
   dropped rather than attributed to the new one.
7. **A zombie holds nothing.** Its memory is zero, it is left out of the
   memory total, and the CPU it burned before it died is still its own.
8. **A field that may not be read is `None`.** The sample carries
   `complete = False` and the snapshot carries a warning. The module
   never raises for a process it may not look into — it raises only when
   `/proc` itself is not there.
9. **The memory of a tree has two numbers.** `pss_bytes` is the truthful
   total; `rss_bytes` is the cheap one, and it is documented as counting
   the shared pages once per process.
10. **The total counts the children.** `snapshot.total` is the sum over
    the root **and** every descendant — measured: a shell with two busy
    children reads 200 %, exactly what `ps` says for the two of them.
11. **The threads are counted the way they run.** `thread_count` is
    the number of the threads of the root and of every descendant of it
    — the tasks the tree runs. A process that ended holds no thread: a
    zombie is dead and waits to be reaped, and a process that is
    reported one last time is gone. The threads it had are not among
    them.

### 4.4 What it costs

Measured on the machine of the operator (see the investigation report):

| | |
|---|---|
| one field (`stat`, `status`, `statm`, `io`) | 0.005 – 0.008 ms |
| one field (`smaps_rollup`) | 0.059 ms |
| the tree of a process, through the children files | 0.016 ms |
| a scan of the whole of `/proc` (≈480 processes) | 8–13 ms |

A sample of the tree of the agent costs **well under a millisecond**, even
with the PSS of every process in it. A panel that refreshes once a second
spends nothing measurable on it — and the module does **not** scan
`/proc`, it walks the children files.

## 5. Where it is used

The module is a library; it has no consumer of its own in the first
change. The consumers that follow, each on its own branch:

* **`toolkits/linux-toolkit/operations.py::_descendants()`** — the scan of
  all of `/proc` becomes a walk of the children files: 8–13 ms becomes
  0.016 ms, and the tree stops being a scan that catches whatever
  happens to run at that moment.
* **`get_system_info()`** — the four processes it starts to describe the
  machine become four reads of `/proc/stat`, `/proc/meminfo` and
  `/proc/loadavg`.
* **The panel of the TUI** — a row that shows the CPU and the memory of
  the agent and of its children. The TUI has its own branches in this
  project, and the panel is a change of its own.

## 6. The risks

| the risk | the answer |
|---|---|
| a process that is born and dies between two samples is invisible | the monitor keeps the last numbers of every process it has seen and reports it as `exited` — the cost of the command is still shown |
| the sum of the RSS overstates the memory of the tree | PSS is carried and is the default total; the two numbers are named for what they are, and the README says which is which |
| a process that detaches (`setsid`) leaves the tree for good | the module reports what it can see; `track(pid)` lets a caller hold on to a pid it knows about |
| the fields of another user are refused | `None` and a warning, never an exception; the sample says `complete = False` |
| the tree changes shape under the monitor | the edges that were seen are kept, and a process that moved is marked `reparented = True` |
| `smaps_rollup` walks the page tables | it is the truthful memory number, it is 0.059 ms, and it can be switched off with `include_pss=False` |

## 7. The plan

* **Phase 1 — the reading.** `model.py` and `reader.py`, with the tests
  that read a **synthetic** `/proc` (a directory of files): the fields
  that are separated by a tab, a command with spaces **and** brackets, a
  file that is not there, a file that is refused. Nothing else.
  **— done.**
* **Phase 2 — the monitor.** `monitor.py`: the tree through the children
  files, the two samples and the difference between them, the identity
  of a process, the re-parenting, the exited process.
  **— done.**
* **Phase 3 — the machine.** `system.py`: `/proc/stat`, `/proc/meminfo`,
  `/proc/loadavg`.
  **— done.**
* **Phase 4 — the consumers.** The linux toolkit on its own branch.
  **— not in this change.**  The panel of the TUI is the consumer that
  came first, and it is in this branch.

The gate of the project is `python scripts/ci_test_gate.py`, and the new
tests are added to the `testpaths` of `pytest.ini`.

The tests of the module are of two kinds:

* **against a synthetic `/proc`** — the reader and the parser, with the
  values written down. They never start a process.
* **against a real tree** — a process that sleeps, a process that burns a
  core, a child that is re-parented. The CPU that is measured is compared
  with the CPU that `ps` reports, the way the probe compares them.

## 8. What is **not** in this change

* **No consumer.**  The module is a library, and it has no consumer of
  its own in this change.  The consumers that follow are in section 5,
  each on its own branch.
* **No third-party dependency.** `psutil` would do most of this — and it
  is not in `requirements.txt`; the module reads `/proc` itself, which is
  what the project asked for, and it keeps the dependency list as it is.
* **No panel.** The TUI is a change of its own.  The panel came later
  and it is in this branch now: the *Processes Monitoring* pane
  (`components/tui/process_view.py`), brought by `Ctrl+R`.  The module
  itself was not changed for it.
* **No change of the linux toolkit.** That is phase 4, on its own branch.

## 9. The questions for the operator

1. **The root of the tree.** The recommendation: the root is always a
   parameter, and `None` means "the process that calls". The alternative
   — a monitor that always watches itself — is simpler to call and
   cannot watch anything else.
2. **The toolkits.** May `toolkits/linux-toolkit` depend on `core/proc`?
   The toolkits are packages of their own, with their own
   `pyproject.toml`; a dependency from a toolkit to the core crosses that
   boundary. The recommendation: yes, because the process tree is read in
   one place — but the dependency has to be declared, not assumed.
3. **The panel.** Should the first consumer be the telemetry pane of the
   TUI, or a tool the agent can call? The recommendation: the telemetry
   pane — the agent has no use for its own CPU, and the operator has
   every use for it.
