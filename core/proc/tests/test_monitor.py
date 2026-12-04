"""
The tests of the monitor - the tree, the two samples, the differences.

The tests run against a **synthetic** ``/proc`` and a **clock of the
test**: the moment of the samples is known exactly, so the shares are
numbers that can be written down.

What is proved here:

* a share needs two samples - the first one has none, and it is not
  warm;
* the total of the tree counts the children, and the share of the
  tree is the sum of the shares of the processes;
* a zombie holds nothing, and it is left out of the memory of the
  tree;
* a process that ended is reported **one last time**, with the numbers
  it had;
* a process that was re-parented by the kernel stays in the tree;
* a pid that the kernel gave to another process is not the process it
  was - the numbers of the old one are not attributed to the new one.
"""


import pytest

from ..monitor import ProcessMonitor
from ..reader import ProcfsReader
from .fixtures import ProcBuilder

#: The number of the clock ticks a second is worth on Linux.
CLOCK_TICKS = 100


class FakeClock:
    """A clock of the test - the moment of a sample is known exactly."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        """Move the clock forward.

        Args:
            seconds: The seconds the clock moves.
        """
        self.now += seconds


def make_monitor(proc_root, root_pid=100, clock=None):
    """A monitor of a synthetic ``/proc``.

    Args:
        proc_root: The root of the synthetic ``/proc``.
        root_pid: The root of the tree.
        clock: The clock of the monitor.

    Returns:
        The monitor, and the clock it reads.
    """
    the_clock = clock if clock is not None else FakeClock()
    reader = ProcfsReader(proc_root)
    monitor = ProcessMonitor(root_pid=root_pid, reader=reader, clock=the_clock)
    return monitor, the_clock


# ---------------------------------------------------------------------------
# The share of the CPU
# ---------------------------------------------------------------------------


def test_the_first_sample_has_no_share(tmp_path):
    """A share is a difference of two samples."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, utime=50, stime=25)
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    assert snapshot.warm is False
    process = snapshot.processes[0]
    assert process.cpu.percent is None
    assert process.cpu.percent_of_machine is None
    assert snapshot.total.cpu.percent is None


def test_the_second_sample_has_a_share(tmp_path):
    """Ten ticks in a second are ten percent of one core."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, utime=50, stime=25)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    builder.set_ticks(100, 60, 25)
    clock.advance(1.0)
    snapshot = monitor.sample()

    assert snapshot.warm is True
    process = snapshot.processes[0]
    assert process.cpu.percent == pytest.approx(10.0)
    assert process.cpu.percent_of_machine == pytest.approx(10.0 / monitor.reader.cpu_count())
    assert snapshot.total.cpu.percent == pytest.approx(10.0)


def test_one_core_is_one_hundred_percent(tmp_path):
    """The convention of ps and of top."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, utime=0, stime=0)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    builder.set_ticks(100, CLOCK_TICKS, 0)
    clock.advance(1.0)
    snapshot = monitor.sample()

    assert snapshot.processes[0].cpu.percent == pytest.approx(100.0)


def test_a_reset_makes_the_next_sample_the_first_one(tmp_path):
    """The monitor forgets the sample before."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, utime=50, stime=25)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    monitor.reset()
    builder.set_ticks(100, 60, 25)
    clock.advance(1.0)
    snapshot = monitor.sample()

    assert snapshot.warm is False
    assert snapshot.processes[0].cpu.percent is None


# ---------------------------------------------------------------------------
# The tree
# ---------------------------------------------------------------------------


def test_the_tree_counts_the_children(tmp_path):
    """The total of the tree is the total of the agent and of its work."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, utime=10, stime=0, children=[200, 300])
    builder.process(200, ppid=100, utime=20, stime=0)
    builder.process(300, ppid=100, utime=30, stime=0)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    builder.set_ticks(100, 20, 0)
    builder.set_ticks(200, 30, 0)
    builder.set_ticks(300, 40, 0)
    clock.advance(1.0)
    snapshot = monitor.sample()

    assert snapshot.total.process_count == 3
    # Three processes, ten ticks each, in a second.
    assert snapshot.total.cpu.percent == pytest.approx(30.0)
    assert snapshot.total.cpu.utime_ticks == 90


