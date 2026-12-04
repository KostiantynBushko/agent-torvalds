"""
The machine - what the whole machine is doing.

The module reads three files of the kernel:

* ``/proc/stat`` - the CPU of the machine, counted in ticks, the same
  way the CPU of a process is counted.  The share of the CPU of the
  machine is therefore a **difference of two samples**, exactly like
  the share of the CPU of a process;
* ``/proc/meminfo`` - the memory and the swap of the machine;
* ``/proc/loadavg`` - the load average.

The rules the module keeps:

* **A share needs two samples.**  :func:`read_system` reads the
  machine once and has no share to report: ``cpu_percent`` is
  ``None``.  :class:`SystemMonitor` keeps the sample before and
  reports the difference.
* **The root of ``/proc`` is a parameter**, so the module can be
  tested against a synthetic ``/proc``.
* **The machine writes to the log under the DEBUG level, and nothing
  else.**  The module is a library: it never configures the logging
  and it never adds a handler.

Category: Core
Retriever Keywords: system, cpu, memory, load, uptime, proc, telemetry
"""

import logging
import os
from pathlib import Path
from typing import Dict, Optional, Tuple

from .model import SystemSample
from .reader import DEFAULT_PROC_ROOT, parse_size, read_text

#: The logger of the module.
#:
#: The module is a **library**: it never configures the logging, it
#: never adds a handler, and it never writes a record above the
#: **DEBUG** level.
logger = logging.getLogger(__name__)

#: The names of the files of the machine.
_STAT_FILE = "stat"
_MEMINFO_FILE = "meminfo"
_LOADAVG_FILE = "loadavg"
_UPTIME_FILE = "uptime"


def _read_cpu_ticks(path: Path) -> Optional[Tuple[int, int]]:
    """Read the ticks of the CPU of the machine.

    The first line of ``/proc/stat`` holds the CPU of the machine as a
    whole: the user ticks, the nice ticks, the system ticks, the idle
    ticks and the rest.

    Args:
        path: The path of the file.

    Returns:
        The total of the ticks, and the ticks the machine spent idle -
        or ``None`` when the file could not be read.
    """
    text = read_text(path)
    if text is None:
        logger.debug("The ticks of the CPU of the machine could not be read.")
        return None
    for line in text.splitlines():
        if not line.startswith("cpu "):
            continue
        fields = line.split()[1:]
        ticks = []
        for field in fields:
            try:
                ticks.append(int(field))
            except ValueError:
                ticks.append(0)
        if not ticks:
            return None
        total = sum(ticks)
        # The fourth field is the idle time, the fifth the time the
        # machine waited for the disk - both are idle as far as the
        # work of the machine is concerned.
        idle = ticks[3] if len(ticks) > 3 else 0
        if len(ticks) > 4:
            idle += ticks[4]
        return total, idle
    logger.debug("The file of the CPU of the machine holds no line of the CPU.")
    return None


def _read_meminfo(path: Path) -> Dict[str, int]:
    """Read the memory of the machine.

    The values of ``/proc/meminfo`` are in kibibytes.

    Args:
        path: The path of the file.

    Returns:
        The values of the file, in bytes, by key.
    """
    text = read_text(path)
    if text is None:
        logger.debug("The memory of the machine could not be read.")
        return {}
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


def _read_load_average(path: Path) -> Tuple[float, float, float]:
    """Read the load average of the machine.

    Args:
        path: The path of the file.

    Returns:
        The load average of one minute, five minutes and fifteen
        minutes.  Zeros when the file could not be read.
    """
    text = read_text(path)
    if text is None:
        logger.debug("The load average of the machine could not be read.")
        return (0.0, 0.0, 0.0)
    fields = text.split()
    values = []
    for field in fields[:3]:
        try:
            values.append(float(field))
        except ValueError:
            values.append(0.0)
    while len(values) < 3:
        values.append(0.0)
    return (values[0], values[1], values[2])


