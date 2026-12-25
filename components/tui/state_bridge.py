"""
TUI State Bridge for Torvalds Multi-Window Console.

Provides thread-safe state synchronization between the LlamaIndex workflow,
EventConsumer, HumanLoopHandler, and the Rich Live rendering loop.
"""
import asyncio
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from components.hitl_timeout import NO_TIMEOUT, is_no_timeout, normalize_timeout
from components.tui.hotkeys import (
    FOCUS_DOCUMENT,
    FOCUS_INPUT,
    FOCUS_PROCESS,
    FOCUS_PROGRESS,
    FOCUS_TELEMETRY,
    PANE_OF_FOCUS,
    PANES,
)
from components.tui.pane_scroll import PaneScroll
from components.tui.turns import RunTranscript
from core.proc.model import SystemSample, TreeSnapshot

logger = logging.getLogger(__name__)

#: The two views of the bottom of the sidebar.
#:
#: They share the place, and only one of them is on the screen at a
#: time: the operator asks for the one he wants to read, and the other
#: one leaves the place to it.
SIDEBAR_VIEWS: tuple = ("telemetry_pane", "process_pane")

#: The names the state file uses for the views of the bottom of the
#: sidebar.
#:
#: The name of a view is the one the operator reads on the screen, and
#: not the name of the pane in the layout: the file of the state is
#: read by a human as well, and by an agent of another version.
SIDEBAR_VIEW_TELEMETRY = "telemetry"
SIDEBAR_VIEW_PROCESS = "process"
SIDEBAR_VIEW_NONE = "none"

#: The panes that are hidden when a view of the bottom of the sidebar
#: is on the screen.
#:
#: ``"none"`` is a value and not a mistake: the operator may hide both
#: views, and the layout has to survive it.
HIDDEN_BY_VIEW: Dict[str, tuple] = {
    SIDEBAR_VIEW_TELEMETRY: ("process_pane",),
    SIDEBAR_VIEW_PROCESS: ("telemetry_pane",),
    SIDEBAR_VIEW_NONE: ("telemetry_pane", "process_pane"),
}

#: The keys of the state file that carry the panes.
KEY_SIDEBAR_VIEW = "ui.sidebar_view"
KEY_PROGRESS_PANE = "ui.progress_pane"

#: The panes that are hidden when the agent starts.
#:
#: The telemetry is on the screen, the progress pane is on the screen,
#: and the processes are hidden: the pane the operator opens with a
#: key.
#:
#: It is the base the state is applied on top of, and it is what the
#: panes go back to when the agent forgets what it remembered.
DEFAULT_HIDDEN_PANES: Set[str] = {"process_pane"}

#: How many tasks the stack of the run keeps.  The oldest one falls
#: off the bottom of the stack when the stack is full: the pane shows
#: six of them, and the rest of the stack is the history the operator
#: scrolls.
MAX_TOOL_TASKS = 15


@dataclass
class ToolExecutionRecord:
    """Record of a tool execution for progress monitoring.

    The **id of the call** is kept with the record: the workflow runs
    the calls of a turn concurrently, and two calls of the same tool
    carry the same name.  The id tells the two apart -- without it the
    result of one call closes the record of the other one, and the
    operator is shown a command that is still running as finished.
    """
    id: str
    name: str
    status: str  # "running", "completed", "error"
    start_time: float
    end_time: float = 0.0
    duration_ms: float = 0.0
    #: The **arguments** of the call, as they were given.  The state
    #: keeps them whole: the pane decides how much of them is shown,
    #: and how -- the way it decides where the home of the operator is
    #: hidden.  The arguments of every tool are kept, and not only the
    #: command of the shell: the operator asked on 2026-11-23 for the
    #: arguments of every tool call to be on the screen.
    arguments: Dict[str, Any] = field(default_factory=dict)
    error_message: str = ""
    tool_id: str = ""


@dataclass(frozen=True)
class ProcessPull:
    """What one pull of the process information cost.

    The **interval** is the cadence the TUI is configured with: the
    time between two pulls of the tree.  The **duration** is what the
    last pull cost -- the read of the tree, the read of the machine,
    and the putting of both into the state.

    The record is frozen: it is a measurement, and a measurement that
    is changed after the fact is not a measurement.  It lives in the
    TUI layer and not in ``core/proc``: the cadence and the cost of
    the update of the state are the business of the TUI, and the
    module reads the kernel.

    Attributes:
        interval_seconds: The time between two pulls, in seconds.
        duration_ms: What the last pull cost, in milliseconds.
    """

    interval_seconds: float
    duration_ms: float


