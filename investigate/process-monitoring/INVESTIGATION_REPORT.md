# Investigation: what `/proc` gives a process monitor

The question behind the feature: the agent has to know what it costs —
the CPU and the memory of the process it runs in, and the CPU and the
memory of the **child processes** it starts, counted with the process
itself.

This is the evidence the proposal
(`docs/proposals/process_monitoring.md`) stands on. Every number below was
measured on the machine of the operator with the probe that sits next to
this file:

```bash
python investigate/process-monitoring/probe_proc_capabilities.py
```

The probe is **read-only**. It starts a few processes of its own, so that
it has a tree to look at, and it ends them before it returns.

The machine of the measurement: Linux 7.0.0-44-generic, 20 cores,
Python 3.14.4, `CLOCK_TCK = 100`, page size 4096, cgroup v2 with the
`cpu` and `memory` controllers.

---

## 1. The children file lives under `task/`, not under the process

```
/proc/<pid>/children           exists: False
/pro/<pid>/task/<tid>/children exists: True
children of this process: [31974]
```

The first result is the one that matters. The list of children of a
process is **not** at `/proc/<pid>/children` on this kernel — it is at
`/proc/<pid>/task/<tid>/children`, **one file per thread**, and the file
of a thread holds the children that **that thread** started.

Two consequences for the design:

* The children of a **process** are the **union** of the files of all of
  its threads. A program that forks from a worker thread puts its child
  in the file of that worker thread, not in the file of the main thread.
* Reading the children of one process is a handful of small reads. It
  costs **0.016 ms** against **8–13 ms** for a scan of the whole of
  `/proc` (≈480 processes on this machine) — a difference of two orders
  of magnitude.

## 2. The CPU of a process agrees with `ps`

```
CLOCK_TCK = 100, ticks 49 -> 249, wall 2.000s
measured CPU = 100.0%   (one core is 100%)
ps says:
    PID %CPU COMMAND
  31975  100 python3
```

The kernel counts the CPU of a process in **clock ticks** — the sum of
the user time and the system time — and the ticks are cumulative. A
percentage is therefore a **difference between two samples**:

```
percent = (ticks₂ - ticks₁) / CLOCK_TCK / (seconds between the samples) × 100
```

The convention the kernel tools use is the one the module must use: **one
core is 100 %**, so a process that uses two cores fully reads 200 %. The
number of the cores of the machine is needed only for the "percent of the
machine" that a panel wants to show.

A process that uses no CPU at all still has ticks — they simply do not
grow. A process that has already died has no file to read.

## 3. Three ways of saying "memory", and how far apart they are

```
status VmRSS     : 75404 kB
status VmHWM     : 75404 kB
status RssAnon   : 68556 kB
rollup Rss       : 75404 kB
rollup Pss       : 69407 kB
rollup Swap      : 0 kB
statm resident   : 18855 pages = 75420 kB
```

`status`, `statm` and `smaps_rollup` agree on the resident set, and the
unit of `status` is **kibibytes** while the unit of `statm` is **pages** —
the parser has to know which is which.

The interesting number is **PSS**. Two processes that share the same
interpreter:

```
pid 31962: RSS = 9752 kB, PSS = 3695 kB
pid 31963: RSS = 9788 kB, PSS = 3698 kB
sum of RSS = 19540 kB, sum of PSS = 7393 kB
the shared part counted twice by RSS: 12147 kB
```

**The sum of the RSS of a tree overstates the memory it uses by a factor
of 2.6 in this measurement.** Every process counts the pages it shares
with its siblings in full, so the shared part is counted once per
process. PSS divides every shared page among the processes that share it,
and the sum of the PSS is the memory the tree really holds.

So the module has to carry **both** numbers, and it has to say which one
is which:

* `rss_bytes` — cheap, exact for one process, **double counts** the
  shared pages when it is summed over a tree.
