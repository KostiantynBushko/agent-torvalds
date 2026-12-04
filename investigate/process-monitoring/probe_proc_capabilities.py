#!/usr/bin/env python3
"""
Probe what ``/proc`` gives a process monitor on this machine.

The probe is **read-only**: it opens files under ``/proc`` and reads them.
It starts a few short-lived processes of its own, so that it has a tree
with children to look at, and it ends them before it returns.

The questions the probe answers:

1. Where does the list of children live - ``/proc/<pid>/children`` or
   ``/proc/<pid>/task/<tid>/children``?
2. What does the CPU of a process cost to measure, and does the measured
   number agree with ``ps``?
3. What do the three ways of saying "memory" say - ``status``, ``statm``
   and ``smaps_rollup`` - and how far apart are they?
4. What is the cost of a sample: one field, one tree, one full scan?
5. What happens to a child whose parent dies?

Usage::

    python investigate/process-monitoring/probe_proc_capabilities.py

The output is the evidence of ``docs/proposals/process_monitoring.md``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple

PROC = Path("/proc")
CLOCK_TICKS = os.sysconf("SC_CLK_TCK")
PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")


def heading(title: str) -> None:
    """Print a section heading.

    Args:
        title: The title of the section.
    """
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)


def read(path: Path) -> Optional[str]:
    """Read a file under ``/proc``, and survive the refusal to read it.

    Args:
        path: The file to read.

    Returns:
        The content of the file, or ``None`` when it cannot be read.
    """
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None


def parse_stat(pid: int) -> Optional[Tuple[str, List[str]]]:
    """Split ``/proc/<pid>/stat`` into the command and the fields after it.

    The command sits in brackets and may hold spaces **and brackets**, so
    the fields that follow it are found from the **last** bracket.

    Args:
        pid: The pid of the process.

    Returns:
        The command and the fields after it, or ``None`` when the process
        is gone.
    """
    raw = read(PROC / str(pid) / "stat")
    if raw is None:
        return None
    end = raw.rfind(")")
    if end < 0:
        return None
    command = raw[raw.find("(") + 1:end]
    return command, raw[end + 2:].split()


def cpu_ticks(pid: int) -> Optional[int]:
    """The CPU time of a process, in clock ticks.

    Args:
        pid: The pid of the process.

    Returns:
        The sum of the user time and the system time, or ``None``.
    """
    parsed = parse_stat(pid)
    if parsed is None:
        return None
    _, fields = parsed
    if len(fields) < 13:
        return None
    return int(fields[11]) + int(fields[12])


def children_of(pid: int) -> List[int]:
    """The direct children of a process, through the children files.

    The children file of a **thread** holds the children that **that
    thread** started, so the children of a process are the union of the
    files of all of its threads.

    Args:
        pid: The pid of the process.

    Returns:
        The pids of the direct children.
    """
    found: List[int] = []
    task_dir = PROC / str(pid) / "task"
    try:
        threads = sorted(task_dir.iterdir())
    except OSError:
        return found
    for thread in threads:
        content = read(thread / "children")
        if not content:
            continue
        for token in content.split():
            try:
                child = int(token)
            except ValueError:
                continue
            if child not in found:
                found.append(child)
    return found


def tree_of(pid: int) -> List[int]:
    """The process and everything below it.

    Args:
        pid: The pid of the process.

    Returns:
        The pids of the process and of its descendants.
    """
    seen = [pid]
    pending = [pid]
    while pending:
        current = pending.pop()
        for child in children_of(current):
            if child not in seen:
                seen.append(child)
                pending.append(child)
    return seen


def kilobytes(text: Optional[str], prefix: str) -> Optional[int]:
    """Read a ``<number> kB`` line of a kernel file.

    Args:
        text: The content of the file.
        prefix: The name of the field.

    Returns:
        The number of kilobytes, or ``None``.
    """
    if not text:
        return None
    for line in text.splitlines():
        if line.startswith(prefix):
            parts = line.split()
            # The kernel separates the name of the field from its value
            # with a tab, and the value from its unit with a space.
            if len(parts) >= 3 and parts[-1] == "kB":
                try:
                    return int(parts[-2])
                except ValueError:
                    return None
    return None


def section_children_file() -> None:
    """Where the list of children lives."""
    heading("1. The children file")
    me = os.getpid()
    print(f"kernel: {os.uname().release}")
    print(f"/proc/<pid>/children           exists: {(PROC / str(me) / 'children').exists()}")
    task_dir = PROC / str(me) / "task" / str(me)
    print(f"/proc/<pid>/task/<tid>/children exists: {(task_dir / 'children').exists()}")

    child = subprocess.Popen(["sleep", "20"])
    time.sleep(0.3)
    try:
        print(f"children of this process: {children_of(me)}")
        print(f"the child {child.pid} is in /proc: {parse_stat(child.pid) is not None}")
    finally:
        child.terminate()
        child.wait()


def section_cpu() -> None:
    """The CPU of a process, measured against ``ps``."""
    heading("2. The CPU of a process")
    child = subprocess.Popen(
        ["python3", "-c", "import time\nt = time.time()\nwhile time.time() - t < 4:\n    pass"]
    )
    time.sleep(0.5)
    try:
        before = cpu_ticks(child.pid)
        start = time.monotonic()
        time.sleep(2.0)
        after = cpu_ticks(child.pid)
        elapsed = time.monotonic() - start
        percent = (after - before) / CLOCK_TICKS / elapsed * 100
        print(f"CLOCK_TCK = {CLOCK_TICKS}, ticks {before} -> {after}, wall {elapsed:.3f}s")
        print(f"measured CPU = {percent:.1f}%   (one core is 100%)")
        try:
            out = subprocess.run(
                ["ps", "-o", "pid,pcpu,comm", "-p", str(child.pid)],
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout
            print("ps says:\n" + out)
        except (OSError, subprocess.SubprocessError):
            print("ps is not available on this machine")
    finally:
        child.terminate()
        child.wait()


def section_tree() -> None:
    """The CPU of a whole tree, measured against ``ps``."""
    heading("3. The CPU of a tree")
    shell = subprocess.Popen(
        [
            "bash",
            "-c",
            "python3 -c 'import time; t=time.time()\nwhile time.time()-t<6: pass' & "
            "python3 -c 'import time; t=time.time()\nwhile time.time()-t<6: pass' & wait",
        ]
    )
    time.sleep(1.0)
    try:
        pids = tree_of(shell.pid)
        print(f"the tree of the shell: {pids}")
        before = {pid: cpu_ticks(pid) for pid in pids}
        start = time.monotonic()
        time.sleep(2.0)
        elapsed = time.monotonic() - start
        after = {pid: cpu_ticks(pid) for pid in pids}
        burned = 0
        for pid in pids:
            if before[pid] is not None and after[pid] is not None:
                burned += after[pid] - before[pid]
        percent = burned / CLOCK_TICKS / elapsed * 100
        print(f"the CPU of the whole tree = {percent:.1f}%   (one core is 100%)")
        try:
            out = subprocess.run(
                ["ps", "-o", "pid,ppid,pcpu,rss,comm", "--ppid", str(shell.pid),
                 "-p", str(shell.pid)],
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout
            print("ps says:\n" + out)
        except (OSError, subprocess.SubprocessError):
            print("ps is not available on this machine")
    finally:
        shell.terminate()
        shell.wait()


def section_memory() -> None:
    """The three ways of saying how much memory a process holds."""
    heading("4. The memory of a process")
    child = subprocess.Popen(
        ["python3", "-c", "x = bytearray(64 * 1024 * 1024)\nimport time\ntime.sleep(4)"]
    )
    time.sleep(1.0)
    try:
        status = read(PROC / str(child.pid) / "status")
        rollup = read(PROC / str(child.pid) / "smaps_rollup")
        statm = read(PROC / str(child.pid) / "statm")
        print(f"status VmRSS     : {kilobytes(status, 'VmRSS:')} kB")
        print(f"status VmHWM     : {kilobytes(status, 'VmHWM:')} kB")
        print(f"status RssAnon   : {kilobytes(status, 'RssAnon:')} kB")
        print(f"rollup Rss       : {kilobytes(rollup, 'Rss:')} kB")
        print(f"rollup Pss       : {kilobytes(rollup, 'Pss:')} kB")
        print(f"rollup Swap      : {kilobytes(rollup, 'Swap:')} kB")
        if statm:
            pages = int(statm.split()[1])
            print(f"statm resident   : {pages} pages = {pages * PAGE_SIZE // 1024} kB")
    finally:
        child.terminate()
        child.wait()

    heading("5. Two processes that share the same library")
    first = subprocess.Popen(["python3", "-c", "import time\ntime.sleep(4)"])
    second = subprocess.Popen(["python3", "-c", "import time\ntime.sleep(4)"])
    time.sleep(1.0)
    try:
        total_rss = 0
        total_pss = 0
        for pid in (first.pid, second.pid):
            status = read(PROC / str(pid) / "status")
            rollup = read(PROC / str(pid) / "smaps_rollup")
            rss = kilobytes(status, "VmRSS:") or 0
            pss = kilobytes(rollup, "Pss:") or 0
            total_rss += rss
            total_pss += pss
            print(f"pid {pid}: RSS = {rss} kB, PSS = {pss} kB")
        print(f"sum of RSS = {total_rss} kB, sum of PSS = {total_pss} kB")
        print(f"the shared part counted twice by RSS: {total_rss - total_pss} kB")
    finally:
        first.terminate()
        second.terminate()
        first.wait()
        second.wait()


def section_cost() -> None:
    """What a sample costs."""
    heading("6. The cost of a sample")
    me = os.getpid()

    start = time.perf_counter()
    count = 0
    try:
        entries = list(PROC.iterdir())
    except OSError:
        entries = []
    for entry in entries:
        if entry.name.isdigit():
            if parse_stat(int(entry.name)) is not None:
                count += 1
    full_scan = time.perf_counter() - start
    print(f"a full scan of /proc: {count} processes in {full_scan * 1000:.1f} ms")

    start = time.perf_counter()
    for _ in range(100):
        children_of(me)
    tree_walk = (time.perf_counter() - start) / 100
    print(f"one tree walk through the children files: {tree_walk * 1000:.3f} ms")

    for name in ("stat", "status", "statm", "io", "smaps_rollup"):
        target = PROC / str(me) / name
        if not target.exists():
            print(f"{name:14} missing")
            continue
        start = time.perf_counter()
        for _ in range(200):
            read(target)
        print(f"{name:14} {(time.perf_counter() - start) / 200 * 1000:.3f} ms per read")


def section_orphan() -> None:
    """What happens to a child whose parent dies."""
    heading("7. The child of a process that dies")
    parent = subprocess.Popen(
        [
            "python3",
            "-c",
            "import subprocess, time\nsubprocess.Popen(['sleep', '20'])\ntime.sleep(20)",
        ]
    )
    time.sleep(0.5)
    kids = children_of(parent.pid)
    print(f"children of the parent: {kids}")
    parent.kill()
    parent.wait()
    time.sleep(0.5)
    for kid in kids:
        parsed = parse_stat(kid)
        if parsed is None:
            print(f"the child {kid} is gone")
            continue
        _, fields = parsed
        print(f"the child {kid} lives on: state={fields[0]}, new parent={fields[1]}")


def section_permissions() -> None:
    """What may be read of the processes of other users."""
    heading("8. The processes of other users")
    rows: List[Tuple[str, str, str, str]] = []
    try:
        entries = sorted(
            (e for e in PROC.iterdir() if e.name.isdigit()),
            key=lambda e: int(e.name),
        )
    except OSError:
        entries = []
    for entry in entries:
        status = read(entry / "status")
        if status is None:
            continue
        uid = "?"
        for line in status.splitlines():
            if line.startswith("Uid:"):
                uid = line.split()[1]
                break
        rollup = "readable" if read(entry / "smaps_rollup") is not None else "refused"
        io_state = "readable" if read(entry / "io") is not None else "refused"
        rows.append((entry.name, uid, rollup, io_state))
    print(f"{'pid':>8} {'uid':>8}  {'smaps_rollup':<12} io")
    for row in rows[:10]:
        print(f"{row[0]:>8} {row[1]:>8}  {row[2]:<12} {row[3]}")
    print(f"({len(rows)} processes in total)")


def main() -> int:
    """Run every section of the probe.

    Returns:
        The exit code of the probe.
    """
    print(f"python {sys.version.split()[0]}, kernel {os.uname().release}")
    print(f"CLOCK_TCK = {CLOCK_TICKS}, page size = {PAGE_SIZE}")
    section_children_file()
    section_cpu()
    section_tree()
    section_memory()
    section_cost()
    section_orphan()
    section_permissions()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