class TaskStack:
    """
    The stack of the tasks of the run.

    The stack is the structure that shows the **recent tool tasks**.
    The newest task is on the top, and a task that is done is pushed
    on the top of it: the task that ran before it is below it now, and
    the one before that is below that.

    The operator asked for the stack on 2026-11-22 -- the recent tool
    tasks are shown **upside down**:

    > the Recent Tool Task must be shown in the upside-down, so
    > data structure that shows recent tool task must be stack and the
    > current executed command must be on top of the window the previous
    > task must be below currently runned task and so on

    The stack grows **down** on the screen: a task that is done is
    pushed on the top of the list, and the tasks that were done before
    it go down -- one line further down for every line the new task
    takes.  The list never grows up.

    Args:
        limit: The number of the tasks the stack keeps.  The oldest one
            falls off the bottom of the stack when it is full.
    """

    def __init__(self, limit: int = MAX_TOOL_TASKS) -> None:
        self._tasks: List[ToolExecutionRecord] = []
        self._limit = max(1, int(limit))

    # -- the stack ----------------------------------------------------

    def push(self, record: ToolExecutionRecord) -> None:
        """A task starts: it goes on the top of the stack.

        Args:
            record: The record of the task.
        """
        self._tasks.insert(0, record)
        self._drop_the_oldest()

    def complete(self, record: ToolExecutionRecord) -> None:
        """A task is done: it is pushed on the top of the stack.

        The task is the newest one of the log -- the task that ran
        before it is below it now.

        Args:
            record: The record of the task.
        """
        if not self._remove(record):
            return
        self._tasks.insert(0, record)
        self._drop_the_oldest()

    def _remove(self, record: ToolExecutionRecord) -> bool:
        """Take a record out of the stack.

        The record is found by its **identity** and not by its value:
        two records of two calls of the same tool carry the same values
        as long as the id is not read, and the wrong one would go.

        Args:
            record: The record to take out.

        Returns:
            True when the record was on the stack.
        """
        for index, other in enumerate(self._tasks):
            if other is record:
                del self._tasks[index]
                return True
        return False

    def _drop_the_oldest(self) -> None:
        """The oldest tasks fall off the bottom of the stack."""
        while len(self._tasks) > self._limit:
            self._tasks.pop()

    # -- the reading --------------------------------------------------

    @property
    def tasks(self) -> List[ToolExecutionRecord]:
        """The whole stack, the newest task first."""
        return list(self._tasks)

    def running(self) -> List[ToolExecutionRecord]:
        """The tasks that run now."""
        return [task for task in self._tasks if task.status == "running"]

    def done(self) -> List[ToolExecutionRecord]:
        """The tasks that are done, the newest completion first."""
        return [task for task in self._tasks if task.status != "running"]

    def find_running(
        self,
        tool_name: str,
        tool_id: str = "",
    ) -> Optional[ToolExecutionRecord]:
        """The record of the call that runs.

        The id of the call is the truth: the workflow runs the calls of
        a turn concurrently, and two calls of the same tool carry the
        same name.  The name is the fallback, for the events that carry
        no id.

        The stack is walked from the top: the call that started last is
        the one on the top of it.

        Args:
            tool_name: The name of the tool.
            tool_id: The id of the call in the workflow.

        Returns:
            The record of the call, or ``None`` when the call is not on
            the screen any more.
        """
        if tool_id:
            for record in self._tasks:
                if record.tool_id == tool_id and record.status == "running":
                    return record
        for record in self._tasks:
            if record.name == tool_name and record.status == "running":
                return record
        return None

    def close_the_running(self) -> None:
        """Close the tasks that still run when the run is over.

        A task that never reported is closed, and it is pushed on the
        top of the stack: it is the newest completion of the run, and
        the stack keeps the newest one on the top.
        """
        now = time.time()
        running = [
            record for record in self._tasks if record.status == "running"
        ]
        # The oldest task first, so that the newest of them ends on the
        # top of the stack.
        for record in sorted(running, key=lambda item: item.start_time):
            record.status = "error"
            record.end_time = now
            record.duration_ms = (now - record.start_time) * 1000
            record.error_message = "the run was over before it reported"
            self.complete(record)

    def __len__(self) -> int:
        """The number of the tasks on the stack."""
        return len(self._tasks)

    def __iter__(self):
        """The tasks of the stack, the newest first."""
        return iter(list(self._tasks))