def test_the_total_counts_the_threads_of_the_tree(tmp_path):
    """The threads of the root and of every child are counted."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, threads=4, children=[200, 300])
    builder.process(200, ppid=100, threads=2)
    builder.process(300, ppid=100, threads=1)
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    assert snapshot.total.thread_count == 7
    assert snapshot.total.process_count == 3


def test_a_process_that_ended_holds_no_thread(tmp_path):
    """A process that is gone is reported, and it holds no thread."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, threads=2, children=[200])
    builder.process(200, ppid=100, threads=3)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    builder.remove(200)
    clock.advance(1.0)
    snapshot = monitor.sample()

    # The process is reported one last time, and the tree holds the
    # two threads of the root only: the three threads of the process
    # that ended are not among them.
    assert snapshot.total.thread_count == 2
    assert snapshot.total.process_count == 2


def test_a_zombie_holds_no_thread(tmp_path):
    """A zombie is dead and waits to be reaped: it holds no thread."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, threads=2, children=[200])
    builder.process(200, ppid=100, threads=3, state="Z")
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    assert snapshot.total.thread_count == 2
    assert snapshot.total.process_count == 2


def test_the_depth_of_the_processes_is_the_depth_of_the_tree(tmp_path):
    """The root is at the depth zero."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100, children=[300])
    builder.process(300, ppid=200)
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    depths = {process.pid: process.depth for process in snapshot.processes}
    assert depths == {100: 0, 200: 1, 300: 2}


def test_the_tree_is_depth_first(tmp_path):
    """The root is first, and every child is below its parent."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200, 300])
    builder.process(200, ppid=100, children=[400])
    builder.process(300, ppid=100)
    builder.process(400, ppid=200)
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    assert [process.pid for process in snapshot.processes] == [100, 200, 400, 300]


def test_a_zombie_holds_nothing(tmp_path):
    """A zombie is out of the memory of the tree."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100, state="Z")
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    zombie = snapshot.processes[1]
    assert zombie.state == "Z"
    assert zombie.memory.rss_bytes == 0
    assert zombie.memory.pss_bytes == 0
    # The tree holds the memory of the root alone.
    assert snapshot.total.memory.rss_bytes == 1024 * 1024


def test_a_zombie_does_not_empty_the_totals_of_the_tree(tmp_path):
    """A process that ended holds nothing and did nothing more."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100, state="Z")
    # The kernel does not report the I/O of a process that ended.
    (tmp_path / "proc" / "200" / "io").unlink()
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    assert snapshot.total.io.read_bytes == 3000
    assert snapshot.total.memory.rss_bytes == 1024 * 1024


def test_the_memory_of_a_zombie_is_not_a_failure_to_read(tmp_path):
    """The module knows the answer without reading it."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100, state="Z", cmdline=["proc"])
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    zombie = snapshot.processes[1]
    assert zombie.complete is True
    assert not any("rss_bytes" in warning for warning in snapshot.warnings)


# ---------------------------------------------------------------------------
# The processes that come and go
# ---------------------------------------------------------------------------


def test_a_process_that_ended_is_reported_one_last_time(tmp_path):
    """A command that ran and ended still shows what it cost."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100, utime=40, stime=10)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    builder.remove(200)
    clock.advance(1.0)
    snapshot = monitor.sample()

    gone = [process for process in snapshot.processes if process.pid == 200]
    assert len(gone) == 1
    assert gone[0].exited is True
    assert gone[0].cpu.total_ticks == 50
    assert any("200" in warning for warning in snapshot.warnings)


def test_a_process_that_ended_is_not_reported_again(tmp_path):
    """It is reported one last time - and no more."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    builder.remove(200)
    clock.advance(1.0)
    monitor.sample()
    clock.advance(1.0)
    snapshot = monitor.sample()

    assert [process.pid for process in snapshot.processes] == [100]


