"""
The pane of the processes of the agent.

The operator asked on 2026-12-02 for a view of the processes, in the
place of the *Agent Telemetry & State* pane: it is hidden at the
start, a key brings it, and the two views of the bottom of the sidebar
are exclusive - one of them is on the screen, and the other one is not.

What the tests hold together:

* **the pane is hidden at the start**, and a key brings it;
* **the two views of the bottom of the sidebar are exclusive** - the
  key of the telemetry hides the processes, and the key of the
  processes hides the telemetry;
* **the focus follows the view** the operator asked for, and it does
  not stay on a pane that is not on the screen;
* **the pane shows what the module reports** - a number that is not
  there is a dash, and not a zero: a share of the CPU has no number
  before the second sample;
* **the tree is in the pane** - every process of it, with its pid and
  what it costs;
* **a tree that cannot be read is said, not hidden**;
* **the update row** - the cadence the tree is read with, and what
  the last read cost; a cost that has not been measured is a dash;
* **the cadence** - the file of the operator says how often the tree
  is read, in milliseconds, and a cadence that is too short to be worth
  the cost is refused.

Run with:
    pytest tests/test_tui_process_view.py -v
"""

from __future__ import annotations

import asyncio
import sys
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.tui import hotkeys  # noqa: E402
from components.tui.process_view import (  # noqa: E402
    NO_VALUE,
    PANEL_TITLE,
    ProcessView,
)
from components.tui.state_bridge import ProcessPull, TuiState  # noqa: E402
from core.proc.model import (  # noqa: E402
    CpuUsage,
    IoCounters,
    MemoryUsage,
    ProcessSample,
    SystemSample,
    Totals,
    TreeSnapshot,
)

#: The pid of the agent in the samples of the tests.
ROOT_PID = 4242

#: The width of the column of the pid.
#:
#: The column is as wide as the widest pid of the tree, and not one
#: cell more: the pane is narrow, and the cells the pid does not use
#: belong to the name.  Every pid of the tree of the tests is four
#: digits wide.
PID_WIDTH = 4


def tree_name(pid, name, depth=0, width=PID_WIDTH):
    """The name of a process, the way the pane writes it.

    The name carries the pid, the place of the process in the tree and
    the name of the command: the operator wants to know which process
    it is, and a pid is what he would give to a signal.

    Args:
        pid: The identifier of the process.
        name: The command of the process.
        depth: The depth of the process in the tree.
        width: The width of the column of the pid.

    Returns:
        The name, the way it is written in the pane.
    """
    indent = "  " * max(0, depth)
    marker = "" if depth <= 0 else "\u2514\u2500 "
    return f"{pid:>{width}} {indent}{marker}{name}"


def a_cpu(percent):
    """The CPU of a process.

    Args:
        percent: The share of one core, or None when the sample has no
            share yet.

    Returns:
        The CPU of the process.
    """
    return CpuUsage(
        utime_ticks=100,
        stime_ticks=50,
        total_ticks=150,
        percent=percent,
        percent_of_machine=None,
        start_time_ticks=10,
    )


def a_memory(pss, rss):
    """The memory of a process.

    Args:
        pss: The proportional size, or None when the kernel refused it.
        rss: The resident size.

    Returns:
        The memory of the process.
    """
    return MemoryUsage(
        rss_bytes=rss,
        pss_bytes=pss,
        vsz_bytes=(rss or 0) * 3,
        hwm_bytes=rss,
        swap_bytes=0,
        anon_bytes=rss,
        file_bytes=0,
        shmem_bytes=0,
    )