def _read_uptime(path: Path) -> float:
    """Read the seconds the machine has been up.

    Args:
        path: The path of the file.

    Returns:
        The seconds, zero when the file could not be read.
    """
    text = read_text(path)
    if text is None:
        logger.debug("The uptime of the machine could not be read.")
        return 0.0
    fields = text.split()
    if not fields:
        return 0.0
    try:
        return float(fields[0])
    except ValueError:
        return 0.0


def _cpu_count() -> int:
    """The number of the processors the process may run on.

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


def read_system(proc_root: Path = DEFAULT_PROC_ROOT) -> SystemSample:
    """Read the machine.

    One read of the machine is not enough for the share of its CPU:
    the kernel counts the CPU of the machine in cumulative ticks, the
    same way it counts the CPU of a process.  The share is a
    difference of two samples - :func:`read_system` has no sample
    before, therefore its ``cpu_percent`` is ``None``.

    Args:
        proc_root: The root of the process filesystem.

    Returns:
        The sample of the machine.
    """
    root = Path(proc_root)
    memory = _read_meminfo(root / _MEMINFO_FILE)

    total = memory.get("MemTotal", 0)
    available = memory.get("MemAvailable")
    if available is None:
        # An old kernel does not know the memory that is available.
        available = (
            memory.get("MemFree", 0)
            + memory.get("Buffers", 0)
            + memory.get("Cached", 0)
            + memory.get("SReclaimable", 0)
            - memory.get("Shmem", 0)
        )
        available = max(available, 0)

    swap_total = memory.get("SwapTotal", 0)
    swap_used = max(swap_total - memory.get("SwapFree", 0), 0)

    return SystemSample(
        cpu_percent=None,
        cpu_count=_cpu_count(),
        load_average=_read_load_average(root / _LOADAVG_FILE),
        memory_total_bytes=total,
        memory_available_bytes=available,
        memory_used_bytes=max(total - available, 0),
        swap_total_bytes=swap_total,
        swap_used_bytes=swap_used,
        uptime_seconds=_read_uptime(root / _UPTIME_FILE),
    )


class SystemMonitor:
    """The machine, read over and over again.

    The monitor keeps the sample before, and reports the difference:
    the share of the CPU of the machine is the share of the ticks that
    were not idle, over the share of all the ticks.

    Args:
        proc_root: The root of the process filesystem.
    """

    def __init__(self, proc_root: Path = DEFAULT_PROC_ROOT) -> None:
        self._proc_root = Path(proc_root)
        self._previous_ticks: Optional[Tuple[int, int]] = None

    def sample(self) -> SystemSample:
        """Read the machine and report the share of its CPU.

        Returns:
            The sample of the machine.  The first sample has no share:
            ``cpu_percent`` is ``None``.
        """
        ticks = _read_cpu_ticks(self._proc_root / _STAT_FILE)
        sample = read_system(self._proc_root)

        percent: Optional[float] = None
        if ticks is not None and self._previous_ticks is not None:
            total_delta = ticks[0] - self._previous_ticks[0]
            idle_delta = ticks[1] - self._previous_ticks[1]
            if total_delta > 0:
                percent = (1.0 - idle_delta / total_delta) * 100.0

        if ticks is not None:
            self._previous_ticks = ticks

        if percent is None:
            result = sample
        else:
            result = SystemSample(
                cpu_percent=percent,
                cpu_count=sample.cpu_count,
                load_average=sample.load_average,
                memory_total_bytes=sample.memory_total_bytes,
                memory_available_bytes=sample.memory_available_bytes,
                memory_used_bytes=sample.memory_used_bytes,
                swap_total_bytes=sample.swap_total_bytes,
                swap_used_bytes=sample.swap_used_bytes,
                uptime_seconds=sample.uptime_seconds,
            )

        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "The machine: cpu=%s, load=%s, memory=%s of %s bytes, "
                "swap=%s of %s bytes, uptime=%s seconds.",
                "none" if result.cpu_percent is None else f"{result.cpu_percent:.2f}%",
                ", ".join(f"{value:.2f}" for value in result.load_average),
                result.memory_used_bytes,
                result.memory_total_bytes,
                result.swap_used_bytes,
                result.swap_total_bytes,
                int(result.uptime_seconds),
            )
        return result
