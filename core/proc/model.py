"""
The data of a sample - the contract of the module.

Everything the module reports is a **frozen dataclass** of this module.
They are the only types a caller has to know.

The rules the data keeps:

* **A number that may not be read is ``None``.**  The module never
  invents a zero for a number it does not have.  A snapshot carries a
  warning for every field it could not read, and a process carries
  ``complete``.
* **A percentage needs two samples.**  The first sample of a monitor
  has ``percent = None`` and ``warm = False``.
* **One core is 100 %.**  The convention of ``ps`` and of ``top``.  A
  process that uses two cores fully reads 200 %.
* **The tree has two memory numbers.**  ``pss_bytes`` is the truthful
  total of the tree; ``rss_bytes`` is the cheap one, and it counts the
  shared pages once per process.

The classes are ordered as the reader fills them: the CPU, the memory,
the I/O of one process, then the process, then the totals of the tree,
then the tree itself.

Category: Core
Retriever Keywords: process, cpu, memory, io, snapshot, telemetry
"""

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class CpuUsage:
    """The CPU of a process - the ticks it burned, and the share it holds.

    The counters are **cumulative**: the kernel counts the CPU of a
    process in clock ticks since the process started.  A share is a
    difference between two samples, therefore ``percent`` is ``None``
    until the monitor has read the process twice.
    """

    #: The user-mode ticks the process burned.
    utime_ticks: int

    #: The kernel-mode ticks the process burned.
    stime_ticks: int

    #: The sum of the two - the ticks of the process.
    total_ticks: int

    #: The share of **one core** in percent, ``None`` before the second
    #: sample.  A process that uses two cores fully reads 200.0.
    percent: Optional[float]

    #: The share of the **machine** in percent, ``None`` before the
    #: second sample.
    percent_of_machine: Optional[float]

    #: The tick at which the process started - the other half of the
    #: identity of a process.  ``None`` for the totals of a tree, which
    #: has no start of its own.
    start_time_ticks: Optional[int]


@dataclass(frozen=True)
class MemoryUsage:
    """The memory of a process.

    Every number is ``None`` when the kernel refused to give it - the
    memory of a process of another user, for example.  The unit is the
    **byte**, everywhere.
    """

    #: The resident set - the physical memory the process holds.
    rss_bytes: Optional[int]

    #: The proportional set size - the share of the memory that is
    #: really its own.  The sum of the PSS over a tree is the memory the
    #: tree really holds.
    pss_bytes: Optional[int]

    #: The virtual size - the address space the process reserved.
    vsz_bytes: Optional[int]

    #: The high water mark - the largest resident set the process ever
    #: held.
    hwm_bytes: Optional[int]

    #: The swap the process holds.
    swap_bytes: Optional[int]

    #: The resident memory that is not shared - the private pages.
    anon_bytes: Optional[int]

    #: The resident memory that is backed by a file.
    file_bytes: Optional[int]

    #: The resident memory that is shared memory.
    shmem_bytes: Optional[int]


@dataclass(frozen=True)
class IoCounters:
    """What a process did to the disks and to the other files.

    Every number is ``None`` when the kernel refused to give it - the
    I/O of a process of another user, for example.
    """

    #: The bytes the process read from the storage.
    read_bytes: Optional[int]

    #: The bytes the process wrote to the storage.
    write_bytes: Optional[int]

    #: The characters the process read - the reads of the cache count.
    read_chars: Optional[int]

    #: The characters the process wrote.
    write_chars: Optional[int]


@dataclass(frozen=True)
class ProcessSample:
    """One process of the tree, at one moment."""

    #: The identifier of the process.
    pid: int

    #: The identifier of the parent of the process.
    ppid: int

    #: The command of the process.  The kernel truncates it to fifteen
    #: characters.
    name: str

    #: The whole command line of the process, the arguments included.
    #: ``None`` when the kernel refused to give it.
    cmdline: Optional[str]

    #: The state of the process: ``R``, ``S``, ``D``, ``Z``, ``T`` ...
    state: str

    #: The owner of the process, ``None`` when it could not be read.
    uid: Optional[int]

    #: The group of the process, ``None`` when it could not be read.
    gid: Optional[int]

    #: The number of threads of the process.
    threads: int

    #: The CPU of the process.
    cpu: CpuUsage

    #: The memory of the process.
    memory: MemoryUsage

    #: The I/O of the process.
    io: IoCounters

    #: The times the process waited for something on its own.
    voluntary_switches: Optional[int]

    #: The times the process was pushed out of the CPU.
    involuntary_switches: Optional[int]

    #: The depth of the process in the tree.  The root of the tree is
    #: at the depth zero.
    depth: int

    #: The children of the process, the ones the kernel reports now.
    children: Tuple[int, ...]

    #: The process was below the root and the kernel moved it away - it
    #: was re-parented.  It is still the work of the agent.
    reparented: bool

    #: The process was seen and is gone now.  The numbers it had are
    #: the ones of its last moment.
    exited: bool

    #: Every field of the process could be read.
    complete: bool


@dataclass(frozen=True)
class Totals:
    """The total of the tree - the root and every descendant.

    The totals count the **children with the process**: the total of
    the tree is the total of the agent and of everything it started.
    """

    #: The CPU of the whole tree.
    cpu: CpuUsage

    #: The memory of the whole tree.
    memory: MemoryUsage

    #: The I/O of the whole tree.
    io: IoCounters

    #: The number of processes in the tree.
    process_count: int

    #: The number of threads of the whole tree - the threads of the
    #: root and the threads of every descendant of it.
    #:
    #: The threads are counted the way they **run**: only the threads
    #: of the processes that are still running are counted.  A process
    #: that ended holds no thread - a zombie is dead and waits to be
    #: reaped, and a process that is reported one last time is gone -
    #: and the threads it had are not among them.
    thread_count: int


@dataclass(frozen=True)
class TreeSnapshot:
    """One sample of the tree of a process."""

    #: The moment of the sample, on the monotonic clock.
    taken_at: float

    #: The moment of the sample, on the wall clock.
    wall_time: float

    #: The root of the tree.
    root_pid: int

    #: The processes of the tree, depth first, the root first.
    processes: Tuple[ProcessSample, ...]

    #: The total of the tree.
    total: Totals

    #: What the sample cost, in milliseconds.
    duration_ms: float

    #: What could not be read, in words.
    warnings: Tuple[str, ...]

    #: The CPU of this sample is a real number - the monitor had a
    #: sample to compare it with.
    warm: bool


@dataclass(frozen=True)
class SystemSample:
    """One sample of the machine.

    The share of the CPU of the machine is a **difference of two
    samples**, exactly like the share of the CPU of a process, so it is
    ``None`` until the machine has been read twice.
    """

    #: The share of the CPU of the machine in percent, ``None`` before
    #: the second sample.
    cpu_percent: Optional[float]

    #: The number of the processors of the machine.
    cpu_count: int

    #: The load average of the machine - one minute, five minutes,
    #: fifteen minutes.
    load_average: Tuple[float, float, float]

    #: The memory of the machine.
    memory_total_bytes: int

    #: The memory the machine can still give away.
    memory_available_bytes: int

    #: The memory the machine uses.
    memory_used_bytes: int

    #: The swap of the machine.
    swap_total_bytes: int

    #: The swap the machine uses.
    swap_used_bytes: int

    #: The seconds the machine has been up.
    uptime_seconds: float