def a_process(
    pid,
    name,
    percent,
    pss=4 * 1024 ** 2,
    rss=6 * 1024 ** 2,
    state="S",
    depth=0,
    threads=1,
):
    """One process of the tree.

    Args:
        pid: The identifier of the process.
        name: The command of the process.
        percent: The share of one core, or None.
        pss: The proportional size.
        rss: The resident size.
        state: The state of the process.
        depth: The depth of the process in the tree.
        threads: The number of the threads of the process.

    Returns:
        The sample of the process.
    """
    return ProcessSample(
        pid=pid,
        ppid=ROOT_PID,
        name=name,
        cmdline=name,
        state=state,
        uid=1000,
        gid=1000,
        threads=threads,
        cpu=a_cpu(percent),
        memory=a_memory(pss, rss),
        io=IoCounters(
            read_bytes=0, write_bytes=0, read_chars=None, write_chars=None
        ),
        voluntary_switches=1,
        involuntary_switches=0,
        depth=depth,
        children=(),
        reparented=False,
        exited=False,
        complete=True,
    )


def a_snapshot(percent=4.2):
    """A tree of three processes.

    Args:
        percent: The share of one core of the tree.

    Returns:
        The sample of the tree.
    """
    processes = (
        a_process(ROOT_PID, "python3", percent, 412 * 1024 ** 2, 980 * 1024 ** 2,
                  state="R", depth=0, threads=4),
        a_process(4243, "bash", 0.1, 4 * 1024 ** 2, 6 * 1024 ** 2, depth=1),
        a_process(4244, "rg", None, None, 12 * 1024 ** 2, state="D", depth=1),
    )
    total = Totals(
        cpu=a_cpu(percent),
        memory=a_memory(416 * 1024 ** 2, 998 * 1024 ** 2),
        io=IoCounters(
            read_bytes=12 * 1024 ** 2,
            write_bytes=3 * 1024 ** 2,
            read_chars=None,
            write_chars=None,
        ),
        process_count=len(processes),
        thread_count=sum(process.threads for process in processes),
    )
    return TreeSnapshot(
        taken_at=1.0,
        wall_time=1.0,
        root_pid=ROOT_PID,
        processes=processes,
        total=total,
        duration_ms=0.4,
        warnings=(),
        warm=True,
    )


def a_system(cpu_percent=12.3):
    """The machine.

    Args:
        cpu_percent: The share of the machine, or None.

    Returns:
        The sample of the machine.
    """
    return SystemSample(
        cpu_percent=cpu_percent,
        cpu_count=8,
        load_average=(0.42, 0.51, 0.55),
        memory_total_bytes=16 * 1024 ** 3,
        memory_available_bytes=13 * 1024 ** 3,
        memory_used_bytes=3 * 1024 ** 3,
        swap_total_bytes=2 * 1024 ** 3,
        swap_used_bytes=0,
        uptime_seconds=12345.0,
    )


def a_state(snapshot=None, system=None, error=""):
    """A state with a tree in it, or without one.

    Args:
        snapshot: The sample of the tree.
        system: The sample of the machine.
        error: What went wrong with the read.

    Returns:
        The state.
    """
    state = TuiState()
    state.set_process_sample(snapshot, system, error)
    return state


class _AMonitor:
    """A monitor that answers with what it is given, after a while.

    The tests do not read the tree of the agent: they measure the
    measurement of the pull, and the tree of the agent is read by
    every agent that runs.
    """

    def __init__(self, sample, seconds=0.0):
        self._sample = sample
        self._seconds = seconds

    def sample(self):
        """The sample of the monitor.

        Returns:
            The sample it was given.
        """
        if self._seconds:
            time.sleep(self._seconds)
        return self._sample


def with_fake_monitors(app, seconds=0.0):
    """Give the app monitors that do not read the machine.

    Args:
        app: The application under the test.
        seconds: How long a sample of the tree takes.

    Returns:
        The application.
    """
    app._process_monitor = _AMonitor(a_snapshot(), seconds)
    app._system_monitor = _AMonitor(a_system())
    return app


class _Settings:
    """A configuration that carries one value, and nothing else."""

    def __init__(self, value):
        self._value = value

    def get(self, key, default=None):
        """The value of the setting."""
        return self._value


def a_console():
    """A console of the size of a terminal."""
    from rich.console import Console

    return Console(width=120, height=40, color_system=None)