* `pss_bytes` — the truthful total of a tree, ten times more expensive
  to read (0.059 ms against 0.006 ms for `stat`), and **refused** for the
  processes of another user.

## 4. The cost of a sample

```
a full scan of /proc: 480 processes in 13.1 ms   (7.9 ms in another run)
one tree walk through the children files: 0.016 ms
stat           0.006 ms per read
status         0.008 ms per read
statm          0.006 ms per read
io             0.005 ms per read
smaps_rollup   0.059 ms per read
```

The tree of the agent holds a handful of processes, so a sample of it
costs well under a millisecond — even with the PSS of every process in
it. A panel that refreshes once a second spends nothing measurable on it.

## 5. The child of a process that dies is re-parented, and lives on

```
children of the parent: [31928]
the child 31928 lives on: state=S, new parent=5540
```

When a process dies, the kernel gives its children to the nearest
**subreaper** — here `5540`, the `systemd --user` of the session. The
child is alive and it still holds the memory and burns the CPU, but it is
**no longer below the process that started it**.

A monitor that reads the tree from the kernel at every sample therefore
**loses the child** the moment the parent dies — and the child is exactly
the one that keeps working. The tree of a running command is not a tree:
it is a forest that the kernel re-parents under the monitor's feet.

The module has to keep the edges it has seen: a process that was seen as
a descendant and is still alive stays in the tree, marked as re-parented.

## 6. The processes of another user are half closed

```
     pid      uid  smaps_rollup io
       1        0  refused      refused
       2        0  refused      refused
...
(481 processes in total)
```

`stat` and `status` may be read for every process, but `io` and
`smaps_rollup` need the **ptrace** permission, and they are refused for
the processes of another user. A monitor that walks the whole machine
therefore meets fields it may not have, and it has to answer with "I do
not know" instead of failing.

## 7. What else the kernel offers

* **cgroup v2** — `/proc/<pid>/cgroup` names the cgroup of a process;
  `/sys/fs/cgroup/cpu.stat` holds `usage_usec` and `/sys/fs/cgroup/memory.stat`
  holds `anon` and `file`. The CPU of a whole scope is one read, and it
  is exact where the per-process sum is an approximation.
* **Threads** — `/proc/<pid>/task/<tid>/stat` holds the CPU of a single
  thread. The thread that a tool runs in is a thread of the agent.
* **I/O** — `/proc/<pid>/io` holds the bytes read and written, the
  characters read and written and the number of the calls. It is the
  cheapest way to say what a command actually did.
* **Context switches** — `status` holds the voluntary and the
  non-voluntary ones: the difference between a process that waits and a
  process that is pushed out of the CPU.
* **`/proc/<pid>/cmdline`** — the command line, with the arguments, and
  `/proc/<pid>/exe` — the program itself.

## 8. What the project already has

* `toolkits/linux-toolkit/operations.py` reads `/proc` today:
  `_is_zombie()` splits `stat` after the **last** bracket, because the
  command may hold spaces and brackets; `_descendants()` builds the tree
  by **scanning all of `/proc`** and mapping every parent to its children
  — the 8–13 ms path; `_kill_tree()` ends a tree on a timeout.
* `toolkits/linux-toolkit/operations.py::get_system_info()` answers
  "how is the machine doing" by **starting four processes**
  (`uname -a`, `lscpu`, `free -h`, `df -h`) — the very thing this
  feature is meant to measure, measured by paying for it.

## 9. The open questions

* **The thread that started a child** — the union of the children files
  of all the threads covers it, but a thread that ends leaves its file
  behind. The union has to be taken over the threads that exist **now**.
* **A process that detaches** — a daemon that calls `setsid()` and
  re-parents itself to the init of the session is out of the tree for
  good. The module can only report what it can see, and say so.
* **The cost of `smaps_rollup`** — it walks the page tables of the
  process. It is cheap enough here (0.059 ms), but it is the one field
  that can be refused, and it is the one that makes the memory total
  truthful.
