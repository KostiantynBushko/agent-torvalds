"""
The pane of the processes of the agent - what they cost, and what the
machine they run on is doing.

The pane shows the tree of the agent: the agent itself and every
process below it, with the CPU, the memory and the state of every one
of them - and the machine they run on.  The measurements of the tree
carry the number of its processes and the number of its threads: the
threads of the agent and the threads of every process below it - the
ones that run.

**The pane shows what the module reports, and nothing else.**  A
number that the module could not read is a dash, and not a zero.  The
module never invents a number it does not have, and the pane does not
invent one either: a share of the CPU that has no sample before it is
a dash, until the second sample gives it a number.

**The two views of the bottom of the sidebar are exclusive.**  The
telemetry and the processes share the place, and only one of them is
on the screen: the operator asks for the one he wants to read, and
the other one leaves the place to it.

Category: Infrastructure / TUI
Retriever Keywords: tui, pane, process, cpu, memory, telemetry, tree,
                    cost, agent, threads
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from components.tui.hotkeys import FOCUS_GAP, FOCUS_MARKER
from components.tui.pane_scroll import PaneScroll
from components.tui.state_bridge import TuiState
from components.tui.terminal_size import build_console


#: The icon of the pane: the high voltage sign U+26A1 - the icon of
#: the two panes of the sidebar.
#:
#: The operator asked on 2026-11-19 that the two panes of the sidebar
#: carry the same icon, and this pane takes the place of the telemetry
#: pane: it carries the same one.
#:
#: The sign is a **wide** character - two cells for Rich and for every
#: terminal - so the frame of the panel is the same width on both
#: sides of it, and the corner of the top border sits on the edge of
#: the panel.  The narrow information sign U+2139 is not used here:
#: the variation selector that asks for the emoji presentation makes
#: it two cells wide for Rich and one cell wide for the terminal, and
#: the frame of the panel breaks.
#:
#: See components/tui/telemetry_view.py.
PROCESS_ICON = "\u26a1"

#: The gap between the icon of a pane and the name of the pane: one
#: blank cell.
#:
#: The gap is the gap of the telemetry pane: the two panes are drawn
#: one above the other in the same sidebar, and a gap in one of them
#: and not in the other is read as a difference that is not there.
TITLE_GAP = " "

#: The name of the pane, the way the operator reads it.
PANEL_TITLE = "Processes Monitoring"

#: The share of the width of the pane that the name takes.  The names
#: of the processes are longer than the names of the measurements, and
#: a name that is cut in half is not a name.
NAME_RATIO = 42

#: The share of the width of the pane that the value takes.
#:
#: The value of a measurement is a **sentence** — "38.3M pss · 51.4M
#: rss" — and a sentence that is wrapped in the middle of it is a
#: sentence nobody reads.
VALUE_RATIO = 58

#: The cells the panel spends on its border and on its padding: a
#: border on each side and a cell of padding on each side.
PANEL_OVERHEAD = 4

#: The separator between the measurements and the tree of the
#: processes.
TREE_SEPARATOR = "── the tree ──"

#: The dash that stands for a number that is not there.
#:
#: It is the dash of the telemetry pane: a row that does not know
#: says so, and it does not say zero.
NO_VALUE = "—"

#: The units a size is written in, and the factor of each of them.
_SIZE_UNITS = (
    ("G", 1024 ** 3),
    ("M", 1024 ** 2),
    ("k", 1024),
)


def _format_size(total_bytes: Optional[int]) -> str:
    """Render a number of bytes the way the operator reads a size.

    The panel is narrow, and a size in bytes is a number nobody reads
    at a glance: the size is written in the unit that makes it short,
    and the unit is the letter of it.

    Args:
        total_bytes: The size in bytes, or None when it is not known.

    Returns:
        The size - ``3.1G``, ``412M``, ``980k``, ``512B`` - or the
        dash of a number that is not there.
    """
    if total_bytes is None:
        return NO_VALUE
    if total_bytes < 0:
        return NO_VALUE
    for unit, factor in _SIZE_UNITS:
        if total_bytes >= factor:
            text = f"{total_bytes / factor:.1f}"
            return f"{text[:-2] if text.endswith('.0') else text}{unit}"
    return f"{total_bytes}B"


def _format_interval(seconds: float) -> str:
    """Render a cadence the way the operator reads a time.

    A cadence of a second or more is said in **seconds**, and a
    cadence under a second is said in **milliseconds** -- the unit the
    operator configured it in, and the one that does not round a
    cadence of 250 ms away to 0.2 s.

    Args:
        seconds: The cadence, in seconds.

    Returns:
        The cadence - ``1.0s``, ``500ms``, ``250ms``.
    """
    if seconds < 1.0:
        return f"{seconds * 1000:.0f}ms"
    return f"{seconds:.1f}s"


def _state_style(state: str) -> str:
    """The colour of the state of a process.

    The state of a process is a letter the kernel writes, and the
    letter is meaningless to the operator who does not know it.  The
    colour says what matters: a process that runs, a process that
    waits, a process that is gone but not reaped.

    Args:
        state: The state of the process - ``R``, ``S``, ``D``, ``Z``,
            ``T``.

    Returns:
        The name of the Rich style.
    """
    return {
        "R": "green",
        "D": "red",
        "Z": "yellow",
        "T": "dim yellow",
    }.get(state, "dim")


class ProcessView:
    """
    Renders the pane of the processes of the agent.

    The pane is the second of the two views of the bottom of the
    sidebar: it takes the place of the telemetry pane when the
    operator asks for it.
    """

    def __init__(self, console: Optional[Console] = None):
        # The capture console renders the content of the pane to text
        # of its own, so that the lines that do not fit on the screen
        # can be cut out of it.  The document pane does the same thing.
        self._capture_console = build_console(
            color_system="truecolor",
            force_terminal=True,
            width=80,
            height=200,
        )

    # ------------------------------------------------------------------
    # The content
    # ------------------------------------------------------------------

    def _lines(self, renderable: Any, width: int) -> List[str]:
        """The lines of the content of the pane, at the width of the pane.

        Args:
            renderable: What is rendered into the pane.
            width: The number of cells the pane has on the screen.

        Returns:
            The lines of the content.
        """
        self._capture_console.width = max(20, int(width) - PANEL_OVERHEAD)
        with self._capture_console.capture() as capture:
            self._capture_console.print(renderable)
        return capture.get().splitlines()

    def summary_rows(self, state: TuiState) -> List[Tuple[str, str]]:
        """The rows of the measurements: the machine, and the tree.

        The order of the rows is the order the operator reads them in:
        the machine first - it is the reason the tree is slow - and the
        tree of the agent after it.  The last row is the **update**:
        the cadence the tree is read with, and what the last read
        cost.

        Args:
            state: Current TuiState snapshot

        Returns:
            The rows of the measurements, in the order they are shown.
        """
        rows: List[Tuple[str, str]] = []

        system = state.system_sample
        if system is None:
            rows.append(("Machine", NO_VALUE))
        else:
            cores = (
                "1 core" if system.cpu_count == 1 else f"{system.cpu_count} cores"
            )
            percent = system.cpu_percent
            cpu = (
                NO_VALUE
                if percent is None
                else f"{percent:.1f}% of {cores}"
            )
            rows.append(("Machine CPU", cpu))
            rows.append(
                (
                    "Machine Memory",
                    f"used {_format_size(system.memory_used_bytes)} / "
                    f"{_format_size(system.memory_total_bytes)}",
                )
            )
            load = " ".join(f"{value:.2f}" for value in system.load_average)
            rows.append(("Load", load))

        snapshot = state.process_snapshot
        if snapshot is None:
            rows.append(("Agent", NO_VALUE))
        else:
            total = snapshot.total
            percent = total.cpu.percent
            cpu = (
                NO_VALUE
                if percent is None
                else f"{percent:.1f}% of one core"
            )
            rows.append(("Agent CPU", cpu))
            rows.append(
                (
                    "Agent Memory",
                    f"{_format_size(total.memory.pss_bytes)} pss · "
                    f"{_format_size(total.memory.rss_bytes)} rss",
                )
            )
            rows.append(
                (
                    "Agent I/O",
                    f"read {_format_size(total.io.read_bytes)} · "
                    f"write {_format_size(total.io.write_bytes)}",
                )
            )
            rows.append(("Processes", str(total.process_count)))
            # The threads of the tree: the threads of the agent and the
            # threads of every process below it.  The number is the
            # total of the tree, and not the number of the threads of
            # one process.  The module counts the threads that **run**:
            # a process that ended holds none, and the pane does not
            # add them back.
            rows.append(("Threads", str(total.thread_count)))

        if state.process_error:
            rows.append(("Error", state.process_error))

        pull = state.process_pull
        if pull is None:
            # The cost of a pull that has not happened is not a number.
            rows.append(("Update", NO_VALUE))
        else:
            rows.append(
                (
                    "Update",
                    f"{_format_interval(pull.interval_seconds)} · "
                    f"{pull.duration_ms:.1f}ms",
                )
            )

        return rows

    def tree_rows(self, state: TuiState) -> List[Tuple[str, str]]:
        """The rows of the tree: every process of it, and what it costs.

        The name of a process carries its pid and its place in the
        tree: the operator wants to know which process it is, and a
        pid is what he would give to a signal.

        Args:
            state: Current TuiState snapshot

        Returns:
            The rows of the tree, in the order of the tree.
        """
        snapshot = state.process_snapshot
        if snapshot is None:
            return []

        rows: List[Tuple[str, str]] = []
        pid_width = self._pid_width(snapshot.processes)
        for process in snapshot.processes:
            rows.append(
                (self._process_name(process, pid_width), self._process_cost(process))
            )
        return rows

    def content_rows(self, state: TuiState) -> List[Tuple[str, str]]:
        """Every row of the pane: the measurements, and then the tree.

        Args:
            state: Current TuiState snapshot

        Returns:
            The rows of the pane, in the order they are shown.
        """
        return self.summary_rows(state) + self.tree_rows(state)

    @staticmethod
    def _pid_width(processes: Tuple[Any, ...]) -> int:
        """The number of cells the pid of a process takes.

        The column of the pid is as wide as the widest pid of the tree,
        and not one cell more: the pane is narrow, and the cells that
        the pid does not use belong to the name.

        Args:
            processes: The processes of the tree.

        Returns:
            The number of cells.
        """
        if not processes:
            return 1
        return max(len(str(process.pid)) for process in processes)

    @staticmethod
    def _process_name(process: Any, pid_width: int = 6) -> str:
        """The name of a process, with its pid and its place in the tree.

        Args:
            process: The sample of the process.
            pid_width: The number of cells the pid takes.

        Returns:
            The name, the way it is written in the pane.
        """
        indent = "  " * max(0, int(process.depth))
        marker = "" if process.depth <= 0 else "└─ "
        return f"{process.pid:>{pid_width}} {indent}{marker}{process.name}"

    @staticmethod
    def _process_cost(process: Any) -> str:
        """What a process costs: its share of the CPU, and its memory.

        The memory of a process is the **proportional** size - the
        share of the memory that is really its own - and the resident
        size is written out when the kernel refused the proportional
        one, so that the operator knows which of the two he reads.

        The share of the CPU is a dash before the second sample: the
        module has nothing to compare the sample with, and it does
        not invent a zero.

        Args:
            process: The sample of the process.

        Returns:
            The cost, the way it is written in the pane.
        """
        percent = process.cpu.percent
        cpu = NO_VALUE if percent is None else f"{percent:.1f}%"

        memory = process.memory
        if memory.pss_bytes is not None:
            size = _format_size(memory.pss_bytes)
        elif memory.rss_bytes is not None:
            size = f"{_format_size(memory.rss_bytes)} rss"
        else:
            size = NO_VALUE

        state = process.state or "?"
        return f"[{_state_style(state)}]{state}[/{_state_style(state)}] {cpu} · {size}"

    # ------------------------------------------------------------------
    # The rendering
    # ------------------------------------------------------------------

    def _summary_table(self, state: TuiState) -> Table:
        """The table of the measurements.

        Args:
            state: Current TuiState snapshot

        Returns:
            The table of the measurements.
        """
        table = Table(box=None, show_header=False, expand=True, padding=(0, 0))
        table.add_column("Metric", style="dim cyan", ratio=NAME_RATIO)
        table.add_column(
            "Value", style="bold white", ratio=VALUE_RATIO, overflow="fold"
        )
        for label, value in self.summary_rows(state):
            table.add_row(label, value)
        if self.tree_rows(state):
            # The tree is another table, and the operator has to know
            # where it begins: the rows of the tree carry a pid, and
            # the separator says it in words.
            table.add_row(TREE_SEPARATOR, "")
        return table

    def _tree_table(self, state: TuiState) -> Optional[Table]:
        """The table of the tree of the processes.

        Args:
            state: Current TuiState snapshot

        Returns:
            The table of the tree, or None when there is no tree to
            show yet.
        """
        rows = self.tree_rows(state)
        if not rows:
            return None

        table = Table(box=None, show_header=False, expand=True, padding=(0, 0))
        table.add_column("Process", style="white", ratio=NAME_RATIO)
        table.add_column(
            "Cost", style="bold white", ratio=VALUE_RATIO, overflow="fold"
        )
        for name, cost in rows:
            table.add_row(name, cost)
        return table

    def render(
        self,
        state: TuiState,
        width: Optional[int] = None,
        scroll: Optional[PaneScroll] = None,
        focused: bool = False,
    ) -> Panel:
        """
        Render the pane of the processes.

        Args:
            state: Current TuiState snapshot
            width: The number of cells the pane has on the screen.  It
                is used when the content is sliced: the content is
                rendered to the width the pane really has, and the
                lines that do not fit are reached with the keys of the
                pane.
            scroll: The scroll of the pane.  When it is given, the
                content is sliced to the window of the scroll.  None
                means the whole content is shown.
            focused: Whether the pane has the focus.  The pane that has
                the focus carries a brighter border and the marker in
                its title.

        Returns:
            Rich Panel to place inside layout['process_pane']
        """
        summary = self._summary_table(state)
        tree = self._tree_table(state)
        content: Any = summary if tree is None else Group(summary, tree)

        if scroll is not None and width:
            height = scroll.height
            if height > 0:
                # The content is sliced to the window of the scroll: the
                # lines that do not fit on the screen are reached with
                # the keys of the pane.
                lines = self._lines(content, width)
                scroll.set_frame(lines, [""] * len(lines), height=height)
                content = Text.from_ansi("\n".join(scroll.window()))

        # The notification does **not** live in this pane: a notice
        # that lives in a pane is silenced by the pane that hides it.
        # The notice is drawn in the header, which is always there.
        # See components/tui/layout_manager.py.

        # The title of the panel carries the icon of the pane, and the
        # marker of the focus in front of it: the operator must see
        # which pane the keys go to.
        marker = f"{FOCUS_MARKER}{FOCUS_GAP}" if focused else ""

        # The subtitle says where the operator is.
        subtitle = ""
        if scroll is not None:
            position = scroll.subtitle()
            if position:
                subtitle = f"[dim]{position}[/dim]"

        return Panel(
            content,
            title=(
                "[bold green]"
                f"{marker}{PROCESS_ICON}{TITLE_GAP}{PANEL_TITLE}"
                "[/bold green]"
            ),
            subtitle=subtitle,
            border_style="bright_green" if focused else "green",
            padding=(0, 1),
        )


__all__ = [
    "NO_VALUE",
    "PANEL_TITLE",
    "PROCESS_ICON",
    "ProcessView",
    "TITLE_GAP",
    "TREE_SEPARATOR",
]