def an_app(console=None):
    """A TUI application that is not running."""
    from components.tui.tui_app import TuiApp

    return TuiApp(
        agent=MagicMock(),
        prompt_handler_fn=MagicMock(),
        state=TuiState(),
        console=console or a_console(),
    )


# ---------------------------------------------------------------------------
# The two views of the bottom of the sidebar
# ---------------------------------------------------------------------------


class TestTheTwoViews(unittest.TestCase):
    """The telemetry and the processes share the place."""

    def test_the_process_pane_is_hidden_at_the_start(self):
        """The operator asked for it with a key, and a pane nobody
        asked for takes the place of the one they did."""
        app = an_app()

        self.assertIn("process_pane", app.state.hidden_panes)
        self.assertNotIn("telemetry_pane", app.state.hidden_panes)

    def test_the_key_of_the_processes_shows_them(self):
        app = an_app()

        app._handle_key("CTRL_R")

        self.assertNotIn("process_pane", app.state.hidden_panes)

    def test_the_processes_take_the_place_of_the_telemetry(self):
        """The two views are exclusive: one of them is on the screen."""
        app = an_app()

        app._handle_key("CTRL_R")

        self.assertIn("telemetry_pane", app.state.hidden_panes)
        self.assertNotIn("process_pane", app.state.hidden_panes)

    def test_the_key_of_the_telemetry_hides_the_processes(self):
        """What the operator asked for: Ctrl+T hides the process view."""
        app = an_app()

        app._handle_key("CTRL_R")
        app._handle_key("CTRL_T")

        self.assertIn("process_pane", app.state.hidden_panes)
        self.assertNotIn("telemetry_pane", app.state.hidden_panes)

    def test_the_key_of_the_telemetry_hides_the_telemetry(self):
        """The key of a view that is on the screen hides it."""
        app = an_app()

        app._handle_key("CTRL_T")

        self.assertIn("telemetry_pane", app.state.hidden_panes)

    def test_the_key_of_the_processes_hides_the_processes(self):
        app = an_app()

        app._handle_key("CTRL_R")
        app._handle_key("CTRL_R")

        self.assertIn("process_pane", app.state.hidden_panes)

    def test_the_progress_pane_is_not_touched_by_the_two_views(self):
        """The progress pane is the top of the sidebar, and it stays."""
        app = an_app()

        app._handle_key("CTRL_R")

        self.assertNotIn("progress_pane", app.state.hidden_panes)

    def test_the_focus_follows_the_view_the_operator_asked_for(self):
        """The focus was on the telemetry, and the processes took its
        place: the focus follows."""
        app = an_app()
        app.state.set_focus(hotkeys.FOCUS_TELEMETRY)

        app._handle_key("CTRL_R")

        self.assertEqual(app.state.focus, hotkeys.FOCUS_PROCESS)

    def test_the_focus_does_not_stay_on_a_pane_that_is_gone(self):
        """The keys of a pane are the keys of the pane that has the
        focus, and a hidden pane has no keys."""
        app = an_app()
        app._handle_key("CTRL_R")
        app.state.set_focus(hotkeys.FOCUS_PROCESS)

        app._handle_key("CTRL_R")

        self.assertEqual(app.state.focus, hotkeys.FOCUS_DOCUMENT)

    def test_the_focus_that_is_elsewhere_stays_where_it_is(self):
        """The operator is reading another pane, and the pane he asked
        for waits for him."""
        app = an_app()
        app.state.set_focus(hotkeys.FOCUS_PROGRESS)

        app._handle_key("CTRL_R")

        self.assertEqual(app.state.focus, hotkeys.FOCUS_PROGRESS)

    def test_the_process_pane_is_in_the_cycle_of_the_focus(self):
        """The pane that is on the screen is in the cycle."""
        app = an_app()
        app._handle_key("CTRL_R")

        self.assertIn(hotkeys.FOCUS_PROCESS, app.state.focus_cycle())

    def test_the_hidden_process_pane_is_not_in_the_cycle(self):
        app = an_app()

        self.assertNotIn(hotkeys.FOCUS_PROCESS, app.state.focus_cycle())


