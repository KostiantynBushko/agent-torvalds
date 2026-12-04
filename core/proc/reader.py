"""
The reading of the files under ``/proc`` - and the seam of the module.

This module has two halves.

The **first half** is the reading itself: the parsers of the files of
the kernel, and :class:`ProcfsReader`, the reader that walks a process
tree through the files of ``/proc``.

The **second half** is the **seam**: :class:`ProcessReader`, the
protocol every backend implements, and :class:`RawProcess`, the record
a backend hands back.

The seam exists so that the module does not have to be rewritten when a
backend changes.  A backend is anything that can answer two questions
about a process - *what does the kernel say about it* and *which are
its children* - and that can say how many processors the machine has
and how many clock ticks a second are worth.  The pure Python reader
of ``/proc`` is the reference implementation.  A backend that is built
in another language implements the same protocol, and everything above
it - the model, the monitor, the machine - stays exactly as it is.

The seam is deliberately narrow:

* the reader returns **raw facts** and never an interpretation - it
  does not compute a percentage, does not total a tree, does not decide
  what a zombie means;
* a field that could not be read is ``None``, and the name of the
  field is in :attr:`RawProcess.unreadable` - the reader never invents
  a zero.

The rules the reader keeps:

* **The root of ``/proc`` is a parameter.**  It is never a literal in
  the code that reads a file, which is what makes the module testable
  against a synthetic ``/proc`` - a directory of files, and no process
  is ever started to build it.
* **The tree is walked through the children files.**  The children of a
  process are the union of the children files of its threads, one file
  per thread, under ``/proc/<pid>/task/<tid>/children``.  The module
  does **not** scan the whole of ``/proc``: the walk of the children
  files is two orders of magnitude cheaper than the scan.
* **The reader writes to the log under the DEBUG level, and nothing
  else.**  The module is a library: it never configures the logging
  and it never adds a handler.

Category: Core
Retriever Keywords: proc, reader, procfs, backend, seam, telemetry
"""

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Tuple

try:  # pragma: no cover - the protocol is the seam, it is always there
    from typing import Protocol, runtime_checkable
except ImportError:  # pragma: no cover - Python below 3.8
    Protocol = object  # type: ignore[assignment]

    def runtime_checkable(cls):  # type: ignore[misc]
        """A stand-in for the decorator of the protocol, for old Python."""
        return cls


#: The logger of the module.
#:
#: The module is a **library**: it never configures the logging, it
#: never adds a handler, and it never writes a record above the
#: **DEBUG** level.
logger = logging.getLogger(__name__)

#: The root of the process filesystem of the machine.  It is the default
#: of the reader and the only place in the module where it is named.
DEFAULT_PROC_ROOT = Path("/proc")

#: The names of the files of a process, relative to its directory.
_STAT_FILE = "stat"
_STATUS_FILE = "status"
_IO_FILE = "io"
_ROLLUP_FILE = "smaps_rollup"
_CMDLINE_FILE = "cmdline"
_TASK_DIR = "task"
_CHILDREN_FILE = "children"

#: The number of the field of ``/proc/<pid>/stat`` that holds the name
#: of the command.  The name is in parentheses and may hold spaces and
#: brackets, therefore the fields are read relative to the **last**
#: closing parenthesis.
_COMMAND_FIELD = 2


def read_text(path: Path) -> Optional[str]:
    """Read a file of the kernel into a string.

    Args:
        path: The path of the file.

    Returns:
        The content of the file, or ``None`` when it could not be read -
        the file is not there, or the kernel refused to give it.
    """
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def read_bytes(path: Path) -> Optional[bytes]:
    """Read a file of the kernel into bytes.

    Args:
        path: The path of the file.

    Returns:
        The content of the file, or ``None`` when it could not be read.
    """
    try:
        return path.read_bytes()
    except OSError:
        return None


def _parse_int(text: str) -> Optional[int]:
    """Read the first number of a string.

    Args:
        text: The string, for example ``"1234"`` or ``"1234 kB"``.

    Returns:
        The number, or ``None`` when the string does not start with one.
    """
    token = text.strip().split()
    if not token:
        return None
    try:
        return int(token[0])
    except ValueError:
        return None