class TuiState:
    """
    Thread-safe state container for Torvalds Multi-Window TUI.
    
    Coordinates UI variables across rendering frames and async tasks.
    """

    def __init__(self):
        self._lock = threading.RLock()

        # Agent activity state
        self.is_busy: bool = False
        self.current_query: str = ""
        # The record of the run: the request, the questions the agent
        # asked and the answers the operator gave, in the order they
        # happened.  It is **per run**, and the next request begins a new
        # one (#159).
        self.transcript: RunTranscript = RunTranscript()
        self.status_message: str = "Ready"
        self.active_tool: Optional[str] = None
        self.active_tool_args: Dict[str, Any] = {}

        # The scroll of the document pane.  The pane is a **log that
        # grows downwards** -- the answer of the agent is written while
        # the operator watches it -- and the window of the pane is the
        # scroll of the pane.  The scroll is the one of
        # ``pane_scroll.py``: the machinery the panes of the sidebar
        # carry, and the one that knows whether the operator is at the
        # end of the document or away from it.
        self.document_scroll: PaneScroll = PaneScroll()
        # The pane opens at the **beginning** of the document: the
        # operator has never seen it.
        self.document_scroll.hold_the_place()
        #: Whether the answer of the agent is being **written** right
        #: now.  While it is, the window of the pane follows the end
        #: of the answer: every line that is written appears at the
        #: bottom of the frame, and the operator watches the answer as
        #: it is written.
        self.answer_is_writing: bool = False

        # Markdown Document Viewer state
        self.markdown_content: str = ""
        #: Whether the document the pane shows is the **answer of a
        #: run**, and the answer is complete.  The two facts are one:
        #: ``set_markdown_content`` receives them together, and the
        #: application cannot write the document without saying which
        #: of the two it is.  An artifact is written only over a
        #: document this flag calls an answer -- a command's output
        #: (``\\stats``, ``\\help``) is not the answer of a run, and a
        #: copy of it under the name of one would be a file that lies.
        self.document_is_an_answer: bool = False
        self.spinner_frame: int = 0
        #: The number of lines the document pane shows.  The
        #: application sets it from the layout: the number is the one
        #: the layout really uses, and not the one the source guesses.
        self.document_height: int = 10

        # Background workflow & progress state
        self.workflow_iteration: int = 0
        #: The budget of the run — how many iterations the agent may take.
        #: Zero means "not known yet": the console tells the state the
        #: budget when the agent is built, and it tells it again with
        #: every iteration of the run.
        self.max_iterations: int = 0
        #: The **stack** of the tasks of the run.  The newest task is
        #: on the top of it: the recent tool tasks are shown upside
        #: down, and the command that runs now is on top of the window
        #: with the task that ran before it right below it.
        self.task_stack: TaskStack = TaskStack()
        self._tool_counter: int = 0

        # Telemetry & metrics state
        self.session_start_time: float = time.time()
        self.total_requests: int = 0
        self.total_tokens: int = 0
        self.prompt_tokens: int = 0
        self.completion_tokens: int = 0
        self.llm_call_count: int = 0
        self.total_tool_calls: int = 0
        self.cache_hits: int = 0
        self.cache_total: int = 0
        self.model_name: str = ""
        self.mode: str = "On-Demand Retriever"
        # The tools the agent really has, by name, and how it got them:
        # "selected" - the operator picked them with ``--select``;
        # "loaded" - every tool of every toolkit, loaded upfront;
        # "indexed" - every tool of every toolkit, indexed by the
        # retriever.  The telemetry panel shows them - and an empty list
        # means "not known", not "no tools".
        self.active_tools: List[str] = []
        self.active_tool_scope: str = ""
        # The groups the operator picked with ``--select``: the
        # categories of the menu - "Operating System", "System",
        # "Security".  The panel names the groups and not the tools:
        # the operator picked a category, and the name of one tool out
        # of its eleven says nothing about the other ten.
        self.active_tool_groups: List[str] = []
        # The tools the agent can call **right now**.  The inventory
        # above is what the agent can *reach*; this is what it *holds*.
        #
        # The two are the same when the operator picked the tools at
        # startup with ``--select``: the agent holds exactly what was
        # picked.  They are the same when every tool was loaded
        # upfront.  They are not the same in the mode of the retriever:
        # every tool is indexed there, and the agent holds the ones it
        # pulled in for the question it is answering - plus the skill
        # tools, which are always there.
        #
        # The orchestrator measures it, and the tool screens of the
        # console show the tools that are loaded next to the tools that
        # are available: a screen that guesses which of the two it is
        # showing is a screen that lies.
        self.loaded_tools: List[str] = []
        self.memory_msg_count: int = 0
        self.last_stats: Optional[Any] = None

        # The size of the prompt that goes to the model — the context.
        # The agent measures it before every request and hands the
        # measurement over; the telemetry panel renders it.
        self.context_measured: bool = False
        self.context_tokens: int = 0
        self.context_messages: int = 0
        self.context_bytes: int = 0
        self.context_window: int = 0
        self.context_estimated: bool = False

        # Project management state (active project / workspace)
        self.active_project: str = ""
        self.project_type: str = ""
        self.project_path: str = ""
        self.registered_projects: List[str] = []

        # The branch of the active project, as the pane shows it (#164).
        #
        # It is read when the project is **set**, not when the pane is
        # drawn: the pane rebuilds its rows on every frame, and a
        # process per frame answers a question whose answer changes a
        # handful of times in a session.  An empty string means no
        # project is running - and then the pane has no row at all.
        self.git_branch: str = ""

        # What the status line has to say about version control - today
        # only that ``git`` is not on the machine, in which case the
        # branch was read from ``.git/HEAD``.
        self.git_notice: str = ""

        # The tools after which the branch is read again (#164): the
        # agent can move the branch itself during a run, and a name the
        # pane wrote down before the checkout is a name that was true an
        # hour ago.  Everything else in a run leaves the branch alone,
        # and costs no process.
        self.BRANCH_MOVING_TOOLS = (
            "git_branch_checkout",
            "git_branch_create",
            "git_branch_rename",
            "git_branch_delete",
            "git_checkout",
            "git_init",
            "git_merge",
            "git_rebase",
            "git_reset",
        )

        # Chat history state (active chat session)
        self.chat_session_name: str = ""
        self.chat_session_type: str = ""
        self.chat_session_id: str = ""

        # The tree of the processes of the agent, and the machine it
        # runs on.  None until the first sample: the pane says so
        # rather than showing a number it does not have.
        self.process_snapshot: Optional[TreeSnapshot] = None
        self.system_sample: Optional[SystemSample] = None
        # What went wrong with the last read of the tree.  Empty when
        # the tree was read.
        self.process_error: str = ""
        # What the last pull of the tree cost.  None until the first
        # pull: the pane says so rather than showing a cost it does
        # not have.
        self.process_pull: Optional[ProcessPull] = None

        # Interactive input bar state
        self.input_buffer: str = ""
        self.cursor_pos: int = 0
        self.command_history: List[str] = []
        self.history_index: int = -1
        self._saved_input: str = ""

        # Human-In-The-Loop (HITL) prompt state
        self.hitl_active: bool = False
        self.hitl_prompt: str = ""
        self.hitl_input_type: str = "text"  # "text", "yesno", "password"
        # ``-1`` means "no timeout": the TUI waits for the human
        # indefinitely and shows no countdown.
        self.hitl_timeout: int = NO_TIMEOUT
        self.hitl_start_time: float = 0.0
        self.hitl_default_answer: str = ""
        self.hitl_enabled: bool = True
        self.hitl_future: Optional[asyncio.Future] = None

        # Session lifecycle
        self.exit_requested: bool = False
        self.notification_message: Optional[str] = None
        self.notification_expire: float = 0.0

        # -- the hot-keys ------------------------------------------------
        #
        # The focus is the **document pane** by default.  The operator
        # asked on 2026-11-22:
        #
        #     I see that focus mark apears only when I hit Tab so it
        #     does not have default selected window, the default one
        #     must be markdown document window and the focus mark must
        #     apears on start up on this window
        #
        # Before that, the focus was the command bar and **no pane was
        # marked at all** until the operator pressed Tab: the TUI did
        # not say which pane was the selected one, and the mark that
        # was meant to answer the question appeared only after the
        # operator had found it himself.
        #
        # The price of the mark: the keys of a pane are live while that
        # pane has the focus.  `Up` and `Down` scroll the document
        # therefore, and not the history of the command bar.  `Esc`
        # gives the focus back to the command bar, and the history is
        # there again.
        self.focus: str = FOCUS_DOCUMENT
        # The panes that are hidden.  A hidden pane is not in the focus
        # cycle, and the space it took goes to its sibling.
        #
        # The **process pane** is hidden at the start: it takes the
        # place of the telemetry pane, and a pane nobody asked for is
        # a pane that takes the place of the one they did ask for.
        # The operator asks for it with a key.
        self.hidden_panes: Set[str] = set(DEFAULT_HIDDEN_PANES)
        # The scroll of every pane that can be scrolled.  Every pane
        # carries its own: the operator reads the document pane and the
        # progress pane at the same time, and one window does not move
        # the other.  The document pane carries one too -- the answer
        # of the agent is written while the operator watches it, and
        # the window of the pane follows its end.
        self.pane_scrolls: Dict[str, PaneScroll] = {
            FOCUS_DOCUMENT: self.document_scroll,
            FOCUS_PROGRESS: PaneScroll(),
            FOCUS_TELEMETRY: PaneScroll(),
            FOCUS_PROCESS: PaneScroll(),
        }

    # ----------------------------------------------------------------------
    # Thread-Safe State Mutators
    # ----------------------------------------------------------------------

    def set_busy(self, busy: bool, query: str = "") -> None:
        """Update busy status and current query."""
        with self._lock:
            self.is_busy = busy
            if busy:
                self.current_query = query
                self.transcript.begin(query)
                self.status_message = "Analyzing request..."
                self.scroll_offset = 0
                # A run starts: the answer is written while the
                # operator watches it, and the window of the pane
                # **follows the end of it** -- every line that is
                # written appears at the bottom of the frame, and the
                # operator watches the answer as it is written.
                self.answer_is_writing = True
                self.document_scroll.follow_the_end()
                # A new request is a new run: the iteration starts at
                # zero again, so the panel counts the run that is
                # running and not the one that ran before it.
                self.workflow_iteration = 0
            else:
                self.status_message = "Ready"
                self.active_tool = None
                # The run is over, so nothing runs any more.  A tool
                # that never reported is closed here: the pane shows
                # the task that runs now on top, and a task that spins
                # there for ever is a lie the operator reads.
                self._close_the_tasks_that_run()

    def _close_the_tasks_that_run(self) -> None:
        """Close the tasks that still run when the run is over."""
        self.task_stack.close_the_running()

    def update_tool_start(
        self,
        tool_name: str,
        tool_kwargs: Dict[str, Any],
        tool_id: str = "",
    ) -> None:
        """Record the start of a tool execution.

        Args:
            tool_name: The name of the tool.
            tool_kwargs: The arguments of the call.
            tool_id: The id of the call in the workflow.  The calls of
                a turn run concurrently, and the id is what tells two
                calls of the same tool apart.
        """
        with self._lock:
            self.status_message = f"Calling tool `{tool_name}`..."
            self.active_tool = tool_name
            self.active_tool_args = tool_kwargs
            self._tool_counter += 1

            # The arguments of the call are kept as they were given:
            # the **whole** of them, and not a cut.  The view decides
            # how much of them fits on the screen, and the screen hides
            # the home of the operator before it cuts.  A cut here
            # would leave half a home on the screen.
            #
            # The arguments of **every** tool are kept -- the command
            # of the shell, the path of the file, and everything else
            # the agent calls a tool with.  The operator asked on
            # 2026-11-23 for the arguments of every tool call to be
            # shown in the pane, and not only the ones of the shell.
            arguments = (
                dict(tool_kwargs)
                if isinstance(tool_kwargs, dict)
                else {}
            )

            record = ToolExecutionRecord(
                id=f"tool-{self._tool_counter}",
                name=tool_name,
                status="running",
                start_time=time.time(),
                arguments=arguments,
                tool_id=str(tool_id or ""),
            )
            # The task goes on the top of the stack: the newest task is
            # the first one, and the oldest one falls off the bottom of
            # the stack when it is full.
            self.task_stack.push(record)

    def update_tool_end(
        self,
        tool_name: str,
        result: str,
        is_error: bool = False,
        tool_id: str = "",
    ) -> None:
        """Record the completion of a tool execution.

        The **id of the call** finds the record: the workflow runs the
        calls of a turn concurrently, and the name of a tool is not
        enough to tell two calls of the same tool apart.  The name is
        the fallback, for the events that carry no id.

        Args:
            tool_name: The name of the tool.
            result: The result of the call.
            is_error: Whether the call failed.
            tool_id: The id of the call in the workflow.
        """
        with self._lock:
            self.status_message = f"Tool `{tool_name}` completed"
            if self.active_tool == tool_name:
                self.active_tool = None

            now = time.time()
            record = self.task_stack.find_running(tool_name, tool_id)
            if record is not None:
                record.status = "error" if is_error else "completed"
                record.end_time = now
                record.duration_ms = (now - record.start_time) * 1000
                if is_error:
                    record.error_message = result[:60]
                # The task that is done is the newest one of the log:
                # it is pushed on the top of the stack, and the tasks
                # that were done before it go down.
                self.task_stack.complete(record)

            self.total_tool_calls += 1
            moves_the_branch = tool_name in self.BRANCH_MOVING_TOOLS

        # The lock is released before the branch is read: the read runs
        # a process, and the rest of the TUI must not wait for it.
        if moves_the_branch and not is_error:
            self.refresh_git_branch()

    def append_stream_token(self, token: str) -> None:
        """Append streaming LLM token to markdown content."""
        with self._lock:
            self.markdown_content += token

    def set_markdown_content(
        self,
        content: str,
        answer_is_complete: bool = False,
    ) -> None:
        """Set the complete markdown content.

        Args:
            content: The document the pane shows.
            answer_is_complete: Whether the content is the **answer of
                a run**, and the answer is complete.  The window of the
                pane followed the end of the answer while it was
                written, and it is at the end of it now.  The operator
                who scrolled away from the end keeps his place -- he
                is reading a paragraph, and the answer does not take
                him away from it.

                A **new** document -- the output of a command -- opens
                at its beginning: the operator has never seen it, and
                it is read from its first line.
        """
        with self._lock:
            self.markdown_content = content
            self.document_is_an_answer = answer_is_complete
            self.answer_is_writing = False
            if answer_is_complete:
                self._go_to_the_end_of_the_answer()
                return
            self.scroll_offset = 0
            self.document_scroll.hold_the_place()

    def _go_to_the_end_of_the_answer(self) -> None:
        """The answer is complete.

        The window followed the end of the answer while it was written,
        and it is at the end of it now.  The operator who scrolled away
        from the end -- who is reading a paragraph of the answer --
        keeps his place: the answer does not take him away from it.
        """
        if not self.document_scroll.stuck:
            self.document_scroll.hold_the_place()
            return
        self.document_scroll.follow_the_end()

    def clear_markdown(self) -> None:
        """Clear document pane content."""
        with self._lock:
            self.markdown_content = ""
            self.document_is_an_answer = False
            self.scroll_offset = 0
            self.document_scroll.hold_the_place()

    # ----------------------------------------------------------------------
    # The scroll of the document pane
    # ----------------------------------------------------------------------

    @property
    def scroll_offset(self) -> int:
        """The first line of the window of the document pane.

        The number is the offset of the scroll of the pane: the window
        of the document starts there.
        """
        return self.document_scroll.offset

    @scroll_offset.setter
    def scroll_offset(self, value: int) -> None:
        self.document_scroll.offset = max(0, int(value))

    @property
    def total_rendered_lines(self) -> int:
        """The number of lines the document of the pane has."""
        return self.document_scroll.total_lines

    @total_rendered_lines.setter
    def total_rendered_lines(self, value: int) -> None:
        self.document_scroll.total_lines = max(0, int(value))

    @property
    def document_height(self) -> int:
        """The number of lines the document pane shows.

        The number is the height of the scroll of the pane: the window
        stops where the last line of the content is on the screen.
        """
        return self._document_height

    @document_height.setter
    def document_height(self, value: int) -> None:
        self._document_height = max(0, int(value))
        self.document_scroll.height = self._document_height

    def scroll_up(self, lines: int = 5) -> None:
        """Scroll document viewer upwards.

        The operator leaves the end of the document, and the window
        holds his place: the answer that grows does not move it, and
        the text he reads does not slide away under him.  The follow of
        the end is armed again by ``End``.
        """
        with self._lock:
            self.document_scroll.scroll_up(lines)

    def scroll_down(self, lines: int = 5) -> None:
        """Scroll document viewer downwards.

        The operator who walks back to the end of the document follows
        it again: every line of the answer that is written after that
        appears at the bottom of the frame.
        """
        with self._lock:
            self.document_scroll.scroll_down(lines)

    def scroll_home(self) -> None:
        """Go to the top of the document.

        The operator leaves the end of the document, and the window
        holds his place there: the answer that grows does not move it.
        """
        with self._lock:
            self.document_scroll.scroll_home()

    def scroll_end(self) -> None:
        """Go to the bottom of the document.

        The operator asks for the end of the answer, and the window
        follows it from then on: every line of the answer that is
        written after that appears at the bottom of the frame.
        """
        with self._lock:
            self.document_scroll.scroll_end()

    def max_scroll(self) -> int:
        """The largest offset the document may have.

        The number of lines the pane shows is the one the layout really
        uses: the scroll stops where the last line of the content is on
        the screen.
        """
        return self.document_scroll.maximum_offset

    def update_workflow_iteration(self, iteration: int, max_iterations: int) -> None:
        """Update the progress of the workflow.

        The agent tells the panel which iteration of the run this is, and
        the budget the run was started with.

        A budget of zero is the *absence* of a budget, not a budget of
        zero: it does not replace a budget that is already known.

        The iteration is published *before* the request goes out, so the
        status of the pane says what the workflow is doing: the model is
        being called.  Without this the status kept the last thing that
        happened -- "Tool `x` completed" -- while the workflow was
        already running the next step.

        Args:
            iteration: The number of the iteration of the run.
            max_iterations: The budget of the run.
        """
        with self._lock:
            self.workflow_iteration = max(0, int(iteration))
            if int(max_iterations) > 0:
                self.max_iterations = int(max_iterations)
            # The model is being called: the status says so, and not the
            # tool that ran before it.  The call that sets the budget at
            # the start of the session carries zero, and it is not a
            # step of a run; a run that is over is not a step either.
            if self.workflow_iteration >= 1 and self.is_busy:
                self.status_message = "Thinking..."

    def update_telemetry_stats(self, stats: Any) -> None:
        """Update telemetry counts from finalized RequestStats."""
        with self._lock:
            self.last_stats = stats
            self.total_requests += 1
            if hasattr(stats, "total_prompt_tokens"):
                self.prompt_tokens += stats.total_prompt_tokens
                self.completion_tokens += stats.total_completion_tokens
                self.total_tokens += stats.total_tokens
            if hasattr(stats, "llm_call_count"):
                self.llm_call_count += stats.llm_call_count

    def update_cache_metrics(self, hits: int, total: int) -> None:
        """Update cache hits and total queries."""
        with self._lock:
            self.cache_hits = hits
            self.cache_total = total

    def update_context_size(
        self,
        tokens: int = 0,
        messages: int = 0,
        total_bytes: int = 0,
        window: int = 0,
        estimated: bool = False,
    ) -> None:
        """Update the size of the prompt that goes to the model.

        The agent measures the prompt in the workflow thread and the
        panel is painted in the render loop: the numbers are written
        under the lock, so the panel never sees half of a measurement.

        Args:
            tokens: The tokens of the prompt.
            messages: The messages of the prompt.
            total_bytes: The size of the prompt, in bytes.
            window: The context window of the model, in tokens.
            estimated: True when the tokens were estimated instead of
                counted with the tokenizer of the agent.
        """
        with self._lock:
            self.context_measured = True
            self.context_tokens = max(0, int(tokens))
            self.context_messages = max(0, int(messages))
            self.context_bytes = max(0, int(total_bytes))
            self.context_window = max(0, int(window))
            self.context_estimated = bool(estimated)

    def update_tools(
        self,
        tools: Optional[List[str]] = None,
        scope: str = "",
        groups: Optional[List[str]] = None,
    ) -> None:
        """Update the tools the agent really has.

        The orchestrator measures them: the names of the tools the agent
        was given, how it got them, and - when the operator picked the
        tools by hand - the groups the tools belong to.  The panel
        renders the measurement - it never guesses.

        Args:
            tools: The names of the tools.
            scope: How the agent got them: "selected" (the operator
                picked them), "loaded" (every tool, loaded upfront) or
                "indexed" (every tool, indexed by the retriever).
            groups: The groups the operator picked - the categories of
                the menu.  The panel names them; the tools are the
                detail behind them.
        """
        with self._lock:
            self.active_tools = list(tools or [])
            self.active_tool_scope = str(scope or "")
            self.active_tool_groups = list(groups or [])

    def update_loaded_tools(self, tools: Optional[List[str]] = None) -> None:
        """Update the tools the agent can call right now.

        The orchestrator measures them: the tools the operator picked
        at startup are held by the agent from the first second, and in
        the mode of the retriever the tools the retriever handed out
        for the question that runs now are held as well.

        An empty list means "nothing is known" - not "the agent has no
        tool".  The screen that shows them says so.

        Args:
            tools: The names of the tools the agent holds.
        """
        with self._lock:
            self.loaded_tools = list(tools or [])

    def update_project_context(
        self,
        project_name: str = "",
        project_type: str = "",
        project_path: str = "",
        registered_projects: Optional[List[str]] = None,
    ) -> None:
        """Update the active project / workspace context.

        The branch of the project is read here, and here only (#164):
        the pane is a readout and does not run ``git`` to draw itself.
        The read happens **after** the load of the project, so the
        repository the load created is seen and not the one that was
        there before it.

        It happens **outside** the lock, because it runs a process, and
        a process under the lock of the TUI state is a process the rest
        of the TUI waits for.

        Args:
            project_name: The name of the active project.
            project_type: The type of the project, as detected.
            project_path: The root the agent runs in.
            registered_projects: The names in the registry.
        """
        branch_info = self._read_branch_of(project_path)
        if branch_info is not None and branch_info.error:
            branch_info = None

        with self._lock:
            self.active_project = project_name
            self.project_type = project_type
            self.project_path = project_path
            self.registered_projects = list(registered_projects or [])
            self.git_branch = branch_info.label if branch_info is not None else ""
            self.git_notice = (
                branch_info.notice
                if branch_info is not None and not branch_info.git_available
                else ""
            )

    def _read_branch_of(self, project_path: str):
        """Read the branch of a project, outside the lock.

        A read that runs a process under the lock of the state is a read
        the rest of the TUI waits for, so it happens before the lock is
        taken and its answer is stored afterwards.

        Args:
            project_path: The root of the project, or ``""``.

        Returns:
            A :class:`project_manager.git_status.GitBranchInfo`, or
            ``None`` when the path is empty or the read itself failed -
            in which case nothing is known, and nothing is guessed.
        """
        if not project_path:
            return None
        try:
            # Imported here: the state of the TUI does not depend on the
            # project manager at import time, only at this call.
            from project_manager.git_status import read_branch

            return read_branch(project_path)
        except Exception as error:  # noqa: BLE001 - a readout never breaks the TUI
            logger.warning(f"The branch of {project_path} was not read: {error}")
            return None

    def refresh_git_branch(self) -> None:
        """Read the branch of the active project again.

        Called after a tool that can move the branch (#164).  The last
        name read stands when the new read does not answer: a failed
        read must not replace a branch read a moment ago with something
        that is not true.
        """
        with self._lock:
            project_path = self.project_path

        info = self._read_branch_of(project_path)
        if info is None or info.error:
            return

        with self._lock:
            self.git_branch = info.label
            self.git_notice = info.notice

    def update_chat_session(
        self,
        session_name: str = "",
        session_type: str = "",
        session_id: str = "",
    ) -> None:
        """Update the active chat session information."""
        with self._lock:
            self.chat_session_name = session_name
            self.chat_session_type = session_type
            self.chat_session_id = session_id

    # ----------------------------------------------------------------------
    # The hot-keys
    # ----------------------------------------------------------------------

    def set_focus(self, focus: str) -> None:
        """Give the focus to a pane.

        Args:
            focus: The focus — "input", "document", "progress" or
                "telemetry".
        """
        with self._lock:
            self.focus = focus or FOCUS_INPUT

    def is_pane_visible(self, focus: str) -> bool:
        """Whether the pane of a focus is on the screen.

        Args:
            focus: The focus of the pane.

        Returns:
            True when the pane is visible.
        """
        with self._lock:
            pane = PANE_OF_FOCUS.get(focus, focus)
            return pane not in self.hidden_panes

    def focus_cycle(self) -> List[str]:
        """The focus cycle, in the order the operator walks through it.

        A hidden pane is not in the cycle: the operator cannot focus
        what is not on the screen.
        """
        with self._lock:
            cycle = [FOCUS_INPUT]
            for pane in PANES:
                layout_pane = PANE_OF_FOCUS.get(pane, pane)
                if layout_pane not in self.hidden_panes:
                    cycle.append(pane)
            return cycle

    def move_focus(self, step: int = 1) -> str:
        """Move the focus by a number of panes, and wrap around.

        Args:
            step: How many panes to move — one forward, one backward.

        Returns:
            The new focus.
        """
        with self._lock:
            cycle = self.focus_cycle()
            if not cycle:
                return self.focus
            try:
                index = cycle.index(self.focus)
            except ValueError:
                index = 0
            self.focus = cycle[(index + int(step)) % len(cycle)]
            return self.focus

    def toggle_pane(self, pane: str) -> bool:
        """Show or hide a pane.

        The space of a hidden pane goes to its sibling: the sidebar
        carries one pane instead of two, and the pane that is left
        takes the whole of it.

        Args:
            pane: The name of the pane in the layout — "progress_pane"
                or "telemetry_pane".

        Returns:
            True when the pane is visible after the change.
        """
        with self._lock:
            if pane in self.hidden_panes:
                self.hidden_panes.discard(pane)
            else:
                self.hidden_panes.add(pane)
            return pane not in self.hidden_panes

    def set_process_sample(
        self,
        snapshot: Optional[TreeSnapshot],
        system: Optional[SystemSample],
        error: str = "",
    ) -> None:
        """Put the tree of the processes into the state.

        Args:
            snapshot: The sample of the tree, or None when there is
                none.
            system: The sample of the machine, or None when there is
                none.
            error: What went wrong with the read, and an empty string
                when nothing did.
        """
        with self._lock:
            self.process_snapshot = snapshot
            self.system_sample = system
            self.process_error = error

    def set_process_pull(self, pull: Optional[ProcessPull]) -> None:
        """Put the cost of the last pull of the tree into the state.

        The pane shows what the pull cost, and the cadence it runs
        with: the operator watches the tree, and the two numbers say
        how fresh it is and what it costs to keep it fresh.

        Args:
            pull: What the last pull cost, or None when there has not
                been one yet.
        """
        with self._lock:
            self.process_pull = pull

    def toggle_sidebar_view(self, pane: str) -> bool:
        """Show a view of the bottom of the sidebar, or hide it.

        The two views of the bottom of the sidebar are **exclusive**:
        the telemetry and the processes share the place, and the one
        that is not on the screen is the one the operator did not ask
        for.

        Showing a view hides the other one, and hiding a view leaves
        the place to the progress pane alone.

        Args:
            pane: The name of the pane in the layout — "telemetry_pane"
                or "process_pane".

        Returns:
            True when the pane is visible after the change.
        """
        with self._lock:
            if pane in self.hidden_panes:
                self.hidden_panes.discard(pane)
                for other in SIDEBAR_VIEWS:
                    if other != pane:
                        self.hidden_panes.add(other)
            else:
                self.hidden_panes.add(pane)
            return pane not in self.hidden_panes

    def pane_state(self) -> Dict[str, Any]:
        """The state of the panes, in the words of the state file.

        The two keys are the ones the file of the state carries: the
        view of the bottom of the sidebar that is on the screen, and
        whether the progress pane is on the screen.

        The names are the ones the operator reads, and not the names of
        the panes in the layout.  The file of the state may be written
        by hand, and it has to be readable by a human.

        Returns:
            The two keys, and their values.
        """
        hidden = self.hidden_panes

        if "telemetry_pane" in hidden and "process_pane" in hidden:
            view = SIDEBAR_VIEW_NONE
        elif "process_pane" in hidden:
            # The telemetry is the one that is on the screen.
            view = SIDEBAR_VIEW_TELEMETRY
        else:
            view = SIDEBAR_VIEW_PROCESS

        return {
            KEY_SIDEBAR_VIEW: view,
            KEY_PROGRESS_PANE: "progress_pane" not in hidden,
        }

    def restore_panes(self, state: Any) -> List[str]:
        """Apply the panes of the state.

        The panes the state carries are applied **on top of the
        default**: a key the state does not carry leaves the default
        alone, and a key it carries as ``null`` falls back to the
        default and not to the global file.

        The base is the default and not the panes that are on the
        screen: the method is called twice — when the agent starts, and
        when the agent forgets what it remembered — and the second
        call has to go back to where the first one started.

        A value that cannot be used is a **problem**, not a failure:
        the default stands, and the operator is told.

        Args:
            state: The state of the agent -- a
                ``components.state.State``.

        Returns:
            The problems the state carried.
        """
        problems: List[str] = []

        hidden = set(DEFAULT_HIDDEN_PANES)

        view = state.get(KEY_SIDEBAR_VIEW)
        if view is not None:
            panes = HIDDEN_BY_VIEW.get(str(view))
            if panes is None:
                problems.append(
                    f"the state asks for the view {view!r} — it is not one "
                    f"of {', '.join(HIDDEN_BY_VIEW)} — the default stands"
                )
            else:
                for pane in SIDEBAR_VIEWS:
                    hidden.discard(pane)
                hidden.update(panes)

        progress = state.get(KEY_PROGRESS_PANE)
        if progress is not None:
            if not isinstance(progress, bool):
                problems.append(
                    f"the state asks for {KEY_PROGRESS_PANE} = "
                    f"{progress!r} — it must be true or false — the "
                    f"default stands"
                )
            elif progress:
                hidden.discard("progress_pane")
            else:
                hidden.add("progress_pane")

        with self._lock:
            self.hidden_panes = hidden

        return problems

    def scroll_of(self, focus: str) -> PaneScroll:
        """The scroll of a pane.

        Args:
            focus: The focus of the pane.

        Returns:
            The scroll of the pane — a new one when the pane is not
            known, so that the caller never gets None.
        """
        with self._lock:
            scroll = self.pane_scrolls.get(focus)
            if scroll is None:
                scroll = PaneScroll()
                self.pane_scrolls[focus] = scroll
            return scroll

    def show_notification(self, message: str, duration: float = 3.0) -> None:
        """Display a temporary notification in the status bar."""
        with self._lock:
            self.notification_message = message
            self.notification_expire = time.time() + duration

    def get_notification(self) -> Optional[str]:
        """Get active notification message if not expired.

        The notice of version control (#164) outlives a temporary
        notification: a machine without ``git`` has none coming, and a
        line that says so and then goes quiet says nothing.  A live
        temporary notification keeps the line, and the persistent
        notice is read once it is gone.
        """
        with self._lock:
            if self.notification_message and time.time() < self.notification_expire:
                return self.notification_message
            self.notification_message = None
            return self.git_notice or None

    def get_hitl_time_remaining(self) -> Optional[float]:
        """Calculate remaining time for active HITL prompt.

        Returns ``None`` when there is no countdown to show — either no
        prompt is active, or the prompt has no timeout (``-1``), in which
        case the agent waits for the human indefinitely.
        """
        with self._lock:
            if not self.hitl_active:
                return None
            if is_no_timeout(self.hitl_timeout):
                return None
            elapsed = time.time() - self.hitl_start_time
            remaining = max(0.0, self.hitl_timeout - elapsed)
            return remaining


