"""
``core.proc`` - what the process tree of the agent costs.

The module reads the process tree of a root process - the agent
itself, or any other process - and reports the CPU, the memory, the
I/O and the state of the process and of every process below it.

It is a **plain Python library**: no LlamaIndex import, no agent
framework, no third-party dependency.  Any application can use it.

The interface:

.. code-block:: python

    from core.proc import ProcessMonitor, read_system

    monitor = ProcessMonitor(root_pid=None)      # None - the calling process
    snapshot = monitor.sample()

    print(snapshot.total.cpu.percent)             # percent of ONE core
    print(snapshot.total.memory.pss_bytes)        # the truthful total of the tree
    print(snapshot.total.memory.rss_bytes)        # the cheap total - it double counts
    print(len(snapshot.processes))                # the process and its children
    print(snapshot.total.thread_count)            # the threads of the whole tree

    for process in snapshot.processes:
        print(process.pid, process.name, process.state, process.cpu.percent)

The rules the module keeps are the ones of the data it carries: a
number that may not be read is ``None``, a share needs two samples,
one core is 100 %, the total of the tree counts the children, and the
memory of a tree has two numbers - ``pss_bytes``, which is the truth,
and ``rss_bytes``, which counts the shared pages once per process.

The module is built on a **seam**: :class:`ProcessReader` is the
protocol a backend implements, and :class:`ProcfsReader` - the reader
of ``/proc`` - is the reference implementation.  The model, the monitor
and the machine are written against the protocol, not against the
reader, so a backend that is built in another language replaces the
reader and nothing else.

The module writes to the log under the **DEBUG** level, and under no
other level: it is a library, it never configures the logging, and it
never adds a handler.  The application decides the level.

Category: Core
Retriever Keywords: process, telemetry, cpu, memory, io, tree, monitor
"""

from .model import (
    CpuUsage,
    IoCounters,
    MemoryUsage,
    ProcessSample,
    SystemSample,
    Totals,
    TreeSnapshot,
)
from .monitor import ProcessMonitor
from .reader import (
    DEFAULT_PROC_ROOT,
    ProcessReader,
    ProcfsReader,
    RawProcess,
)
from .system import SystemMonitor, read_system

__all__ = [
    "CpuUsage",
    "DEFAULT_PROC_ROOT",
    "IoCounters",
    "MemoryUsage",
    "ProcessMonitor",
    "ProcessReader",
    "ProcessSample",
    "ProcfsReader",
    "RawProcess",
    "SystemMonitor",
    "SystemSample",
    "Totals",
    "TreeSnapshot",
    "read_system",
]