def parse_size(text: str) -> Optional[int]:
    """Read a size of the kernel and return it in bytes.

    The kernel writes the sizes of the memory in kibibytes, with the
    unit behind the number: ``"1234 kB"``.  A size without a unit is
    taken as it is.

    Args:
        text: The value of the field.

    Returns:
        The size in bytes, or ``None`` when the value is not a size.
    """
    parts = text.strip().split()
    if not parts:
        return None
    try:
        number = int(parts[0])
    except ValueError:
        return None
    unit = parts[1].lower() if len(parts) > 1 else ""
    if unit == "kb":
        return number * 1024
    if unit == "mb":
        return number * 1024 * 1024
    return number


@dataclass(frozen=True)
class StatInfo:
    """The fields of ``/proc/<pid>/stat`` the module uses."""

    #: The identifier of the process.
    pid: int

    #: The name of the command, as the kernel truncated it.
    comm: str

    #: The state of the process: ``R``, ``S``, ``D``, ``Z``, ``T`` ...
    state: str

    #: The identifier of the parent of the process.
    ppid: int

    #: The user-mode ticks the process burned.
    utime_ticks: int

    #: The kernel-mode ticks the process burned.
    stime_ticks: int

    #: The number of threads of the process.
    num_threads: int

    #: The tick at which the process started.
    start_time_ticks: int

    #: The virtual size of the process, in bytes.
    vsize_bytes: int

    #: The resident set of the process, in pages.
    rss_pages: int


def parse_stat(text: str) -> Optional[StatInfo]:
    """Parse the content of ``/proc/<pid>/stat``.

    The second field of the file holds the name of the command, in
    parentheses.  The name may hold spaces and closing parentheses, so
    the fields behind it are read relative to the **last** closing
    parenthesis - the same rule the Linux toolkit follows.

    Args:
        text: The content of the file.

    Returns:
        The fields of the file, or ``None`` when the line is malformed.
    """
    open_paren = text.find("(")
    close_paren = text.rfind(")")
    if open_paren < 0 or close_paren < 0 or close_paren <= open_paren:
        return None

    comm = text[open_paren + 1 : close_paren]
    head = text[:open_paren].split()
    if not head:
        return None
    try:
        pid = int(head[0])
    except ValueError:
        return None

    # The tokens behind the closing parenthesis start with the state,
    # which is the third field of the file.  The index of a field is
    # therefore its number minus three.
    tokens = text[close_paren + 1 :].split()
    if len(tokens) < 22:
        return None

    def number(index: int) -> int:
        try:
            return int(tokens[index])
        except ValueError:
            return 0

    return StatInfo(
        pid=pid,
        comm=comm,
        state=tokens[0][:1] or "?",
        ppid=number(1),
        utime_ticks=number(11),
        stime_ticks=number(12),
        num_threads=number(17),
        start_time_ticks=number(19),
        vsize_bytes=number(20),
        rss_pages=number(21),
    )


def parse_status(text: str) -> Dict[str, str]:
    """Parse the content of ``/proc/<pid>/status``.

    Every line of the file is a key, a colon, and a value.  The values
    of the memory are separated by a **tab** and carry their unit.

    Args:
        text: The content of the file.

    Returns:
        The values of the file, by key.  A key the file does not hold is
        not in the result.
    """
    values: Dict[str, str] = {}
    for line in text.splitlines():
        separator = line.find(":")
        if separator < 0:
            continue
        key = line[:separator].strip()
        value = line[separator + 1 :].strip()
        if key:
            values[key] = value
    return values


def parse_io(text: str) -> Dict[str, int]:
    """Parse the content of ``/proc/<pid>/io``.

    Args:
        text: The content of the file.

    Returns:
        The counters of the file, by name.  A counter the file does not
        hold is not in the result.
    """
    counters: Dict[str, int] = {}
    for line in text.splitlines():
        separator = line.find(":")
        if separator < 0:
            continue
        key = line[:separator].strip()
        value = _parse_int(line[separator + 1 :])
        if key and value is not None:
            counters[key] = value
    return counters