def test_a_process_that_was_reparented_stays_in_the_tree(tmp_path):
    """The kernel moved it away - the module does not."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    # The kernel gave the child to another parent.
    builder.set_children(100, [])
    clock.advance(1.0)
    snapshot = monitor.sample()

    moved = [process for process in snapshot.processes if process.pid == 200]
    assert len(moved) == 1
    assert moved[0].reparented is True
    assert moved[0].exited is False


def test_a_pid_that_was_reused_is_not_the_old_process(tmp_path):
    """The identity of a process is the pid and the moment it started."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, utime=50, stime=25)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    # The kernel gave the pid to another process.
    builder.set_start_time(100, 999999)
    builder.set_ticks(100, 500, 25)
    clock.advance(1.0)
    snapshot = monitor.sample()

    process = snapshot.processes[0]
    assert process.cpu.percent is None
    assert any("reused" in warning for warning in snapshot.warnings)


def test_a_tracked_process_is_reported_even_when_it_leaves_the_tree(tmp_path):
    """A process that detaches is held on to by the caller."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    # The kernel gave the child to another parent.
    builder.set_children(100, [])
    monitor.track(200)
    clock.advance(1.0)
    snapshot = monitor.sample()

    assert [process.pid for process in snapshot.processes] == [100, 200]


def test_a_process_that_was_a_descendant_stays_even_when_it_is_not_tracked(tmp_path):
    """The rule of the re-parented children is stronger than the tracking."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.sample()
    builder.set_children(100, [])
    clock.advance(1.0)
    snapshot = monitor.sample()

    moved = [process for process in snapshot.processes if process.pid == 200]
    assert len(moved) == 1
    assert moved[0].reparented is True


def test_an_untracked_process_is_not_read_any_more(tmp_path):
    """A process that was never below the root is let go."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100)
    builder.process(900, ppid=1)
    monitor, clock = make_monitor(tmp_path / "proc")

    monitor.track(900)
    clock.advance(1.0)
    snapshot = monitor.sample()

    assert 900 in [process.pid for process in snapshot.processes]

    monitor.untrack(900)
    clock.advance(1.0)
    snapshot = monitor.sample()

    assert 900 not in [process.pid for process in snapshot.processes]


# ---------------------------------------------------------------------------
# What could not be read
# ---------------------------------------------------------------------------


def test_a_field_that_could_not_be_read_is_empty_and_says_so(tmp_path):
    """The module never invents a zero for a number it does not have."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100)
    (tmp_path / "proc" / "100" / "status").unlink()
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    process = snapshot.processes[0]
    assert process.memory.hwm_bytes is None
    assert process.complete is False
    assert any("hwm_bytes" in warning for warning in snapshot.warnings)


def test_the_total_of_the_memory_is_empty_when_a_process_is_missing_it(tmp_path):
    """A partial sum that is passed off as a total would be a lie."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    # The share of the process of another user cannot be read.
    (tmp_path / "proc" / "200" / "smaps_rollup").unlink()
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    assert snapshot.total.memory.pss_bytes is None
    # The resident set is known for both processes - only the share is
    # missing.
    assert snapshot.total.memory.rss_bytes == 2 * 1024 * 1024


def test_the_snapshot_says_what_it_cost(tmp_path):
    """The sample knows what it cost."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100)
    monitor, _ = make_monitor(tmp_path / "proc")

    snapshot = monitor.sample()

    assert snapshot.duration_ms >= 0.0
    assert snapshot.root_pid == 100


# ---------------------------------------------------------------------------
# The single process
# ---------------------------------------------------------------------------


def test_a_single_process_can_be_looked_at(tmp_path):
    """One process, outside the accounting of the tree."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100)
    builder.process(200, ppid=100)
    monitor, _ = make_monitor(tmp_path / "proc")

    sample = monitor.sample_process(200)

    assert sample is not None
    assert sample.pid == 200
    assert monitor.sample_process(404) is None
