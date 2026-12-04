"""
The monitor - the tree, the two samples, and the difference between them.

This module holds the **semantics** of the process monitor.  It never
reads a file of the kernel: it asks a reader (see
:mod:`core.proc.reader`) for the facts, and it turns them into what the
caller wants to know.

The rules the monitor keeps:

1. **A percentage needs two samples.**  The first sample has
   ``percent = None`` and ``warm = False``.  The monitor never invents
   a zero for a number it does not have.
2. **One core is 100 %.**  The convention of ``ps`` and of ``top``.
3. **The identity of a process is ``(pid, start_time_ticks)``.**  A pid
   that the kernel gave to another process is a different process, and
   the numbers of the old one are not attributed to the new one.
4. **A process that was a descendant and is still alive stays in the
   tree**, marked ``reparented = True``.  The kernel gave its children
   to the nearest subreaper when it died - the child lives on, it keeps
   its memory and its CPU, and it is **no longer below the process
   that started it**.  The monitor keeps the edges it has seen.
5. **A process that is gone is reported one last time**, with
   ``exited = True`` and the numbers it had.  A command that ran and
   ended still shows what it cost.
6. **A zombie holds nothing.**  Its memory is zero and it is left out
   of the memory of the tree.  The CPU it burned before it died is
   still its own.
7. **The total counts the children.**  The total of the tree is the
   total of the agent and of everything it started.
8. **The monitor writes to the log under the DEBUG level, and nothing
   else.**  The module is a library: it never configures the logging
   and it never adds a handler.  The application decides the level,
   and the operator who wants to see the records of the monitor asks
   for the DEBUG level.

Category: Core
Retriever Keywords: monitor, process tree, cpu, memory, telemetry, snapshot
"""

import logging
import os
import time
from dataclasses import dataclass
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Set, Tuple

from .model import (
    CpuUsage,
    IoCounters,
    MemoryUsage,
    ProcessSample,
    Totals,
    TreeSnapshot,
)
from .reader import DEFAULT_PROC_ROOT, ProcessReader, ProcfsReader, RawProcess

#: The logger of the module.
#:
#: The module is a **library**: it never configures the logging, it
#: never adds a handler, and it never writes a record above the
#: **DEBUG** level.  The application decides the level, and the
#: operator who wants to see the records of the monitor asks for the
#: DEBUG level.
logger = logging.getLogger(__name__)

#: The state of a process that ended and waits to be reaped.
_ZOMBIE = "Z"

#: The names of the fields of the memory of a process.
_MEMORY_FIELDS = frozenset({
    "rss_bytes",
    "pss_bytes",
    "hwm_bytes",
    "swap_bytes",
    "anon_bytes",
    "file_bytes",
    "shmem_bytes",
})


@dataclass
class _KnownProcess:
    """What the monitor remembers about a process it has seen."""

    #: The tick at which the process started - half of its identity.
    start_time_ticks: int

    #: The depth of the process in the tree, as it was last seen.
    depth: int

    #: The process was below the root of the tree.  A process that the
    #: caller only asked to be held on to was not - it is not covered
    #: by the rule of the re-parented children.
    descendant: bool = True


