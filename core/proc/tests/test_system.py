"""
The tests of the machine - what the whole machine is doing.

The tests run against a **synthetic** ``/proc``: the files of the
machine are written down, and the module reads them.

What is proved here:

* the memory and the swap of the machine are read in bytes;
* the load average is read as three numbers;
* one read of the machine is not enough for the share of its CPU - the
  share is a difference of two samples, and the monitor that keeps the
  sample before reports it.
"""

import pytest

from ..system import SystemMonitor, read_system
from .fixtures import ProcBuilder


def test_the_machine_is_read(tmp_path):
    """The memory, the swap and the load of the machine."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.machine()

    sample = read_system(tmp_path / "proc")

    assert sample.memory_total_bytes == 65536000 * 1024
    assert sample.memory_available_bytes == 50000000 * 1024
    assert sample.memory_used_bytes == 65536000 * 1024 - 50000000 * 1024
    assert sample.swap_total_bytes == 2097152 * 1024
    assert sample.swap_used_bytes == (2097152 - 1048576) * 1024
    assert sample.load_average == (0.50, 0.40, 0.30)
    assert sample.uptime_seconds == 12345.67
    assert sample.cpu_count >= 1


def test_one_read_of_the_machine_has_no_share_of_the_cpu(tmp_path):
    """A share needs two samples."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.machine()

    sample = read_system(tmp_path / "proc")

    assert sample.cpu_percent is None


def test_the_monitor_reports_the_share_of_the_cpu_of_the_machine(tmp_path):
    """The share is the share of the ticks that were not idle."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.machine(cpu=(100, 0, 200, 4000, 0, 0, 0, 0, 0, 0))
    monitor = SystemMonitor(tmp_path / "proc")

    first = monitor.sample()
    assert first.cpu_percent is None

    # 150 ticks in all, 50 of them idle.
    builder.set_cpu_ticks((150, 0, 250, 4050, 0, 0, 0, 0, 0, 0))
    second = monitor.sample()

    assert second.cpu_percent == pytest.approx(100.0 * (1 - 50 / 150))


def test_an_old_kernel_without_the_available_memory_is_understood(tmp_path):
    """The memory the machine can give away is worked out."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.machine(meminfo={"MemAvailable": ""})

    sample = read_system(tmp_path / "proc")

    assert sample.memory_available_bytes > 0
    assert sample.memory_used_bytes >= 0


def test_a_machine_that_cannot_be_read_is_empty(tmp_path):
    """A machine that says nothing does not raise."""
    sample = read_system(tmp_path / "proc")

    assert sample.memory_total_bytes == 0
    assert sample.load_average == (0.0, 0.0, 0.0)
    assert sample.uptime_seconds == 0.0