class TuiEventAdapter:
    """
    Adapter between workflow events and TuiState.
    
    Can be registered with EventConsumer to listen to workflow events.
    """

    def __init__(self, state: TuiState):
        self.state = state
        # The type of the pending question ("text", "yesno", "menu",
        # "password").  The consumer tells us through set_input_type().
        self._input_type = "text"

    def set_input_type(self, input_type: str) -> None:
        """Tell the TUI what kind of answer the pending question wants."""
        if input_type:
            self._input_type = input_type

    def on_tool_call_start(
        self,
        tool_name: str,
        tool_kwargs: Dict[str, Any],
        tool_id: str = "",
    ) -> None:
        self.state.update_tool_start(tool_name, tool_kwargs, tool_id=tool_id)

    def on_tool_call_end(
        self,
        tool_name: str,
        result: str,
        is_error: bool = False,
        tool_id: str = "",
    ) -> None:
        self.state.update_tool_end(tool_name, result, is_error, tool_id=tool_id)

    def on_stream_token(self, token: str) -> None:
        self.state.append_stream_token(token)

    def on_agent_output(self, output: str) -> None:
        self.state.set_markdown_content(output)

    def register_with_event_consumer(self, consumer: Any) -> None:
        """Hook into EventConsumer callbacks."""
        if hasattr(consumer, "register_callback"):
            consumer.register_callback("ToolCall", self._handle_tool_call)
            consumer.register_callback("ToolCallResult", self._handle_tool_call_result)
            consumer.register_callback("AgentStream", self._handle_stream)

    async def _handle_tool_call(self, event: Any) -> None:
        tool_name = getattr(event, "tool_name", "")
        tool_kwargs = getattr(event, "tool_kwargs", {}) or {}
        # The id of the call: the workflow runs the calls of a turn
        # concurrently, and it is what tells two calls of the same
        # tool apart.
        tool_id = getattr(event, "tool_id", "") or ""
        self.on_tool_call_start(tool_name, tool_kwargs, tool_id=tool_id)

    async def _handle_tool_call_result(self, event: Any) -> None:
        tool_name = getattr(event, "tool_name", "")
        output = getattr(event, "tool_output", "")
        is_error = False
        if hasattr(output, "is_error"):
            is_error = output.is_error
        elif hasattr(output, "content"):
            content = str(output.content)
            is_error = content.startswith("Error:") or content.startswith("Traceback")
        tool_id = getattr(event, "tool_id", "") or ""
        self.on_tool_call_end(tool_name, str(output), is_error, tool_id=tool_id)

    async def _handle_stream(self, event: Any) -> None:
        delta = getattr(event, "delta", "")
        if delta:
            self.on_stream_token(delta)