def parse_smaps_rollup(text: str) -> Dict[str, int]:
    """Parse the content of ``/proc/<pid>/smaps_rollup``.

    The first line of the file is the header of the mapping; the lines
    behind it are the summary of the process.  The keys are exact -
    ``Pss`` is the share of the process and ``Pss_Anon`` is something
    else.

    Args:
        text: The content of the file.

    Returns:
        The values of the summary, in bytes, by key.
    """
    values: Dict[str, int] = {}
    for line in text.splitlines():
        separator = line.find(":")
        if separator < 0:
            continue
        key = line[:separator].strip()
        size = parse_size(line[separator + 1 :])
        if key and size is not None:
            values[key] = size
    return values


@dataclass(frozen=True)
class RawProcess:
    """The facts the kernel gives about one process - and nothing more.

    This is the record a backend hands back.  It carries no share, no
    total and no interpretation: the reading of the kernel and nothing
    else.  Every field that could not be read is ``None``, and its name
    is in :attr:`unreadable`.
    """

    #: The identifier of the process.
    pid: int

    #: The identifier of the parent of the process.
    ppid: int

    #: The name of the command, as the kernel truncated it.
    name: str

    #: The whole command line of the process, ``None`` when it could not
    #: be read.
    cmdline: Optional[str]

    #: The state of the process: ``R``, ``S``, ``D``, ``Z``, ``T`` ...
    state: str

    #: The owner of the process.
    uid: Optional[int]

    #: The group of the process.
    gid: Optional[int]

    #: The number of threads of the process.
    threads: int

    #: The user-mode ticks the process burned.
    utime_ticks: int

    #: The kernel-mode ticks the process burned.
    stime_ticks: int

    #: The tick at which the process started.
    start_time_ticks: int

    #: The resident set of the process, in bytes.
    rss_bytes: Optional[int]

    #: The proportional set size of the process, in bytes.
    pss_bytes: Optional[int]

    #: The virtual size of the process, in bytes.
    vsz_bytes: Optional[int]

    #: The high water mark of the resident set, in bytes.
    hwm_bytes: Optional[int]

    #: The swap of the process, in bytes.
    swap_bytes: Optional[int]

    #: The private resident memory of the process, in bytes.
    anon_bytes: Optional[int]

    #: The resident memory backed by a file, in bytes.
    file_bytes: Optional[int]

    #: The shared memory of the process, in bytes.
    shmem_bytes: Optional[int]

    #: The bytes the process read from the storage.
    read_bytes: Optional[int]

    #: The bytes the process wrote to the storage.
    write_bytes: Optional[int]

    #: The characters the process read.
    read_chars: Optional[int]

    #: The characters the process wrote.
    write_chars: Optional[int]

    #: The times the process waited for something on its own.
    voluntary_switches: Optional[int]

    #: The times the process was pushed out of the CPU.
    involuntary_switches: Optional[int]

    #: The children of the process, the ones the kernel reports now.
    children: Tuple[int, ...]

    #: The names of the fields that were asked for and could not be
    #: read.
    unreadable: FrozenSet[str]


@runtime_checkable
class ProcessReader(Protocol):
    """The seam of the module - what a backend has to be able to do.

    A backend reads the kernel.  It knows nothing about percentages,
    totals or trees: those belong to the monitor, which is written once
    and works with every backend.

    The protocol has five members:

    * :meth:`read_process` - the facts of one process;
    * :meth:`read_children` - the children of one process;
    * :meth:`read_tree` - the facts of a process and of every
      descendant of it;
    * :meth:`clock_ticks` - the number of the ticks a second is worth,
      which the share of the CPU is computed with;
    * :meth:`cpu_count` - the number of the processors of the machine.
    """

    def read_process(self, pid: int) -> Optional[RawProcess]:
        """Read the facts of one process.

        Args:
            pid: The identifier of the process.

        Returns:
            The facts of the process, or ``None`` when the process is
            gone or may not be looked into.
        """
        ...

    def read_children(self, pid: int) -> Tuple[int, ...]:
        """Read the children of one process.

        Args:
            pid: The identifier of the process.

        Returns:
            The identifiers of the children, in the order the kernel
            reports them.
        """
        ...

    def read_tree(self, root_pid: int) -> List[RawProcess]:
        """Read the facts of a process and of every descendant of it.

        Args:
            root_pid: The identifier of the root of the tree.

        Returns:
            The records of the tree, depth first, the root first.  A
            process that is gone is left out.
        """
        ...

    def clock_ticks(self) -> int:
        """The number of the clock ticks a second is worth.

        Returns:
            The number of the ticks, 100 on Linux.
        """
        ...

    def cpu_count(self) -> int:
        """The number of the processors of the machine.

        Returns:
            The number of the processors, never zero.
        """
        ...