# ---------------------------------------------------------------------------
# The content of the pane
# ---------------------------------------------------------------------------


class TestTheContent(unittest.TestCase):
    """The pane shows what the module reports."""

    def test_the_pane_is_rendered_without_a_tree(self):
        """There is no sample yet, and the pane says so."""
        view = ProcessView()

        panel = view.render(a_state())

        self.assertIsNotNone(panel)

    def test_the_rows_are_there_without_a_tree(self):
        view = ProcessView()

        rows = view.content_rows(a_state())

        self.assertTrue(rows)
        for label, value in rows:
            self.assertTrue(label)
            self.assertTrue(value)

    def test_the_share_of_the_cpu_is_shown(self):
        view = ProcessView()
        state = a_state(a_snapshot(percent=4.2), a_system(12.3))

        rows = dict(view.summary_rows(state))

        self.assertIn("4.2", rows["Agent CPU"])
        self.assertIn("12.3", rows["Machine CPU"])

    def test_a_share_that_is_not_there_is_a_dash(self):
        """The first sample of a monitor has no share, and the pane
        does not invent a zero."""
        view = ProcessView()
        state = a_state(a_snapshot(percent=None), a_system(cpu_percent=None))

        rows = dict(view.summary_rows(state))

        self.assertEqual(NO_VALUE, rows["Agent CPU"])
        self.assertEqual(NO_VALUE, rows["Machine CPU"])

    def test_the_memory_of_the_tree_carries_both_numbers(self):
        """The proportional size is the truthful one, and the resident
        size is the cheap one: both of them are on the screen."""
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())

        rows = dict(view.summary_rows(state))

        self.assertIn("pss", rows["Agent Memory"])
        self.assertIn("rss", rows["Agent Memory"])

    def test_the_threads_of_the_tree_are_shown(self):
        """The threads of the agent and of every process below it are
        counted, and the pane shows the total of them."""
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())

        rows = dict(view.summary_rows(state))

        # The agent has four threads, and the two processes below it
        # have one each: the tree holds six threads.
        self.assertEqual("6", rows["Threads"])

    def test_the_threads_that_ended_are_not_counted(self):
        """The pane shows the threads that run: a process that ended
        holds none, and the pane does not add them back."""
        view = ProcessView()
        snapshot = a_snapshot()
        # A process of the tree ended: it is reported one last time,
        # and the module counts the threads that run.
        ended = replace(snapshot.processes[1], exited=True, threads=3)
        processes = (snapshot.processes[0], ended, snapshot.processes[2])
        total = replace(snapshot.total, thread_count=5)
        snapshot = replace(snapshot, processes=processes, total=total)
        state = a_state(snapshot, a_system())

        rows = dict(view.summary_rows(state))

        # The agent has four threads and the process below it one: the
        # tree holds five threads that run.  The three threads of the
        # process that ended are not among them.
        self.assertEqual("5", rows["Threads"])

    def test_the_threads_are_read_with_the_processes(self):
        """The two numbers belong together: the processes of the tree
        and the threads they hold."""
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())

        rows = view.summary_rows(state)
        labels = [label for label, _ in rows]

        self.assertIn("Processes", labels)
        self.assertEqual(
            labels.index("Threads"),
            labels.index("Processes") + 1,
        )

    def test_the_tree_is_in_the_pane(self):
        """Every process of the tree, with its pid."""
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())

        rows = view.tree_rows(state)

        self.assertEqual(3, len(rows))
        names = [name for name, _ in rows]
        self.assertIn("python3", names[0])
        self.assertIn("bash", names[1])
        self.assertIn(str(ROOT_PID), names[0])

    def test_the_child_is_under_the_process_that_started_it(self):
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())

        names = [name for name, _ in view.tree_rows(state)]

        self.assertIn("└─", names[1])

    def test_the_cost_of_a_process_is_shown(self):
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())

        rows = dict(view.tree_rows(state))

        self.assertIn("4.2%", rows[tree_name(ROOT_PID, "python3")])

    def test_the_memory_of_a_process_that_the_kernel_refused(self):
        """The kernel refused the proportional size: the resident size
        is written out, and the operator knows which one he reads."""
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())

        rows = dict(view.tree_rows(state))

        self.assertIn("rss", rows[tree_name(4244, "rg", depth=1)])

    def test_the_state_of_a_process_is_shown(self):
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())

        rows = dict(view.tree_rows(state))

        self.assertIn("R", rows[tree_name(ROOT_PID, "python3")])

    def test_the_column_of_the_pid_follows_the_widest_pid(self):
        """The column is as wide as the widest pid of the tree, and not
        one cell more: a tree of wide pids spends the cells on them."""
        view = ProcessView()
        snapshot = a_snapshot()
        wide = a_process(1234567, "sleep", 0.0, depth=1)
        snapshot = replace(snapshot, processes=(snapshot.processes[0], wide))
        state = a_state(snapshot, a_system())

        rows = dict(view.tree_rows(state))

        # The widest pid of the tree is seven digits wide, and the
        # column is seven cells wide: the narrow pid is padded to it.
        self.assertIn(tree_name(ROOT_PID, "python3", width=7), rows)
        self.assertIn(tree_name(1234567, "sleep", depth=1, width=7), rows)

    def test_the_error_is_said(self):
        """A tree that cannot be read is said in the pane."""
        view = ProcessView()
        state = a_state(error="The tree could not be read: no /proc")

        rows = dict(view.summary_rows(state))

        self.assertIn("/proc", rows["Error"])

    def test_the_pane_is_not_rendered_while_it_is_hidden(self):
        """A pane nobody looks at is not painted on every frame."""
        app = an_app(a_console())
        app.state.set_process_sample(a_snapshot(), a_system(), "")

        app._update_layout_panes()

        self.assertIn("process_pane", app.state.hidden_panes)

    def test_the_pane_is_rendered_when_it_is_shown(self):
        app = an_app(a_console())
        app.state.set_process_sample(a_snapshot(), a_system(), "")
        app._handle_key("CTRL_R")

        app._update_layout_panes()

        self.assertNotIn("process_pane", app.state.hidden_panes)


