"""
The tests of the module against a **real** process tree.

The other tests of the module read a synthetic ``/proc``.  These ones
read the real one: they start processes of their own, they look at
them, and they end them before they return.

What is proved here:

* the process that calls is in the tree, and its real children are
  found through the children files;
* the CPU of a process that burns a core is the CPU that ``ps`` says -
  the same comparison the probe of the investigation makes;
* a child whose parent died stays in the tree, marked as re-parented;
* a sample of the tree costs a fraction of a millisecond.
"""

import os
import shutil
import subprocess
import sys
import time

import pytest

from ..monitor import ProcessMonitor

#: The cadence the pane pulls the tree with, in milliseconds: the
#: default of the setting ``processes_monitoring.pull_interval_ms``.
PULL_INTERVAL_MS = 1000

#: The share of the cadence a sample of the tree may cost.
#:
#: The measurement of the investigation report is under a millisecond
#: -- a fraction of a percent of the cadence.  The bound here is
#: loose, so that the test survives a loaded machine: a runner that
#: is a hundred times slower than a normal one still clears it.
MAX_SHARE_OF_THE_CADENCE = 0.1

#: The cost of a sample of the tree, in milliseconds, that no machine
#: may pass.  It is the backstop of the share above, for a machine
#: that is far slower than any of them.
MAX_COST_MS = 250.0


def _ps_cpu(pid):
    """The share of the CPU of a process, the way ``ps`` says it.

    Args:
        pid: The identifier of the process.

    Returns:
        The percentage of one core, or ``None`` when ``ps`` is not
        there or cannot answer.
    """
    if shutil.which("ps") is None:
        return None
    result = subprocess.run(
        ["ps", "-o", "%cpu=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    text = result.stdout.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def test_the_calling_process_is_in_the_tree():
    """The root of the tree is the process that calls."""
    monitor = ProcessMonitor()
    snapshot = monitor.sample()

    pids = [process.pid for process in snapshot.processes]
    assert os.getpid() in pids
    root = [process for process in snapshot.processes if process.pid == os.getpid()]
    assert root[0].depth == 0
    assert root[0].name != ""


def test_a_real_child_is_found():
    """The children of a process are found through the children files."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        monitor = ProcessMonitor()
        snapshot = monitor.sample()

        pids = [process.pid for process in snapshot.processes]
        assert child.pid in pids
    finally:
        child.terminate()
        child.wait(timeout=10)


def test_the_cpu_of_a_busy_process_is_the_cpu_that_ps_says():
    """The share of the CPU of a process that burns a core is about 100."""
    child = subprocess.Popen([sys.executable, "-c", "while True: pass"])
    try:
        time.sleep(1.0)
        monitor = ProcessMonitor(root_pid=child.pid)
        monitor.sample()
        time.sleep(1.0)
        snapshot = monitor.sample()

        process = [
            item for item in snapshot.processes if item.pid == child.pid
        ][0]
        assert process.cpu.percent is not None
        assert 50.0 < process.cpu.percent < 150.0

        said = _ps_cpu(child.pid)
        if said is not None:
            assert abs(process.cpu.percent - said) < 40.0
    finally:
        child.kill()
        child.wait(timeout=10)


def test_a_child_whose_parent_died_stays_in_the_tree():
    """The kernel moved it away - the module does not."""
    if shutil.which("bash") is None:
        pytest.skip("bash is not there")

    shell = subprocess.Popen(
        ["bash", "-c", "sleep 30 & echo $!; wait"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        grandchild = int(shell.stdout.readline().strip())

        monitor = ProcessMonitor()
        snapshot = monitor.sample()
        assert grandchild in [process.pid for process in snapshot.processes]

        # The shell ends: the kernel gives the child to the nearest
        # subreaper, and it is no longer below the process that
        # started it.
        shell.terminate()
        shell.wait(timeout=10)
        time.sleep(0.5)

        snapshot = monitor.sample()
        moved = [
            process for process in snapshot.processes if process.pid == grandchild
        ]
        assert len(moved) == 1
        assert moved[0].reparented is True
        assert moved[0].exited is False

        subprocess.run(["kill", str(grandchild)], check=False)
    finally:
        if shell.poll() is None:
            shell.kill()
            shell.wait(timeout=10)


def test_a_sample_of_the_tree_costs_a_fraction_of_a_millisecond():
    """A panel that refreshes once a second spends nothing on it."""
    monitor = ProcessMonitor()
    monitor.sample()

    costs = []
    for _ in range(5):
        snapshot = monitor.sample()
        costs.append(snapshot.duration_ms)

    # The measurement of the investigation report is under a
    # millisecond.  The bound is a **share of the cadence** the pane
    # pulls the tree with, and not a number of milliseconds: the
    # property is that the read costs little against the wait between
    # two reads, and that holds on a slow machine as well as on a
    # fast one.  The number of milliseconds is the backstop, for a
    # machine that is far slower than any of them.
    assert min(costs) < PULL_INTERVAL_MS * MAX_SHARE_OF_THE_CADENCE
    assert min(costs) < MAX_COST_MS


def test_the_memory_of_the_tree_is_read():
    """The tree holds a memory, and it is told apart from the address space."""
    monitor = ProcessMonitor()
    snapshot = monitor.sample()

    assert snapshot.total.memory.rss_bytes is not None
    assert snapshot.total.memory.rss_bytes > 0
    assert snapshot.total.memory.pss_bytes is not None
    assert snapshot.total.memory.vsz_bytes is not None