class ProcfsReader:
    """The reader of the process filesystem of the kernel.

    This is the reference backend of the module: it reads the files
    under ``/proc`` and nothing else.  It carries no dependency, not a
    third-party one and not a standard-library one beyond ``os`` and
    ``pathlib``.

    The reader walks the tree through the **children files** of the
    threads of a process:

    * ``/proc/<pid>/task/<tid>/children`` holds the children that the
      thread ``<tid>`` started.  The children of a **process** are the
      **union** of the files of all of its threads - a program that
      forks from a worker thread puts its child in the file of that
      worker thread;
    * the module does **not** scan the whole of ``/proc``.  The walk of
      the children files costs a fraction of a millisecond, the scan of
      the whole of ``/proc`` costs ten.

    Args:
        proc_root: The root of the process filesystem.  It is a
            parameter, so the module can be tested against a synthetic
            ``/proc`` - a directory of files - without starting a single
            process.
        include_io: Whether the I/O counters are read.  They are
            refused for the processes of another user, and they cost a
            read per process.
        include_pss: Whether the proportional set size is read.  It is
            the truthful memory of a tree, it costs ten times a read of
            the status file, and it is refused for the processes of
            another user.
        page_size: The size of a memory page, in bytes.  The default is
            the page size of the machine.
        clock_ticks: The number of the clock ticks a second is worth.
            The default is the number of the machine.
    """

    def __init__(
        self,
        proc_root: Path = DEFAULT_PROC_ROOT,
        *,
        include_io: bool = True,
        include_pss: bool = True,
        page_size: Optional[int] = None,
        clock_ticks: Optional[int] = None,
    ) -> None:
        self._proc_root = Path(proc_root)
        self._include_io = include_io
        self._include_pss = include_pss
        self._page_size = page_size if page_size else os.sysconf("SC_PAGESIZE")
        self._clock_ticks = clock_ticks if clock_ticks else os.sysconf("SC_CLK_TCK")
        self._cpu_count = _machine_cpu_count()

    @property
    def proc_root(self) -> Path:
        """The root of the process filesystem the reader reads."""
        return self._proc_root

    def clock_ticks(self) -> int:
        """The number of the clock ticks a second is worth."""
        return self._clock_ticks

    def cpu_count(self) -> int:
        """The number of the processors of the machine."""
        return self._cpu_count

    def _process_dir(self, pid: int) -> Path:
        """The directory of a process under the root of the reader."""
        return self._proc_root / str(pid)

    def read_children(self, pid: int) -> Tuple[int, ...]:
        """Read the children of one process through the children files.

        The children of a process are the union of the children files of
        its threads.

        Args:
            pid: The identifier of the process.

        Returns:
            The identifiers of the children, without duplicates.
        """
        return self._children_or_unreadable(pid, set())

    def _children_or_unreadable(
        self, pid: int, unreadable: set
    ) -> Tuple[int, ...]:
        """Read the children of a process and note when there are none to read.

        A kernel without ``CONFIG_PROC_CHILDREN`` holds no children
        files at all.  The tree would then be silently incomplete, so
        the reader says so instead of reporting an empty tree as if it
        were the truth.

        Args:
            pid: The identifier of the process.
            unreadable: The set of the names of the fields that could
                not be read.  It is changed in place.

        Returns:
            The identifiers of the children.
        """
        task_dir = self._process_dir(pid) / _TASK_DIR
        try:
            entries = sorted(os.listdir(task_dir))
        except OSError:
            unreadable.add("children")
            logger.debug("The children of the pid %s could not be read.", pid)
            return ()

        children: List[int] = []
        read_any = False
        for entry in entries:
            if not entry.isdigit():
                continue
            text = read_text(task_dir / entry / _CHILDREN_FILE)
            if text is None:
                # The thread ended between the listing and the read.
                continue
            read_any = True
            for token in text.split():
                try:
                    children.append(int(token))
                except ValueError:
                    continue

        if not read_any:
            unreadable.add("children")
            logger.debug("The children of the pid %s could not be read.", pid)
            return ()
        return tuple(dict.fromkeys(children))

    def read_process(self, pid: int) -> Optional[RawProcess]:
        """Read the facts of one process.

        The file of the state of the process is the one that has to be
        there: without it there is no process to report.

        Args:
            pid: The identifier of the process.

        Returns:
            The facts of the process, or ``None`` when the process is
            gone or may not be looked into.
        """
        if pid <= 0:
            return None

        directory = self._process_dir(pid)
        unreadable: set = set()

        text = read_text(directory / _STAT_FILE)
        if text is None:
            logger.debug("The pid %s is gone and may not be looked at.", pid)
            return None
        stat = parse_stat(text)
        if stat is None:
            logger.debug("The file of the state of the pid %s is malformed.", pid)
            return None

        status: Dict[str, str] = {}
        status_text = read_text(directory / _STATUS_FILE)
        if status_text is None:
            unreadable.update(
                {
                    "uid",
                    "gid",
                    "voluntary_switches",
                    "involuntary_switches",
                    "hwm_bytes",
                    "swap_bytes",
                    "anon_bytes",
                    "file_bytes",
                    "shmem_bytes",
                }
            )
        else:
            status = parse_status(status_text)

        cmdline_bytes = read_bytes(directory / _CMDLINE_FILE)
        if cmdline_bytes is None:
            unreadable.add("cmdline")
            cmdline: Optional[str] = None
        else:
            parts = [
                part.decode("utf-8", "replace")
                for part in cmdline_bytes.split(b"\0")
                if part
            ]
            cmdline = " ".join(parts)

        rss_bytes = self._rss_bytes(status, stat, unreadable)
        pss_bytes = self._pss_bytes(directory, unreadable)
        io_counters = self._io_counters(directory, unreadable)

        uid = _parse_int(status.get("Uid", ""))
        gid = _parse_int(status.get("Gid", ""))
        if uid is None:
            unreadable.add("uid")
        if gid is None:
            unreadable.add("gid")

        voluntary = _parse_int(status.get("voluntary_ctxt_switches", ""))
        involuntary = _parse_int(status.get("nonvoluntary_ctxt_switches", ""))
        if voluntary is None:
            unreadable.add("voluntary_switches")
        if involuntary is None:
            unreadable.add("involuntary_switches")

        children = self._children_or_unreadable(pid, unreadable)

        if unreadable:
            logger.debug(
                "The pid %s: the fields %s could not be read.",
                pid,
                ", ".join(sorted(unreadable)),
            )

        return RawProcess(
            pid=stat.pid,
            ppid=stat.ppid,
            name=stat.comm,
            cmdline=cmdline,
            state=stat.state,
            uid=uid,
            gid=gid,
            threads=stat.num_threads,
            utime_ticks=stat.utime_ticks,
            stime_ticks=stat.stime_ticks,
            start_time_ticks=stat.start_time_ticks,
            rss_bytes=rss_bytes,
            pss_bytes=pss_bytes,
            vsz_bytes=stat.vsize_bytes,
            hwm_bytes=self._status_size(status, "VmHWM", "hwm_bytes", unreadable),
            swap_bytes=self._status_size(status, "VmSwap", "swap_bytes", unreadable),
            anon_bytes=self._status_size(status, "RssAnon", "anon_bytes", unreadable),
            file_bytes=self._status_size(status, "RssFile", "file_bytes", unreadable),
            shmem_bytes=self._status_size(status, "RssShmem", "shmem_bytes", unreadable),
            read_bytes=io_counters[0],
            write_bytes=io_counters[1],
            read_chars=io_counters[2],
            write_chars=io_counters[3],
            voluntary_switches=voluntary,
            involuntary_switches=involuntary,
            children=children,
            unreadable=frozenset(unreadable),
        )

    def _status_size(
        self, status: Dict[str, str], key: str, field: str, unreadable: set
    ) -> Optional[int]:
        """Read one size of the status file.

        Args:
            status: The values of the status file.
            key: The key of the value in the file.
            field: The name of the field, for the warning.
            unreadable: The set of the names of the fields that could
                not be read.  It is changed in place.

        Returns:
            The size in bytes, or ``None`` when the file does not hold
            the value.
        """
        if key not in status:
            unreadable.add(field)
            return None
        size = parse_size(status[key])
        if size is None:
            unreadable.add(field)
        return size

    def _rss_bytes(self, status: Dict[str, str], stat: StatInfo, unreadable: set) -> Optional[int]:
        """Read the resident set of a process.

        The status file holds the resident set in kibibytes.  When the
        file cannot be read, the pages of the state file are the second
        way to the same number.

        Args:
            status: The values of the status file.
            stat: The fields of the state file.
            unreadable: The set of the names of the fields that could
                not be read.  It is changed in place.

        Returns:
            The resident set in bytes, or ``None`` when neither file
            holds it.
        """
        if "VmRSS" in status:
            size = parse_size(status["VmRSS"])
            if size is not None:
                return size
        if stat.rss_pages > 0:
            return stat.rss_pages * self._page_size
        unreadable.add("rss_bytes")
        return None

    def _pss_bytes(self, directory: Path, unreadable: set) -> Optional[int]:
        """Read the proportional set size of a process.

        Args:
            directory: The directory of the process.
            unreadable: The set of the names of the fields that could
                not be read.  It is changed in place.

        Returns:
            The share in bytes, or ``None`` when the file could not be
            read or does not hold the value.
        """
        if not self._include_pss:
            return None
        text = read_text(directory / _ROLLUP_FILE)
        if text is None:
            unreadable.add("pss_bytes")
            return None
        values = parse_smaps_rollup(text)
        if "Pss" not in values:
            unreadable.add("pss_bytes")
            return None
        return values["Pss"]

    def _io_counters(self, directory: Path, unreadable: set) -> Tuple[Optional[int], ...]:
        """Read the I/O counters of a process.

        Args:
            directory: The directory of the process.
            unreadable: The set of the names of the fields that could
                not be read.  It is changed in place.

        Returns:
            The bytes read, the bytes written, the characters read and
            the characters written.
        """
        if not self._include_io:
            return (None, None, None, None)
        text = read_text(directory / _IO_FILE)
        if text is None:
            unreadable.update({"read_bytes", "write_bytes", "read_chars", "write_chars"})
            return (None, None, None, None)
        counters = parse_io(text)
        result = []
        for key, field in (
            ("read_bytes", "read_bytes"),
            ("write_bytes", "write_bytes"),
            ("rchar", "read_chars"),
            ("wchar", "write_chars"),
        ):
            if key in counters:
                result.append(counters[key])
            else:
                unreadable.add(field)
                result.append(None)
        return tuple(result)

    def read_tree(self, root_pid: int) -> List[RawProcess]:
        """Read the facts of a process and of every descendant of it.

        The tree is walked through the children files, depth first, the
        root first.  A process that is gone is left out - it is not an
        error, it is a process that ended.

        Args:
            root_pid: The identifier of the root of the tree.

        Returns:
            The records of the tree, depth first, the root first.
        """
        collected: List[RawProcess] = []
        seen: set = set()
        stack: List[int] = [root_pid]

        while stack:
            pid = stack.pop()
            if pid in seen:
                continue
            seen.add(pid)
            raw = self.read_process(pid)
            if raw is None:
                continue
            collected.append(raw)
            # The children are pushed in reverse, so the first child of
            # the process is the first one that is walked.
            stack.extend(reversed(raw.children))

        logger.debug("The tree of %s is read: processes=%s.", root_pid, len(collected))
        return collected


def _machine_cpu_count() -> int:
    """The number of the processors the process may run on.

    The affinity mask of the process is the honest answer: a service
    that is restricted to a subset of the processors of the machine
    reports that subset.

    Returns:
        The number of the processors, never zero.
    """
    getter = getattr(os, "sched_getaffinity", None)
    if getter is not None:
        try:
            count = len(getter(0))
            if count > 0:
                return count
        except OSError:
            pass
    return os.cpu_count() or 1