# ---------------------------------------------------------------------------
# The keys
# ---------------------------------------------------------------------------


class TestTheKeys(unittest.TestCase):
    """The key of the processes is in the table, and in the file."""

    def test_the_key_is_in_the_table(self):
        self.assertEqual(
            "CTRL_R", hotkeys.resolve().chord_of(hotkeys.ACTION_TOGGLE_PROCESS)
        )

    def test_the_key_is_free_of_the_chords_the_os_takes(self):
        self.assertEqual("", hotkeys.refusal_reason("CTRL_R"))

    def test_the_screen_names_the_pane(self):
        markdown = hotkeys.keys_markdown()

        self.assertIn(PANEL_TITLE, markdown)


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------------------
# The cadence of the read
# ---------------------------------------------------------------------------


class TestTheCadence(unittest.TestCase):
    """The cadence comes from the file of the operator, in milliseconds."""

    def _resolve(self, value):
        """The cadence a configuration carrying that value gives."""
        from components.tui.tui_app import resolve_pull_interval

        return resolve_pull_interval(_Settings(value))

    def test_the_milliseconds_become_seconds(self):
        """The file counts in milliseconds, and the agent in seconds."""
        self.assertEqual(0.5, self._resolve(500))
        self.assertEqual(0.25, self._resolve(250))

    def test_a_second_is_a_second(self):
        self.assertEqual(1.0, self._resolve(1000))

    def test_a_cadence_that_is_too_short_is_refused(self):
        """A read that is faster than the floor costs more than it tells."""
        from components.tui.tui_app import PROCESS_SAMPLE_INTERVAL

        self.assertEqual(PROCESS_SAMPLE_INTERVAL, self._resolve(0))
        self.assertEqual(PROCESS_SAMPLE_INTERVAL, self._resolve(-5))
        self.assertEqual(PROCESS_SAMPLE_INTERVAL, self._resolve(1))

    def test_a_value_that_is_not_a_number_is_refused(self):
        from components.tui.tui_app import PROCESS_SAMPLE_INTERVAL

        self.assertEqual(PROCESS_SAMPLE_INTERVAL, self._resolve("soon"))
        self.assertEqual(PROCESS_SAMPLE_INTERVAL, self._resolve(None))

    def test_the_app_reads_the_cadence_of_the_file(self):
        """The TUI asks the file how often the tree is read."""
        with patch("components.tui.tui_app.config", _Settings(250)):
            app = an_app()

        self.assertEqual(0.25, app._pull_interval)

    def test_the_pane_says_a_short_cadence_in_milliseconds(self):
        """A cadence of 250 ms is not 0.2 s."""
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())
        state.set_process_pull(
            ProcessPull(interval_seconds=0.25, duration_ms=2.5)
        )

        rows = dict(view.summary_rows(state))

        self.assertIn("250ms", rows["Update"])

    def test_the_pane_says_a_long_cadence_in_seconds(self):
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())
        state.set_process_pull(
            ProcessPull(interval_seconds=1.0, duration_ms=2.5)
        )

        rows = dict(view.summary_rows(state))

        self.assertIn("1.0s", rows["Update"])


