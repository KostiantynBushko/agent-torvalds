"""
The synthetic ``/proc`` the tests of the module are read against.

The tests of the module never start a process to have a tree to look
at.  They build a **synthetic** ``/proc`` - a directory of files that
hold the same text the kernel writes - and the reader reads that.

The builder writes the files the way the kernel writes them: the state
file with the name of the command in parentheses, the status file with
the values separated by a **tab**, the rollup file with the header of
the mapping above the summary, and the command line with the arguments
separated by a NUL byte.

A file can be **refused** - the mode of the file is set so that the
reader may not open it.  That is what the kernel does with the file of
a process of another user.
"""

import shutil
from pathlib import Path
from typing import Dict, Optional, Sequence

#: The state file of a process.
STAT = "stat"

#: The status file of a process.
STATUS = "status"

#: The I/O file of a process.
IO = "io"

#: The rollup file of a process.
ROLLUP = "smaps_rollup"

#: The command line of a process.
CMDLINE = "cmdline"

#: The files a test may refuse.
REFUSABLE = (STATUS, IO, ROLLUP, CMDLINE)


class ProcBuilder:
    """Builds a synthetic ``/proc``.

    Args:
        root: The directory the synthetic ``/proc`` is built in.
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._stats: Dict[int, Dict[str, object]] = {}

    # ------------------------------------------------------------------
    # The processes
    # ------------------------------------------------------------------

    def process(
        self,
        pid: int,
        *,
        comm: str = "proc",
        state: str = "S",
        ppid: int = 0,
        utime: int = 0,
        stime: int = 0,
        threads: int = 1,
        starttime: int = 1000,
        vsize: int = 4096,
        rss_pages: int = 1,
        status: Optional[Dict[str, str]] = None,
        io: Optional[Dict[str, int]] = None,
        rollup: Optional[Dict[str, int]] = None,
        cmdline: Optional[Sequence[str]] = None,
        children: Sequence[int] = (),
        refuse: Sequence[str] = (),
        tid: Optional[int] = None,
    ) -> "ProcBuilder":
        """Write the files of one process.

        Args:
            pid: The identifier of the process.
            comm: The name of the command, as the kernel truncates it.
            state: The state of the process.
            ppid: The identifier of the parent of the process.
            utime: The user-mode ticks of the process.
            stime: The kernel-mode ticks of the process.
            threads: The number of the threads of the process.
            starttime: The tick at which the process started.
            vsize: The virtual size of the process, in bytes.
            rss_pages: The resident set of the process, in pages.
            status: The values of the status file, over the defaults.
            io: The counters of the I/O file, over the defaults.
            rollup: The values of the rollup file, in kibibytes, over
                the defaults.
            cmdline: The arguments of the command line.  ``None`` leaves
                the file out.
            children: The children of the process.
            refuse: The files the reader may not open.
            tid: The identifier of the thread that holds the children
                file.  The default is the identifier of the process.

        Returns:
            The builder, so the calls can be chained.
        """
        directory = self.root / str(pid)
        directory.mkdir(parents=True, exist_ok=True)

        self._stats[pid] = {
            "comm": comm,
            "state": state,
            "ppid": ppid,
            "utime": utime,
            "stime": stime,
            "threads": threads,
            "starttime": starttime,
            "vsize": vsize,
            "rss_pages": rss_pages,
        }
        self._write_stat(pid)

        (directory / STATUS).write_text(
            self._status_text(pid, status or {}), encoding="utf-8"
        )
        (directory / IO).write_text(self._io_text(io or {}), encoding="utf-8")
        (directory / ROLLUP).write_text(
            self._rollup_text(rollup or {}), encoding="utf-8"
        )
        if cmdline is not None:
            (directory / CMDLINE).write_bytes(
                b"".join(argument.encode("utf-8") + b"\0" for argument in cmdline)
            )

        self.set_children(pid, children, tid=tid)

        for name in refuse:
            if name in REFUSABLE:
                (directory / name).chmod(0o000)

        return self

    def set_ticks(self, pid: int, utime: int, stime: int) -> "ProcBuilder":
        """Write new ticks into the state file of a process.

        Args:
            pid: The identifier of the process.
            utime: The user-mode ticks of the process.
            stime: The kernel-mode ticks of the process.

        Returns:
            The builder, so the calls can be chained.
        """
        self._stats[pid]["utime"] = utime
        self._stats[pid]["stime"] = stime
        self._write_stat(pid)
        return self

    def set_start_time(self, pid: int, starttime: int) -> "ProcBuilder":
        """Write a new start time into the state file of a process.

        It is what the kernel does when it gives a pid to another
        process.

        Args:
            pid: The identifier of the process.
            starttime: The tick at which the process started.

        Returns:
            The builder, so the calls can be chained.
        """
        self._stats[pid]["starttime"] = starttime
        self._write_stat(pid)
        return self

    def set_children(
        self, pid: int, children: Sequence[int], tid: Optional[int] = None
    ) -> "ProcBuilder":
        """Write the children file of a process.

        Args:
            pid: The identifier of the process.
            children: The children of the process.
            tid: The identifier of the thread that holds the file.  The
                default is the identifier of the process.

        Returns:
            The builder, so the calls can be chained.
        """
        thread = pid if tid is None else tid
        task = self.root / str(pid) / "task" / str(thread)
        task.mkdir(parents=True, exist_ok=True)
        (task / "children").write_text(
            " ".join(str(child) for child in children) + "\n", encoding="utf-8"
        )
        return self

    def add_thread(self, pid: int, tid: int, children: Sequence[int]) -> "ProcBuilder":
        """Add a thread to a process, with its own children file.

        The children of a process are the union of the children files of
        its threads.

        Args:
            pid: The identifier of the process.
            tid: The identifier of the thread.
            children: The children the thread started.

        Returns:
            The builder, so the calls can be chained.
        """
        return self.set_children(pid, children, tid=tid)

    def remove(self, pid: int) -> "ProcBuilder":
        """Take a process away, the way the kernel does when it ends.

        Args:
            pid: The identifier of the process.

        Returns:
            The builder, so the calls can be chained.
        """
        directory = self.root / str(pid)
        if directory.exists():
            shutil.rmtree(directory)
        self._stats.pop(pid, None)
        return self

    # ------------------------------------------------------------------
    # The machine
    # ------------------------------------------------------------------

    def machine(
        self,
        *,
        cpu: Sequence[int] = (100, 0, 200, 4000, 0, 0, 0, 0, 0, 0),
        meminfo: Optional[Dict[str, str]] = None,
        loadavg: str = "0.50 0.40 0.30 2/345 6789",
        uptime: str = "12345.67 20000.00",
    ) -> "ProcBuilder":
        """Write the files of the machine.

        Args:
            cpu: The ticks of the CPU of the machine: the user ticks,
                the nice ticks, the system ticks, the idle ticks and the
                rest.
            meminfo: The values of the memory of the machine, over the
                defaults.
            loadavg: The load average of the machine.
            uptime: The seconds the machine has been up.

        Returns:
            The builder, so the calls can be chained.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "stat").write_text(
            "cpu  " + " ".join(str(value) for value in cpu) + "\n",
            encoding="utf-8",
        )
        (self.root / "meminfo").write_text(
            self._meminfo_text(meminfo or {}), encoding="utf-8"
        )
        (self.root / "loadavg").write_text(loadavg + "\n", encoding="utf-8")
        (self.root / "uptime").write_text(uptime + "\n", encoding="utf-8")
        return self

    def set_cpu_ticks(self, cpu: Sequence[int]) -> "ProcBuilder":
        """Write new ticks into the file of the CPU of the machine.

        Args:
            cpu: The ticks of the CPU of the machine.

        Returns:
            The builder, so the calls can be chained.
        """
        (self.root / "stat").write_text(
            "cpu  " + " ".join(str(value) for value in cpu) + "\n",
            encoding="utf-8",
        )
        return self

    @staticmethod
    def _meminfo_text(extra: Dict[str, str]) -> str:
        """The text of the memory file of the machine."""
        values = {
            "MemTotal": "65536000 kB",
            "MemFree": "10000000 kB",
            "MemAvailable": "50000000 kB",
            "Buffers": "1000 kB",
            "Cached": "9000 kB",
            "SReclaimable": "2000 kB",
            "Shmem": "500 kB",
            "SwapTotal": "2097152 kB",
            "SwapFree": "1048576 kB",
        }
        values.update(extra)
        lines = [f"{key}: {value}" for key, value in values.items()]
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------------------
    # The files
    # ------------------------------------------------------------------

    def _write_stat(self, pid: int) -> None:
        """Write the state file of a process."""
        values = self._stats[pid]
        fields = [
            str(pid),
            "({})".format(values["comm"]),
            str(values["state"]),
            str(values["ppid"]),
            str(values["ppid"]),  # the group of the processes
            str(values["ppid"]),  # the session
            "0",  # the terminal
            "-1",  # the group of the terminal
            "0",  # the flags
            "0",  # the minor faults
            "0",  # the minor faults of the children
            "0",  # the major faults
            "0",  # the major faults of the children
            str(values["utime"]),
            str(values["stime"]),
            "0",  # the user ticks of the children
            "0",  # the system ticks of the children
            "20",  # the priority
            "0",  # the niceness
            str(values["threads"]),
            "0",  # the time of the last alarm
            str(values["starttime"]),
            str(values["vsize"]),
            str(values["rss_pages"]),
            "18446744073709551615",  # the limit of the resident set
        ]
        (self.root / str(pid) / STAT).write_text(" ".join(fields) + "\n", encoding="utf-8")

    @staticmethod
    def _status_text(pid: int, extra: Dict[str, str]) -> str:
        """The text of the status file of a process.

        The values are separated by a **tab**, the way the kernel
        writes them.
        """
        values = {
            "Name": "proc",
            "State": "S (sleeping)",
            "Tgid": str(pid),
            "Pid": str(pid),
            "PPid": "1",
            "Uid": "1000\t1000\t1000\t1000",
            "Gid": "1000\t1000\t1000\t1000",
            "Threads": "1",
            "voluntary_ctxt_switches": "5",
            "nonvoluntary_ctxt_switches": "2",
            "VmPeak": "4096 kB",
            "VmSize": "4096 kB",
            "VmHWM": "1024 kB",
            "VmRSS": "1024 kB",
            "RssAnon": "512 kB",
            "RssFile": "512 kB",
            "RssShmem": "0 kB",
            "VmSwap": "0 kB",
        }
        values.update(extra)
        lines = []
        for key, value in values.items():
            if key in ("Uid", "Gid"):
                value = "\t".join(value.split("\t")[:4])
            lines.append(f"{key}:\t{value}")
        return "\n".join(lines) + "\n"

    @staticmethod
    def _io_text(extra: Dict[str, int]) -> str:
        """The text of the I/O file of a process."""
        values = {
            "rchar": 1000,
            "wchar": 2000,
            "syscr": 10,
            "syscw": 20,
            "read_bytes": 3000,
            "write_bytes": 4000,
            "cancelled_write_bytes": 0,
        }
        values.update(extra)
        lines = [f"{key}: {value}" for key, value in values.items()]
        return "\n".join(lines) + "\n"

    @staticmethod
    def _rollup_text(extra: Dict[str, int]) -> str:
        """The text of the rollup file of a process.

        The first line is the header of the mapping, the way the kernel
        writes it.  The values behind it are in kibibytes.
        """
        values = {
            "Rss": 1024,
            "Pss": 768,
            "Pss_Dirty": 256,
            "Pss_Anon": 256,
            "Pss_File": 512,
            "Pss_Shmem": 0,
            "Shared_Clean": 512,
            "Private_Clean": 256,
            "Private_Dirty": 256,
            "Swap": 0,
        }
        values.update(extra)
        lines = ["00400000-00452000 r-xp 00000000 08:02 173429 /bin/cat"]
        lines.extend(f"{key}: {value:>16} kB" for key, value in values.items())
        return "\n".join(lines) + "\n"