class TuiInputModule:
    """
    Non-blocking replacement for ConsoleInputModule in TUI mode.
    
    Routes HITL prompts through the TUI footer command bar.
    """

    #: The TUI command bar owns its own layout, so it shows the question
    #: itself — the consumer prints into a silent console in TUI mode.
    renders_question = True

    def __init__(self, state: TuiState):
        self.state = state
        # The kind of answer the pending question wants ("text",
        # "yesno", "menu", "password").  The consumer tells us through
        # set_input_type(); without it the footer would label every
        # question "Answer:".
        self._input_type = "text"

    def set_input_type(self, input_type: str) -> None:
        """Tell the module what kind of answer the pending question wants."""
        if input_type:
            self._input_type = input_type

    async def prompt_with_status(
        self,
        message: str = "Please respond: ",
        default: str = "",
        timeout: Optional[int] = None,
    ) -> tuple[str, bool]:
        """
        Prompt the user for input and report whether the human answered.

        Args:
            message: The question or confirmation prompt.
            default: Fallback answer on timeout.
            timeout: Timeout in seconds (defaults to state.hitl_timeout).
                ``-1`` means *no timeout*: wait for the human
                indefinitely.

        Returns:
            ``(answer, was_timeout)`` tuple.  ``was_timeout`` is ``True``
            when the human did not answer at all.
        """
        timeout_val = timeout if timeout is not None else self.state.hitl_timeout
        loop = asyncio.get_running_loop()
        future = loop.create_future()

        # Activate HITL mode in TuiState
        with self.state._lock:
            self.state.hitl_active = True
            self.state.hitl_prompt = message
            self.state.hitl_input_type = self._input_type
            self.state.hitl_timeout = timeout_val
            self.state.hitl_start_time = time.time()
            self.state.hitl_default_answer = default
            self.state.hitl_future = future
            # The question is a beat of the run: the pane and the
            # artifact show it above the answer it produced.
            self.state.transcript.asked(
                message,
                input_type=self._input_type,
                default=default,
            )
            # Reset input buffer for HITL answer
            self.state.input_buffer = ""
            self.state.cursor_pos = 0

        try:
            # ``None`` means "wait forever" — that is what the no-timeout
            # convention (-1) translates to.
            wait_timeout = normalize_timeout(timeout_val)
            if wait_timeout is not None:
                answer = await asyncio.wait_for(future, timeout=wait_timeout)
            else:
                answer = await future

            text = answer.strip() if isinstance(answer, str) else ""
            if not text:
                return self._leaving_the_question(default, True)
            return self._leaving_the_question(text, False)

        except asyncio.TimeoutError:
            logger.info("TUI HITL prompt timed out, using default: %s", default)
            return self._leaving_the_question(default, True)
        finally:
            with self.state._lock:
                self.state.hitl_active = False
                self.state.hitl_future = None
                self.state.input_buffer = ""
                self.state.cursor_pos = 0

    def _leaving_the_question(self, text: str, was_timeout: bool) -> tuple:
        """Record the answer of the question that is due, and hand it back.

        The three ways out of the wait -- an answer typed, an empty line,
        a timeout -- all come through here, so the record cannot miss one
        of them.  An answer that was not typed is recorded as such: the
        operator asked on 2026-12-23 that *"the default answer must be
        written into view as well"*, and a default taken in silence must
        not read as a decision.

        Args:
            text: The answer, or the default that stands instead of it.
            was_timeout: Whether the answer was not typed.

        Returns:
            ``(text, was_timeout)``, exactly as the caller was about to
            return it.
        """
        self.state.transcript.answered(text, was_timeout=was_timeout)
        return text, was_timeout

    async def prompt(
        self,
        message: str = "Please respond: ",
        default: str = "",
        timeout: Optional[int] = None,
    ) -> str:
        """
        Prompt the user for input via the TUI command bar.
        
        Args:
            message: The question or confirmation prompt.
            default: Fallback answer on timeout.
            timeout: Timeout in seconds (defaults to state.hitl_timeout).
                ``-1`` means *no timeout*: wait for the human
                indefinitely.
            
        Returns:
            The user's input string, or default on timeout.
        """
        response, _ = await self.prompt_with_status(
            message=message, default=default, timeout=timeout
        )
        return response

    async def confirm_with_status(
        self,
        message: str = "",
        default_yes: bool = True,
        timeout: Optional[int] = None,
    ) -> tuple[bool, bool]:
        """Prompt for confirmation and report whether the human answered.

        Returns:
            ``(confirmed, was_timeout)`` tuple.
        """
        default_str = "yes" if default_yes else "no"
        response, was_timeout = await self.prompt_with_status(
            message=message,
            default=default_str,
            timeout=timeout,
        )
        if was_timeout:
            return default_yes, True
        return response.strip().lower() in ("y", "yes", "true", "1"), False

    async def confirm(
        self,
        message: str = "Confirm?",
        default_yes: bool = True,
        timeout: Optional[int] = None,
    ) -> bool:
        """Prompt for confirmation (yes/no)."""
        confirmed, _ = await self.confirm_with_status(
            message=f"{message} [y/n]",
            default_yes=default_yes,
            timeout=timeout,
        )
        return confirmed

    async def menu_with_status(
        self,
        message: str = "",
        options: List[str] = None,
        timeout: Optional[int] = None,
    ) -> tuple[str, bool]:
        """Ask the operator to pick one of *options* in the command bar.

        The choices travel beside the question, not inside it, so the
        footer has to show both: the operator has to see what the numbers
        stand for before typing one.

        Returns:
            ``(selected_option, was_timeout)`` tuple.
        """
        choices = list(options or [])
        if not choices:
            return "", True

        hint = f"[1-{len(choices)}]"
        numbered = "\n".join(
            f"{index}. {choice}" for index, choice in enumerate(choices, 1)
        )
        if message:
            prompt = f"{message}\n{numbered} {hint}"
        else:
            prompt = f"{numbered} {hint}"
        response, was_timeout = await self.prompt_with_status(
            message=prompt, default="", timeout=timeout
        )
        if was_timeout or not response.strip():
            return choices[0], True

        try:
            index = int(response.strip()) - 1
            if 0 <= index < len(choices):
                return choices[index], False
        except ValueError:
            pass

        return choices[0], False

    async def password(
        self,
        message: str = "Password: ",
        timeout: Optional[int] = None,
    ) -> str:
        """Prompt for sensitive text / password."""
        return await self.prompt(
            message=message,
            default="",
            timeout=timeout,
        )