class ProcessMonitor:
    """The monitor of a process tree.

    The monitor reads the tree of a root process and reports what it
    costs: the CPU, the memory, the I/O and the state of the process
    and of every process below it.

    Args:
        root_pid: The root of the tree.  ``None`` means the process
            that calls.
        reader: The backend that reads the kernel.  The default is the
            reader of ``/proc``.  When a reader is given, the three
            arguments below belong to that reader and are ignored.
        proc_root: The root of the process filesystem, for the default
            reader.
        include_io: Whether the I/O counters are read, for the default
            reader.
        include_pss: Whether the proportional set size is read, for the
            default reader.
        clock: The clock of the monitor, on the monotonic clock.  The
            default is :func:`time.monotonic`.  A caller that has to
            know the exact moment of a sample - a test, a replay -
            hands its own clock over.
    """

    def __init__(
        self,
        root_pid: Optional[int] = None,
        *,
        reader: Optional[ProcessReader] = None,
        proc_root: Optional[object] = None,
        include_io: bool = True,
        include_pss: bool = True,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._root_pid = os.getpid() if root_pid is None else int(root_pid)
        self._clock = clock if clock is not None else time.monotonic
        if reader is not None:
            self._reader = reader
        else:
            self._reader = ProcfsReader(
                proc_root if proc_root is not None else DEFAULT_PROC_ROOT,
                include_io=include_io,
                include_pss=include_pss,
            )

        # The ticks of the last sample, by pid: (start time, total
        # ticks).  The start time is what tells a reused pid from the
        # process that held it before.
        self._previous: Dict[int, Tuple[int, int]] = {}
        self._previous_time: Optional[float] = None

        # What is known about the processes of the tree.
        self._known: Dict[int, _KnownProcess] = {}
        self._last: Dict[int, ProcessSample] = {}

        # The processes the caller wants to hold on to, whatever the
        # kernel says about them.
        self._tracked: Set[int] = set()

    @property
    def root_pid(self) -> int:
        """The root of the tree the monitor watches."""
        return self._root_pid

    @property
    def reader(self) -> ProcessReader:
        """The backend the monitor reads the kernel with."""
        return self._reader

    def sample(self) -> TreeSnapshot:
        """Read the tree and report what it costs.

        Returns:
            The snapshot of the tree.  The CPU of the first snapshot of
            a monitor is ``None``: a share is a difference of two
            samples.
        """
        started = self._clock()
        wall_time = time.time()
        warm = self._previous_time is not None

        raw_processes = self._reader.read_tree(self._root_pid)
        by_pid: Dict[int, RawProcess] = {raw.pid: raw for raw in raw_processes}

        # The processes the caller holds on to are read even when the
        # kernel moved them out of the tree.
        for pid in sorted(self._tracked):
            if pid in by_pid:
                continue
            raw = self._reader.read_process(pid)
            if raw is not None:
                by_pid[pid] = raw
                raw_processes.append(raw)

        depths = self._depths(by_pid)
        warnings: List[str] = []
        samples: List[ProcessSample] = []

        for raw in raw_processes:
            known = self._known.get(raw.pid)
            depth = depths.get(raw.pid, known.depth if known else 0)
            in_tree = raw.pid in depths
            reparented = known is not None and known.descendant and not in_tree
            sample = self._sample_of(raw, depth, reparented, started, warnings)
            samples.append(sample)
            self._known[raw.pid] = _KnownProcess(
                raw.start_time_ticks, depth, descendant=in_tree
            )
            self._last[raw.pid] = sample

        # The processes that were below the root and are not any more.
        self._report_the_gone(by_pid, samples, started, warnings)

        total = self._total(samples)
        self._previous = {
            raw.pid: (raw.start_time_ticks, raw.utime_ticks + raw.stime_ticks)
            for raw in raw_processes
        }
        self._previous_time = started

        duration_ms = (self._clock() - started) * 1000.0
        self._log_the_sample(total, warnings, duration_ms, warm)

        return TreeSnapshot(
            taken_at=started,
            wall_time=wall_time,
            root_pid=self._root_pid,
            processes=tuple(samples),
            total=total,
            duration_ms=duration_ms,
            warnings=tuple(warnings),
            warm=warm,
        )

    def _log_the_sample(
        self,
        total: Totals,
        warnings: Sequence[str],
        duration_ms: float,
        warm: bool,
    ) -> None:
        """Write what the sample says to the log.

        The records are **DEBUG**: the pane of the processes reads the
        tree every second, and a line per sample above that level
        would drown the log of the agent.  The operator who wants to
        see them asks for the DEBUG level.

        The warnings of the snapshot are written as well: they are the
        things the module could not do - a pid that was reused, a
        process that ended, a field that could not be read.

        Args:
            total: The total of the tree.
            warnings: The warnings of the snapshot.
            duration_ms: What the sample cost, in milliseconds.
            warm: Whether the sample had a sample before it.
        """
        if not logger.isEnabledFor(logging.DEBUG):
            # The pane reads the tree every second: when the level is
            # off, the cost of the logging is one check and nothing
            # else.
            return

        logger.debug(
            "The tree of %s: processes=%s, threads=%s, cpu=%s, "
            "rss=%s bytes, pss=%s bytes.",
            self._root_pid,
            total.process_count,
            total.thread_count,
            "none" if total.cpu.percent is None else f"{total.cpu.percent:.2f}%",
            total.memory.rss_bytes,
            total.memory.pss_bytes,
        )
        logger.debug(
            "The sample of the tree of %s took %.3f ms (warm=%s).",
            self._root_pid,
            duration_ms,
            warm,
        )
        for warning in warnings:
            logger.debug("The tree of %s: %s", self._root_pid, warning)

    def _depths(self, by_pid: Dict[int, RawProcess]) -> Dict[int, int]:
        """The depth of every process of the tree.

        The depth of the root is zero.  A process that the kernel moved
        out of the tree has no depth in it - the monitor keeps the one
        it had.

        Args:
            by_pid: The processes of the tree, by pid.

        Returns:
            The depth of the processes that are in the tree.
        """
        depths: Dict[int, int] = {self._root_pid: 0}
        queue: List[int] = [self._root_pid]
        while queue:
            parent = queue.pop(0)
            raw = by_pid.get(parent)
            if raw is None:
                continue
            for child in raw.children:
                if child in depths:
                    continue
                depths[child] = depths[parent] + 1
                queue.append(child)
        return depths

    def _report_the_gone(
        self,
        by_pid: Dict[int, RawProcess],
        samples: List[ProcessSample],
        now: float,
        warnings: List[str],
    ) -> None:
        """Report the processes that left the tree.

        A process that is still alive but is no longer below the root
        was **re-parented** by the kernel - it stays in the tree, and
        it is marked as such.  A process that is gone is reported **one
        last time**, with the numbers it had.

        Args:
            by_pid: The processes of the tree, by pid.  It is changed
                when a re-parented process is found.
            samples: The samples of the tree.  It is changed when a
                process is reported.
            now: The moment of the sample, on the monotonic clock.
            warnings: The warnings of the snapshot.  It is changed in
                place.
        """
        for pid in sorted(self._known):
            if pid in by_pid or pid in self._tracked:
                continue
            known = self._known[pid]
            if not known.descendant:
                # The process was never below the root - the caller
                # held it on to and let it go.  It is not a child of
                # the tree that was re-parented.
                continue
            raw = self._reader.read_process(pid)
            if raw is not None:
                # Alive, but no longer below the root.
                by_pid[pid] = raw
                sample = self._sample_of(raw, known.depth, True, now, warnings)
                samples.append(sample)
                warnings.append(
                    f"pid {pid} was re-parented and is no longer below the root"
                )
                logger.debug(
                    "The pid %s was re-parented and is no longer below the root %s.",
                    pid,
                    self._root_pid,
                )
                self._last[pid] = sample
                continue

            # Gone.  It is reported one last time, with the numbers it
            # had, and then it is forgotten.
            last = self._last.get(pid)
            if last is not None:
                samples.append(
                    ProcessSample(
                        pid=last.pid,
                        ppid=last.ppid,
                        name=last.name,
                        cmdline=last.cmdline,
                        state=last.state,
                        uid=last.uid,
                        gid=last.gid,
                        threads=last.threads,
                        cpu=last.cpu,
                        memory=last.memory,
                        io=last.io,
                        voluntary_switches=last.voluntary_switches,
                        involuntary_switches=last.involuntary_switches,
                        depth=last.depth,
                        children=last.children,
                        reparented=False,
                        exited=True,
                        complete=last.complete,
                    )
                )
            warnings.append(f"pid {pid} exited")
            logger.debug("The pid %s exited and is reported one last time.", pid)
            del self._known[pid]
            self._last.pop(pid, None)

    def _sample_of(
        self,
        raw: RawProcess,
        depth: int,
        reparented: bool,
        now: float,
        warnings: List[str],
    ) -> ProcessSample:
        """Turn the facts of a process into a sample.

        Args:
            raw: The facts of the process.
            depth: The depth of the process in the tree.
            reparented: Whether the kernel moved the process out of the
                tree.
            now: The moment of the sample, on the monotonic clock.
            warnings: The warnings of the snapshot.  It is changed in
                place.

        Returns:
            The sample of the process.
        """
        cpu = self._cpu_usage(raw, now, warnings)
        memory = self._memory_usage(raw)
        io = IoCounters(
            read_bytes=raw.read_bytes,
            write_bytes=raw.write_bytes,
            read_chars=raw.read_chars,
            write_chars=raw.write_chars,
        )

        unreadable = set(raw.unreadable)
        if raw.state == _ZOMBIE:
            # The kernel does not report the memory of a process that
            # ended.  The module knows the answer without reading it -
            # a zombie holds nothing - so it is not a failure to read.
            unreadable -= _MEMORY_FIELDS

        if unreadable:
            names = ", ".join(sorted(unreadable))
            warnings.append(f"pid {raw.pid}: the fields {names} could not be read")
            logger.debug(
                "The pid %s: the fields %s could not be read.", raw.pid, names
            )

        return ProcessSample(
            pid=raw.pid,
            ppid=raw.ppid,
            name=raw.name,
            cmdline=raw.cmdline,
            state=raw.state,
            uid=raw.uid,
            gid=raw.gid,
            threads=raw.threads,
            cpu=cpu,
            memory=memory,
            io=io,
            voluntary_switches=raw.voluntary_switches,
            involuntary_switches=raw.involuntary_switches,
            depth=depth,
            children=raw.children,
            reparented=reparented,
            exited=False,
            complete=not unreadable,
        )

    def _cpu_usage(self, raw: RawProcess, now: float, warnings: List[str]) -> CpuUsage:
        """The CPU of a process, and the share it holds.

        The share is a difference of two samples: the ticks of the
        process now, the ticks of the process before, and the time
        between the two reads.  A pid that the kernel gave to another
        process has no share to compare - the two are not the same
        process.

        Args:
            raw: The facts of the process.
            now: The moment of the sample, on the monotonic clock.
            warnings: The warnings of the snapshot.  It is changed in
                place.

        Returns:
            The CPU of the process.
        """
        total_ticks = raw.utime_ticks + raw.stime_ticks
        percent: Optional[float] = None

        previous = self._previous.get(raw.pid)
        if previous is not None and self._previous_time is not None:
            previous_start, previous_total = previous
            if previous_start != raw.start_time_ticks:
                # The kernel gave the pid to another process.
                warnings.append(f"pid {raw.pid} was reused by another process")
                logger.debug(
                    "The pid %s was reused by another process - the share is "
                    "not computed.",
                    raw.pid,
                )
            else:
                elapsed = now - self._previous_time
                if elapsed > 0:
                    delta = total_ticks - previous_total
                    if delta < 0:
                        # The counters of the kernel do not go back.
                        delta = 0
                    percent = delta / self._reader.clock_ticks() / elapsed * 100.0

        percent_of_machine: Optional[float] = None
        if percent is not None:
            percent_of_machine = percent / self._reader.cpu_count()

        return CpuUsage(
            utime_ticks=raw.utime_ticks,
            stime_ticks=raw.stime_ticks,
            total_ticks=total_ticks,
            percent=percent,
            percent_of_machine=percent_of_machine,
            start_time_ticks=raw.start_time_ticks,
        )

    def _memory_usage(self, raw: RawProcess) -> MemoryUsage:
        """The memory of a process.

        A zombie holds nothing: its memory is zero, and it is left out
        of the memory of the tree.

        Args:
            raw: The facts of the process.

        Returns:
            The memory of the process.
        """
        if raw.state == _ZOMBIE:
            # A zombie holds nothing.  The address space is still
            # reserved until the process is reaped, and it is not
            # memory that is held.
            return MemoryUsage(
                rss_bytes=0,
                pss_bytes=0,
                vsz_bytes=raw.vsz_bytes,
                hwm_bytes=0,
                swap_bytes=0,
                anon_bytes=0,
                file_bytes=0,
                shmem_bytes=0,
            )
        return MemoryUsage(
            rss_bytes=raw.rss_bytes,
            pss_bytes=raw.pss_bytes,
            vsz_bytes=raw.vsz_bytes,
            hwm_bytes=raw.hwm_bytes,
            swap_bytes=raw.swap_bytes,
            anon_bytes=raw.anon_bytes,
            file_bytes=raw.file_bytes,
            shmem_bytes=raw.shmem_bytes,
        )

    def _total(self, samples: Sequence[ProcessSample]) -> Totals:
        """The total of the tree.

        The total counts the children with the process.  The share of
        the CPU of the tree is the sum of the shares of the processes -
        a shell with two busy children reads 200 %, exactly what ``ps``
        says for the two of them.

        The threads of the tree are the threads that are **running**:
        the threads of the root and the threads of every descendant of
        it.  A process that ended holds no thread - a zombie is dead
        and waits to be reaped, and a process that is reported one last
        time is gone - and the threads it had are not among them.

        A number that one of the processes could not give is a number
        the tree does not have either: the total is ``None``, and the
        warning of the snapshot says why.

        Args:
            samples: The samples of the tree.

        Returns:
            The total of the tree.
        """
        alive = [sample for sample in samples if sample.state != _ZOMBIE]

        percents = [
            sample.cpu.percent for sample in samples if sample.cpu.percent is not None
        ]
        percent: Optional[float] = sum(percents) if percents else None
        percent_of_machine: Optional[float] = None
        if percent is not None:
            percent_of_machine = percent / self._reader.cpu_count()

        cpu = CpuUsage(
            utime_ticks=sum(sample.cpu.utime_ticks for sample in samples),
            stime_ticks=sum(sample.cpu.stime_ticks for sample in samples),
            total_ticks=sum(sample.cpu.total_ticks for sample in samples),
            percent=percent,
            percent_of_machine=percent_of_machine,
            start_time_ticks=None,
        )

        memory = MemoryUsage(
            rss_bytes=_sum_memory(alive, "rss_bytes"),
            pss_bytes=_sum_memory(alive, "pss_bytes"),
            vsz_bytes=_sum_memory(alive, "vsz_bytes"),
            hwm_bytes=_sum_memory(alive, "hwm_bytes"),
            swap_bytes=_sum_memory(alive, "swap_bytes"),
            anon_bytes=_sum_memory(alive, "anon_bytes"),
            file_bytes=_sum_memory(alive, "file_bytes"),
            shmem_bytes=_sum_memory(alive, "shmem_bytes"),
        )

        # A zombie is left out of the memory of the tree, and out of
        # its I/O: it holds nothing, and it did nothing more.
        io = IoCounters(
            read_bytes=_sum_io(alive, "read_bytes"),
            write_bytes=_sum_io(alive, "write_bytes"),
            read_chars=_sum_io(alive, "read_chars"),
            write_chars=_sum_io(alive, "write_chars"),
        )

        # The threads of the tree are the threads that run.  A process
        # that ended holds none: a zombie is dead and waits to be
        # reaped, and a process that is reported one last time is
        # gone.  The threads it had are not among them.
        running = [
            sample
            for sample in samples
            if not sample.exited and sample.state != _ZOMBIE
        ]

        return Totals(
            cpu=cpu,
            memory=memory,
            io=io,
            process_count=len(samples),
            thread_count=sum(sample.threads for sample in running),
        )

    def sample_process(self, pid: int) -> Optional[ProcessSample]:
        """Report one process, outside the accounting of the tree.

        The share of the CPU is the one the monitor knows, when it
        knows one.  The monitor does not change its own state: this is
        a look, not a sample of the tree.

        Args:
            pid: The identifier of the process.

        Returns:
            The sample of the process, or ``None`` when the process is
            gone or may not be looked into.
        """
        raw = self._reader.read_process(pid)
        if raw is None:
            logger.debug("The pid %s is gone and may not be looked at.", pid)
            return None
        warnings: List[str] = []
        logger.debug("The pid %s is looked at on its own.", pid)
        return self._sample_of(raw, 0, False, self._clock(), warnings)

    def children(self, pid: int) -> List[int]:
        """The children of a process, the ones the kernel reports now.

        Args:
            pid: The identifier of the process.

        Returns:
            The identifiers of the children.
        """
        return list(self._reader.read_children(pid))

    def track(self, pid: int) -> None:
        """Hold on to a process, whatever the kernel says about it.

        A process that detaches - a daemon that calls ``setsid()`` and
        re-parents itself - leaves the tree for good.  A caller that
        knows about such a process can hold on to it here, and the
        monitor keeps reporting it.

        Args:
            pid: The identifier of the process.
        """
        self._tracked.add(int(pid))
        logger.debug("The pid %s is held on to.", int(pid))

    def untrack(self, pid: int) -> None:
        """Let a process go that the caller held on to.

        Args:
            pid: The identifier of the process.
        """
        self._tracked.discard(int(pid))
        logger.debug("The pid %s is let go.", int(pid))

    def reset(self) -> None:
        """Forget the sample before, so that the next one has no share.

        The share of the CPU is a difference of two samples.  After a
        reset the next sample is the first one again: its share is
        ``None``, and its ``warm`` is ``False``.
        """
        self._previous.clear()
        self._previous_time = None
        logger.debug(
            "The monitor of the tree of %s forgets the sample before.",
            self._root_pid,
        )

    def stream(self, interval: float = 1.0) -> Iterator[TreeSnapshot]:
        """Sample the tree over and over again.

        The generator never ends: it is meant to be consumed by a
        caller that stops it.

        Args:
            interval: The seconds between two samples.

        Yields:
            The snapshot of the tree, every interval.
        """
        logger.debug(
            "The tree of %s is streamed every %s seconds.", self._root_pid, interval
        )
        while True:
            yield self.sample()
            time.sleep(interval)


def _sum_memory(samples: Sequence[ProcessSample], field: str) -> Optional[int]:
    """The sum of one number of the memory of a group of samples.

    A number that one of the samples does not have is a number the
    group does not have either: the sum is ``None``.  A partial sum
    that is passed off as a total would be a lie.

    Args:
        samples: The samples of the group.
        field: The name of the number.

    Returns:
        The sum, or ``None`` when one of the samples does not hold the
        number.
    """
    total = 0
    for sample in samples:
        value = getattr(sample.memory, field)
        if value is None:
            return None
        total += value
    return total


def _sum_io(samples: Sequence[ProcessSample], field: str) -> Optional[int]:
    """The sum of one number of the I/O of a group of samples.

    Args:
        samples: The samples of the group.
        field: The name of the number.

    Returns:
        The sum, or ``None`` when one of the samples does not hold the
        number.
    """
    total = 0
    for sample in samples:
        value = getattr(sample.io, field)
        if value is None:
            return None
        total += value
    return total