# ---------------------------------------------------------------------------
# The update row
# ---------------------------------------------------------------------------


class TestTheUpdateRow(unittest.TestCase):
    """The row that says how fresh the tree is, and what it costs."""

    def test_the_row_is_a_dash_before_the_first_pull(self):
        """A cost that has not been measured is not a number."""
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())

        rows = dict(view.summary_rows(state))

        self.assertEqual(NO_VALUE, rows["Update"])

    def test_the_row_carries_the_cadence_and_the_cost(self):
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())
        state.set_process_pull(
            ProcessPull(interval_seconds=1.0, duration_ms=2.5)
        )

        rows = dict(view.summary_rows(state))

        self.assertIn("1.0s", rows["Update"])
        self.assertIn("2.5ms", rows["Update"])

    def test_the_row_is_the_last_of_the_measurements(self):
        """The update is the last thing the operator reads."""
        view = ProcessView()
        state = a_state(a_snapshot(), a_system())
        state.set_process_pull(
            ProcessPull(interval_seconds=1.0, duration_ms=2.5)
        )

        rows = view.summary_rows(state)

        self.assertEqual("Update", rows[-1][0])


class TestThePull(unittest.TestCase):
    """The pull of the tree is measured."""

    def test_the_pull_carries_the_cadence_of_the_tui(self):
        """The interval is the cadence the TUI is configured with."""
        app = with_fake_monitors(an_app())

        pull = asyncio.run(app._pull_the_processes())

        self.assertEqual(app._pull_interval, pull.interval_seconds)

    def test_the_cost_of_the_pull_is_measured(self):
        """The clock covers the read of the tree and of the machine."""
        app = with_fake_monitors(an_app(), seconds=0.02)

        pull = asyncio.run(app._pull_the_processes())

        self.assertGreaterEqual(pull.duration_ms, 15.0)

    def test_the_loop_writes_the_measurement(self):
        """Every pull is written into the state, and the pane reads it."""
        app = with_fake_monitors(an_app())

        async def one_pull():
            """A pull that stops the loop after it."""
            app.state.exit_requested = True
            return ProcessPull(interval_seconds=1.0, duration_ms=2.5)

        app._pull_the_processes = one_pull
        app._pull_interval = 0.0
        asyncio.run(app._sample_the_processes())

        self.assertIsNotNone(app.state.process_pull)
        self.assertEqual(2.5, app.state.process_pull.duration_ms)
