"""
Main TUI Orchestrator Application for Torvalds AI Agent.

Coordinates:
- Rich Live(screen=True) render loop at target FPS
- Cross-platform non-blocking keyboard input
- Background async query execution while keeping UI responsive
- Seamless Human-in-the-Loop (HITL) prompt dialogs
- Terminal screen restoration on shutdown or signal interruption
- The log of the agent in the file, not on the screen: while the TUI is
  up the terminal belongs to the layout
"""
import asyncio
import logging
import os
import sys
import time
from contextlib import contextmanager
from typing import Any, Callable, Coroutine, Dict, List, Optional

from rich.console import Console
from rich.live import Live

from components.command_registry import HelpOptions, build_help_markdown, is_help_command
from components.config import config
from components.config_view import handle_config_markdown
from components.state import Source
from components.state_view import (
    handle_state_markdown,
    parse_state_command,
    render_forget_hint_markdown,
    render_forgotten_markdown,
)
from components.file_logging import DEFAULT_TIMESTAMP, LogFileConfig
from components.tui.layout_manager import (
    apply_pane_visibility,
    build_torvalds_layout,
    document_pane_width,
    fit_footer,
    fit_header,
    input_text_width,
    pane_content_height,
    progress_pane_width,
    render_header,
    render_footer,
    sidebar_is_visible,
    check_terminal_size,
)
from components.tui.state_bridge import (
    ProcessPull,
    TuiEventAdapter,
    TuiInputModule,
    TuiState,
)
from components.tui import hotkeys
from components.tui.input_reader import NonBlockingInputReader, PastedText
from components.tui.input_text import (
    cursor_line,
    line_count,
    move_cursor_down,
    move_cursor_up,
    normalize_paste,
    visible_line_count,
)
from components.hitl_timeout import describe_timeout
from components.hitl_question_command import (
    is_question_command,
    run_question_command,
)
from components.tui.log_routing import log_to_file
from components.tui.markdown_view import MarkdownView
from components.tui.progress_view import ProgressView
from components.tui.process_view import PANEL_TITLE, ProcessView
from components.tui.shell_input import ShellInputView, shell_input_width
from components.tui.shell_transcript import ShellTranscriptView
from components.tui.telemetry_view import TelemetryView
from components.tui.terminal_size import build_console
from core.proc import ProcessMonitor, SystemMonitor
from core.shell import ENTER_WORD, ShellMode

logger = logging.getLogger(__name__)


#: How many seconds lie between two reads of the tree of the agent.
#:
#: The pane shows a share of the CPU, and a share that is read on
#: every frame is a share nobody can read.  A second is short enough
#: for the numbers to be alive, and long enough for the read to cost
#: nothing: a sample of the tree is well under a millisecond.
PROCESS_SAMPLE_INTERVAL = 1.0

#: The setting of the file that holds the cadence of the read.
#:
#: The value of the setting is in **milliseconds** -- the unit the
#: operator counts in -- and the agent counts in seconds.
PULL_INTERVAL_SETTING = "processes_monitoring.pull_interval_ms"

#: The shortest cadence the TUI accepts, in milliseconds.
#:
#: A read that is faster than this costs more than it tells: the tree
#: of the agent is read, and the read is what the pane waits for.
MINIMUM_PULL_INTERVAL_MS = 10


def resolve_pull_interval(settings: Any = None) -> float:
    """The cadence the tree of the agent is read with, in seconds.

    The file carries the cadence in **milliseconds**, and the agent
    counts in seconds.  A value the file cannot carry is refused by
    the configuration itself, and the default of the setting stands.
    A value that is **too short** is refused here -- with a warning,
    and the default stands: a read that is faster than
    ``MINIMUM_PULL_INTERVAL_MS`` costs more than it tells.

    Args:
        settings: The configuration of the agent.  None means the
            configuration of the running agent.

    Returns:
        The cadence of the read, in seconds.
    """
    source = config if settings is None else settings
    try:
        millis = int(source.get(PULL_INTERVAL_SETTING))
    except (KeyError, TypeError, ValueError):
        logger.warning(
            "the cadence of the read of the tree is not a number - the "
            "default of %s seconds stands",
            PROCESS_SAMPLE_INTERVAL,
        )
        return PROCESS_SAMPLE_INTERVAL

    if millis < MINIMUM_PULL_INTERVAL_MS:
        logger.warning(
            "the cadence of the read of the tree is %s milliseconds, and the "
            "shortest one the TUI accepts is %s - the default of %s seconds "
            "stands",
            millis,
            MINIMUM_PULL_INTERVAL_MS,
            PROCESS_SAMPLE_INTERVAL,
        )
        return PROCESS_SAMPLE_INTERVAL

    return millis / 1000.0


#: The default TUI help screen, generated from the central command registry.
#: Kept as a module-level constant for existing importers and tests; the
#: running application uses :meth:`TuiApp._build_help_markdown` instead, which
#: takes the session's feature flags into account.
HELP_TEXT = build_help_markdown(
    HelpOptions(
        hitl=True,
        chat_history=True,
        project_manager=True,
        tui=True,
    )
)


class TuiApp:
    """
    Main TUI orchestrator managing the Live screen loop and input dispatcher.
    """

    def __init__(
        self,
        agent: Any,
        prompt_handler_fn: Callable[..., Coroutine],
        state: Optional[TuiState] = None,
        console: Optional[Console] = None,
        target_fps: int = 15,
        hitl_toggle: Optional[Any] = None,
        event_consumer: Optional[Any] = None,
        stats_enabled: bool = True,
        chat_history_enabled: bool = True,
        project_manager_enabled: bool = True,
        log_config: Optional[LogFileConfig] = None,
        timestamp: str = DEFAULT_TIMESTAMP,
        select_session_at_startup: bool = False,
        state_store: Optional[Any] = None,
    ):
        # The console asks the terminal for its size: the LINES and the
        # COLUMNS of the environment are a snapshot the shell exported,
        # and a layout drawn for a terminal that is not there is folded
        # by the terminal - the panes leave their columns and the
        # screen scrolls on every frame.
        # See components/tui/terminal_size.py.
        self.console = console or build_console()
        # The log file the agent writes into while the TUI is up.  When
        # it is None the default of the project is used.
        self.log_config = log_config
        self.timestamp = timestamp
        # The file that carries the state of the panes between the runs.
        # It is None when the TUI remembers nothing -- and that is what
        # the tests of the TUI do, so that they never touch a file of
        # the operator.
        self.state_store = state_store
        self.state = state or TuiState()
        self.agent = agent
        self.prompt_handler_fn = prompt_handler_fn
        self.target_fps = max(5, min(30, target_fps))
        self.hitl_toggle = hitl_toggle
        self.event_consumer = event_consumer
        self.stats_enabled = stats_enabled
        self.chat_history_enabled = chat_history_enabled
        self.project_manager_enabled = project_manager_enabled

        self.layout = build_torvalds_layout()
        self.input_reader = NonBlockingInputReader()
        self.markdown_view = MarkdownView(self.console)
        self.progress_view = ProgressView()
        self.telemetry_view = TelemetryView()
        self.process_view = ProcessView()

        # The shell mode (#177): the second of the two routes to the
        # shell -- the operator's, and not the model's.  It carries its
        # own state and its own two views, and nothing of the console's
        # document, command bar or registry takes part in it.
        self.shell_mode = ShellMode(start_dir=os.getcwd())
        self.shell_transcript_view = ShellTranscriptView()
        self.shell_input_view = ShellInputView()

        # The monitors of the tree of the agent, and of the machine it
        # runs on.  A monitor keeps the sample before it: a share of
        # the CPU is a difference between two samples, and the first
        # sample of a monitor has no share.
        self._process_monitor = ProcessMonitor()
        self._system_monitor = SystemMonitor()
        # What went wrong with the last read of the tree.  Empty when
        # the tree was read.
        self._process_error: str = ""

        # The cadence the tree of the agent is read with.  It comes
        # from the file the operator already has -- the
        # "[processes_monitoring]" section of it -- and it is in
        # milliseconds there.  A cadence that is too short to be worth
        # the cost is refused: with a warning, and the default stands.
        self._pull_interval = resolve_pull_interval(config)

        # The bindings of the hot-keys.  They come from the file the
        # operator already has: the "[hotkeys]" section of it.  A chord
        # the operating system takes, a chord that cannot be read and a
        # chord that two actions ask for are refused -- with a warning,
        # and the default stands.  A refusal never stops the TUI.
        self.hotkeys = hotkeys.resolve(config)

        self._active_query_task: Optional[asyncio.Task] = None
        self._is_paused: bool = False
        self._live: Optional[Live] = None

        # The jobs that work in the background.  The choice of the session
        # and the chat commands touch the database and the tokenizer, and
        # a session with a long history takes seconds to read: done in
        # the loop that paints the layout, they would freeze it.
        self._session_task: Optional[asyncio.Task] = None
        self._chat_command_task: Optional[asyncio.Task] = None
        self._state_refresh_task: Optional[asyncio.Task] = None
        # The job that asks the MCP servers for their tools.  A handshake
        # is network I/O and a stdio server is a process: done in the loop
        # that paints the layout, it would freeze the pane.
        self._mcp_command_task: Optional[asyncio.Task] = None
        # The job that reads the tree of the agent.
        self._process_task: Optional[asyncio.Task] = None

        # The operator has not chosen the session yet.  The picker is in
        # the document pane, and the agent waits: a question typed before
        # the choice would run in the session that was active last, which
        # is the defect the picker came to close.
        self._awaiting_session: bool = select_session_at_startup

    @contextmanager
    def pause_screen(self):
        """
        Temporarily pause the Live TUI screen.
        Used for external full-screen tools like Whiptail dialogs.
        """
        if self._live and self._live.is_started:
            self._live.stop()
            self.input_reader.stop()
            self._is_paused = True
        try:
            yield
        finally:
            if self._live and self._is_paused:
                self.input_reader.start()
                self._live.start()
                self._is_paused = False

    async def run(self) -> None:
        """
        Start and run the main interactive TUI event loop.
        """
        # Minimum size check
        sufficient, w, h = check_terminal_size(self.console)
        if not sufficient:
            self.console.print(
                f"[yellow]Warning: Terminal size ({w}x{h}) is smaller than recommended (80x24). "
                f"TUI will adapt but may appear crowded.[/yellow]"
            )
            await asyncio.sleep(1.0)

        # The operator is asked which session to work in, inside the
        # layout: the picker is in the document pane, and the agent waits
        # for the answer.  The classic console asks the same question in
        # the terminal, before the REPL starts.
        if self._awaiting_session:
            self._show_session_picker()

        # Initialize input reader
        self.input_reader.start()

        # The operator is told what the file of the configuration said:
        # the chords that were refused, and the file that was created.
        # The notice is in the header, and not in a pane: a notice that
        # lives in a pane is silenced by the pane that hides it.
        self._report_startup_notices()

        # The terminal belongs to the layout while the TUI is up, so the
        # log of the agent goes into the file.  The operator decided on
        # 2026-11-13: the log must go into the file, not be painted over.
        # See components/tui/log_routing.py.
        with log_to_file(self.log_config, timestamp=self.timestamp):
            # Create Live display with screen=True (full terminal takeover)
            with Live(
                self.layout,
                console=self.console,
                screen=True,
                auto_refresh=False,
                redirect_stdout=False,
                redirect_stderr=False,
            ) as live:
                self._live = live
                tick_interval = 1.0 / self.target_fps

                # The tree of the agent is read in the background, and
                # the pane shows the last sample.  The read is cheap,
                # and it is done away from the loop that paints the
                # layout.
                self._process_task = asyncio.create_task(
                    self._sample_the_processes()
                )

                try:
                    while not self.state.exit_requested:
                        start_tick = time.monotonic()

                        # 1. Process keyboard inputs
                        self._process_keyboard_input()

                        # 2. Render frame components
                        self._update_layout_panes()

                        # 3. Refresh display
                        if not self._is_paused:
                            live.update(self.layout, refresh=True)

                        # 4. Sleep remainder of frame tick
                        elapsed = time.monotonic() - start_tick
                        sleep_time = max(0.005, tick_interval - elapsed)
                        await asyncio.sleep(sleep_time)

                except (KeyboardInterrupt, asyncio.CancelledError):
                    logger.info("TUI loop interrupted")
                finally:
                    self.input_reader.stop()
                    # A command of the shell mode that still runs is a
                    # process of the operator's machine: it is let go with
                    # the screen (#177).
                    self.shell_mode.close()
                    for task in (
                        self._active_query_task,
                        self._session_task,
                        self._chat_command_task,
                        self._mcp_command_task,
                        self._state_refresh_task,
                        self._process_task,
                    ):
                        if task and not task.done():
                            task.cancel()

    def _process_keyboard_input(self) -> None:
        """Read and handle pending keys from the non-blocking input reader.

        The keys that are waiting are read in one piece: the keys that
        arrive while they are handled are read by the next tick.

        The reader is not asked for one key after the other until the
        terminal goes quiet.  A terminal repeats a key that is held --
        the arrow keys are the ones the operator holds -- and a reader
        that waits for the quiet would keep the screen for as long as
        the key was held: the cursor of the operator would stand still,
        and would jump to the place it belongs to when the key was
        released.
        """
        for key in self.input_reader.poll_keys():
            self._handle_key(key)

    def _input_width(self) -> int:
        """The number of cells the command bar gives the text of the operator.

        The text of the operator is wrapped at this width: a text that
        reaches the end of the view moves to the next line, the way the
        question of the agent moves to the next line in the
        agent-question mode.

        Returns:
            The number of cells of the text on one line.
        """
        return input_text_width(
            self.console.width,
            hitl_active=self.state.hitl_active,
            is_busy=self.state.is_busy,
            hitl_input_type=self.state.hitl_input_type,
        )

    def _handle_key(self, key: str) -> None:
        """Process a single normalized keystroke."""
        # The shell mode (#177) owns the keys while it is on the screen:
        # the operator is typing in the shell, and the keys of the console
        # would edit the line the console keeps underneath.  A chord
        # carries no text and cannot eat what is being written, so the
        # chords of the console stay live in the shell as well.
        if (
            self.shell_mode.active
            and not self.state.hitl_active
            and not self._chord_is_global(key)
        ):
            # A paste is text and not a key: the text of the clipboard is
            # cleaned here, because the control characters are the
            # terminal's, and the shell - a library of the core - does not
            # own a terminal.
            if isinstance(key, PastedText):
                self.shell_mode.insert_text(normalize_paste(key))
            # The page keys walk the pane of the transcript: the window is
            # the view's, since the lines are wrapped to the width of the
            # pane, and a page of a transcript nobody wrapped is a page of
            # the wrong size.
            elif key in ("PGUP", "PGDN"):
                if key == "PGUP":
                    self.shell_transcript_view.scroll_up()
                else:
                    self.shell_transcript_view.scroll_down()
            else:
                self.shell_mode.handle_key(key)
            return

        with self.state._lock:
            buf = self.state.input_buffer
            pos = self.state.cursor_pos

            # A paste: the text of the clipboard, in one piece.  It is
            # read before the named keys, because the text of a paste
            # may be anything -- the name of a key among them.  A paste
            # is never taken by a hot-key.
            if isinstance(key, PastedText):
                self._insert_text(key)
                # The text of a paste goes into the input, and it takes
                # the focus back with it -- the way a printable
                # character does, and the way an Alt chord does.  The
                # paste was the one path into the input that did not:
                # the operator pasted a question of several lines, and
                # the arrow keys scrolled the document instead of
                # walking his cursor.
                self.state.set_focus(hotkeys.FOCUS_INPUT)
                return

            # The hot-keys.  They are read before the keys of the
            # command bar, and a key that no binding claims falls
            # through to it untouched: a hot-key must never eat what
            # the operator is typing.
            if self._apply_hot_key(key):
                return

            # Enter Key: Submit command or HITL response
            if key == "ENTER":
                self._handle_enter_pressed()
                return

            # Backspace Key
            if key == "BACKSPACE":
                if pos > 0:
                    self.state.input_buffer = buf[:pos - 1] + buf[pos:]
                    self.state.cursor_pos = pos - 1
                return

            # Delete Key
            if key == "DELETE":
                if pos < len(buf):
                    self.state.input_buffer = buf[:pos] + buf[pos + 1:]
                return

            # Arrow Navigation
            if key == "LEFT":
                self.state.cursor_pos = max(0, pos - 1)
                return
            if key == "RIGHT":
                self.state.cursor_pos = min(len(buf), pos + 1)
                return
            if key == "HOME":
                self.state.cursor_pos = 0
                return
            if key == "END":
                self.state.cursor_pos = len(buf)
                return

            # History Navigation
            if key == "UP":
                # The input of more than one line has lines of its own
                # to walk through.  The history is reached at the first
                # line of the input -- and the input the operator was
                # writing is kept, and comes back when he walks down
                # again.
                width = self._input_width()
                if line_count(buf, width) > 1 and cursor_line(buf, pos, width) > 0:
                    self.state.cursor_pos = move_cursor_up(buf, pos, width)
                    return
                if self.state.command_history:
                    if self.state.history_index == -1:
                        self.state._saved_input = buf
                        self.state.history_index = len(self.state.command_history) - 1
                    elif self.state.history_index > 0:
                        self.state.history_index -= 1
                    
                    hist_cmd = self.state.command_history[self.state.history_index]
                    self.state.input_buffer = hist_cmd
                    self.state.cursor_pos = len(hist_cmd)
                return

            if key == "DOWN":
                # The history is reached at the last line of the input.
                width = self._input_width()
                if (
                    line_count(buf, width) > 1
                    and cursor_line(buf, pos, width) < line_count(buf, width) - 1
                ):
                    self.state.cursor_pos = move_cursor_down(buf, pos, width)
                    return
                if self.state.history_index != -1:
                    if self.state.history_index < len(self.state.command_history) - 1:
                        self.state.history_index += 1
                        hist_cmd = self.state.command_history[self.state.history_index]
                        self.state.input_buffer = hist_cmd
                        self.state.cursor_pos = len(hist_cmd)
                    else:
                        self.state.history_index = -1
                        self.state.input_buffer = self.state._saved_input
                        self.state.cursor_pos = len(self.state.input_buffer)
                return

            # Page Up / Page Down (Document Viewer Scrolling)
            if key == "PGUP":
                self.state.scroll_up(lines=6)
                return
            if key == "PGDN":
                self.state.scroll_down(lines=6)
                return

            # Exit / Interrupt shortcuts
            if key in ("CTRL_C", "CTRL_D"):
                if buf:
                    # Clear current buffer
                    self.state.input_buffer = ""
                    self.state.cursor_pos = 0
                else:
                    self.state.exit_requested = True
                return

            # An Alt chord: the terminal sends the ESC, and then the
            # key itself.  No Alt chord may be bound -- the desktop
            # owns them -- so the character goes into the input, the
            # way it goes into the input of every editor.
            if key.startswith("ALT_"):
                character = " " if key == "ALT_SPACE" else key[4:]
                if len(character) == 1 and character.isprintable():
                    self.state.input_buffer = buf[:pos] + character + buf[pos:]
                    self.state.cursor_pos = pos + 1
                    self.state.set_focus(hotkeys.FOCUS_INPUT)
                return

            # Printable Character
            if len(key) == 1 and key.isprintable():
                self.state.input_buffer = buf[:pos] + key + buf[pos:]
                self.state.cursor_pos = pos + 1
                # **A printable character always goes into the input,
                # and it takes the focus back.**  The operator is never
                # trapped in a pane: he scrolls the progress pane, he
                # types a character, and he is at the command bar again,
                # with the character in the buffer.
                self.state.set_focus(hotkeys.FOCUS_INPUT)

    # ------------------------------------------------------------------
    # The hot-keys
    # ------------------------------------------------------------------

    def _chord_is_global(self, key: str) -> bool:
        """Whether a key is a chord of the console that is always live.

        Args:
            key: The name of the key, the way the reader names it.

        Returns:
            True when the key is bound to an action and the binding is
            global.
        """
        binding = hotkeys.match(key, self.hotkeys)
        return binding is not None and binding.scope == hotkeys.SCOPE_GLOBAL

    def _apply_hot_key(self, key: str) -> bool:
        """Apply the hot-key of a key, when one claims it.

        The chords are global: they are live whatever the operator is
        doing, because a chord carries no text and cannot eat what is
        being written.  The keys of a pane are live only while that
        pane has the focus.

        Args:
            key: The name of the key, the way the reader names it.

        Returns:
            True when the key was claimed, and the application must not
            handle it again.
        """
        binding = hotkeys.match(key, self.hotkeys)
        if binding is None:
            return False

        if not self._hot_key_is_live(binding):
            return False

        # Every action is a method of the application, and the name of
        # the method is the name of the action: "toggle.telemetry" is
        # "_hotkey_toggle_telemetry".  A new hot-key is a row in the
        # registry and a method -- and nothing else.
        method = getattr(self, f"_hotkey_{binding.action.replace('.', '_')}", None)
        if method is None:
            return False

        method()
        return True

    def _hot_key_is_live(self, binding: hotkeys.HotKey) -> bool:
        """Whether the binding may be applied right now.

        Args:
            binding: The binding of the key.

        Returns:
            True when the binding may be applied.
        """
        if binding.scope == hotkeys.SCOPE_GLOBAL:
            # The chords are always live -- also while the answer of
            # the agent is being typed: a chord carries no text.
            return True

        if binding.scope != hotkeys.SCOPE_PANE:
            return False

        if self.state.hitl_active or self._awaiting_session:
            # The answer of the operator is being typed: every key that
            # is not a chord is his.
            return False

        return hotkeys.is_live(binding, self.state.focus)

    def _hotkey_toggle_telemetry(self) -> None:
        """Show or hide the *Agent Telemetry & State* pane."""
        self._toggle_sidebar_view("telemetry_pane", "Agent Telemetry & State")

    def _hotkey_toggle_progress(self) -> None:
        """Show or hide the *Workflow & Tool Progress* pane."""
        self._toggle_pane("progress_pane", "Workflow & Tool Progress")

    def _hotkey_toggle_process(self) -> None:
        """Show or hide the *Processes Monitoring* pane."""
        self._toggle_sidebar_view("process_pane", PANEL_TITLE)

    def _hotkey_artifact_save(self) -> None:
        """Save the answer of the last run as an artifact.

        The key is pressed, not typed: it carries no path and no name
        of its own, so the application decides both.  The artifact is
        written under the project when the agent works in one, and
        under ``~/.torvalds/`` when it works on its own.

        The key is meant for the moment the run is over, and it is
        harmless at every other one:

        * an answer that is still being written is not an artifact --
          the press is refused, and says why;
        * a document that is not the answer of a run -- ``\\stats``,
          ``\\help``, a cleared pane -- is not an artifact either: it
          is the output of a command, and a file carrying it under the
          name of an answer would be a file that lies.

        A file that cannot be written is a notification, never a
        traceback: the rule the configuration file, the state file and
        the pane state all already follow.
        """
        from components import artifact

        state = self.state

        # The answer is being written, or the run is not over.  This
        # refusal comes first on purpose: while a run writes, the flag
        # of the answer still belongs to the run before it, and the
        # operator reading "not an answer" there would be told the
        # wrong thing.
        if state.is_busy or state.answer_is_writing:
            self.state.show_notification(
                "The answer is still being written -- press the key "
                "again when it is complete.",
                duration=4.0,
            )
            return

        if not state.document_is_an_answer or not state.markdown_content.strip():
            self.state.show_notification(
                "Nothing to save: the pane is not showing the answer "
                "of a run.",
                duration=4.0,
            )
            return

        try:
            path = artifact.save_artifact(
                state.markdown_content,
                # The record of the run is the source of the words: the
                # request the operator typed and the exchange he had
                # with the agent.  A second copy of the prompt here is a
                # copy that can disagree with the pane.
                transcript=state.transcript,
                session=state.chat_session_name,
                project=state.active_project,
                project_path=state.project_path,
                model=state.model_name,
                tokens=artifact.tokens_of(state.last_stats),
            )
        except OSError as exc:
            logger.warning("The artifact was not written: %s", exc)
            self.state.show_notification(
                f"The artifact was not written: {exc}",
                duration=6.0,
            )
            return

        self.state.show_notification(
            f"Artifact saved: {path}",
            duration=6.0,
        )

    def _toggle_sidebar_view(self, pane: str, name: str) -> None:
        """Show or hide a view of the bottom of the sidebar.

        The two views share the place: showing one of them hides the
        other one, and the focus follows the view the operator asked
        for.

        Args:
            pane: The name of the pane in the layout.
            name: The name of the pane, for the operator.
        """
        before = self.state.pane_state()
        visible = self.state.toggle_sidebar_view(pane)
        self._follow_the_focus(pane, visible)
        self.state.show_notification(
            f"The {name} pane is {'shown' if visible else 'hidden'}.",
            duration=2.5,
        )
        self._save_pane_state(before, self.state.pane_state())

    def _follow_the_focus(self, pane: str, visible: bool) -> None:
        """Give the focus to the view that is on the screen.

        The focus was on the bottom of the sidebar, and the bottom of
        the sidebar carries another view now: the focus follows it.
        When the view is gone, the focus goes back to the document --
        the pane the answer of the agent is written in.

        The focus that was somewhere else stays where it is: the
        operator is reading another pane, and the pane he asked for
        waits for him.

        Args:
            pane: The name of the pane that was toggled.
            visible: Whether the pane is on the screen now.
        """
        if self.state.focus not in (
            hotkeys.FOCUS_TELEMETRY,
            hotkeys.FOCUS_PROCESS,
        ):
            return

        if not visible:
            self.state.set_focus(hotkeys.FOCUS_DOCUMENT)
            return

        if pane == "process_pane":
            self.state.set_focus(hotkeys.FOCUS_PROCESS)
        else:
            self.state.set_focus(hotkeys.FOCUS_TELEMETRY)

    def _toggle_pane(self, pane: str, name: str) -> None:
        """Show or hide a pane, and say what happened.

        The space of a hidden pane goes to its sibling: the sidebar
        carries one pane instead of two, and the pane that is left
        takes the whole of it.

        Args:
            pane: The name of the pane in the layout.
            name: The name of the pane, for the operator.
        """
        before = self.state.pane_state()
        visible = self.state.toggle_pane(pane)
        self.state.show_notification(
            f"The {name} pane is {'shown' if visible else 'hidden'}.",
            duration=2.5,
        )
        self._save_pane_state(before, self.state.pane_state())

    def _save_pane_state(
        self,
        before: Dict[str, Any],
        after: Dict[str, Any],
    ) -> None:
        """Write the state of the panes into the file that carries it.

        Only the keys that **changed** are written.  A value that was
        inherited from the global file is never copied into the file of
        the project: the moment it is copied there, it shadows the
        global file, and a change of the global file stops reaching the
        project.

        A file that cannot be written is a **warning**, not a failure:
        the TUI keeps running, and the operator is told.

        Args:
            before: The state of the panes before the change.
            after: The state of the panes after it.
        """
        store = self.state_store
        if store is None:
            return

        changed = {
            key: value
            for key, value in after.items()
            if before.get(key) != value
        }
        if not changed:
            return

        problem = ""
        try:
            for key, value in changed.items():
                store.set(key, value)
            reported = store.save()
            if reported:
                problem = reported
        except Exception as exc:  # pragma: no cover - the TUI goes on
            problem = f"the state of the panes was not written: {exc}"

        if problem:
            logger.warning("%s", problem)
            self.state.show_notification(problem, duration=5.0)

    def _handle_state_command(self, argument: str) -> None:
        """The ``\\state`` command — the effective state, and the forget.

        Args:
            argument: What came after the command.
        """
        store = self.state_store
        if store is None:
            self.state.set_markdown_content(
                "**The state of the agent is not available.**"
            )
            return

        verb, subject = parse_state_command(argument)

        if verb == "show":
            self.state.set_markdown_content(
                handle_state_markdown(store, subject)
            )
            return

        self._forget_state(subject)

    def _forget_state(self, subject: str) -> None:
        """Forget what the agent remembers.

        The key is removed from every file that carries it, and the panes
        follow the state: the operator sees the result at once, and the
        next start agrees with it.

        Args:
            subject: The key to forget, or ``all`` for every key.
        """
        store = self.state_store
        if store is None:
            return

        if not subject:
            self.state.set_markdown_content(render_forget_hint_markdown())
            return

        # Where every key came from, before the forget: the answer says
        # it, and the file it is gone from is the one the operator knows.
        sources = {
            row.key: Source.short(row.source) for row in store.effective()
        }

        everything = subject.lower() == "all"
        if everything:
            forgotten = store.forget_all()
        else:
            forgotten = [subject] if store.forget(subject) else []

        problem = store.save()

        # The panes follow the state: what is on the screen is what the
        # files say, and the next start agrees with it.
        for found in self.state.restore_panes(store):
            store.problems.append(found)

        if problem:
            self.state.show_notification(problem, duration=6.0)

        self.state.set_markdown_content(
            render_forgotten_markdown(
                store,
                forgotten,
                sources,
                problem,
                everything=everything,
            )
        )

    def _hotkey_focus_next(self) -> None:
        """Give the focus to the next pane."""
        self.state.move_focus(1)

    def _hotkey_focus_previous(self) -> None:
        """Give the focus to the previous pane."""
        self.state.move_focus(-1)

    def _hotkey_focus_input(self) -> None:
        """Give the focus back to the command bar."""
        self.state.set_focus(hotkeys.FOCUS_INPUT)

    def _hotkey_scroll_up(self) -> None:
        """Scroll the focused pane by one line."""
        self._scroll_focused_pane(-1)

    def _hotkey_scroll_down(self) -> None:
        """Scroll the focused pane by one line."""
        self._scroll_focused_pane(1)

    def _hotkey_scroll_page_up(self) -> None:
        """Scroll the focused pane by one page."""
        self._scroll_focused_pane(-self._page_height())

    def _hotkey_scroll_page_down(self) -> None:
        """Scroll the focused pane by one page."""
        self._scroll_focused_pane(self._page_height())

    def _hotkey_scroll_home(self) -> None:
        """Go to the top of the focused pane."""
        focus = self.state.focus
        if focus == hotkeys.FOCUS_DOCUMENT:
            self.state.scroll_home()
            return
        self.state.scroll_of(focus).scroll_home()

    def _hotkey_scroll_end(self) -> None:
        """Go to the bottom of the focused pane."""
        focus = self.state.focus
        if focus == hotkeys.FOCUS_DOCUMENT:
            self.state.scroll_end()
            return
        self.state.scroll_of(focus).scroll_end()

    def _scroll_focused_pane(self, lines: int) -> None:
        """Scroll the pane that has the focus.

        Args:
            lines: How many lines -- and the sign says which way.
        """
        focus = self.state.focus
        if focus == hotkeys.FOCUS_DOCUMENT:
            if lines < 0:
                self.state.scroll_up(lines=-lines)
            else:
                self.state.scroll_down(lines=lines)
            return

        scroll = self.state.scroll_of(focus)
        if lines < 0:
            scroll.scroll_up(-lines)
        else:
            scroll.scroll_down(lines)

    def _page_height(self) -> int:
        """The number of lines a page of the focused pane is."""
        focus = self.state.focus
        if focus == hotkeys.FOCUS_DOCUMENT:
            return max(1, self.state.document_height)
        return max(1, self.state.scroll_of(focus).height)

    async def _sample_the_processes(self) -> None:
        """Read the tree of the agent, over and over again.

        The read is done in a thread: the kernel is asked for the
        numbers of the processes, and the loop that paints the layout
        must not wait for it.

        The tree that is read is the tree of the agent itself: the
        process the TUI runs in, and every process below it -- the
        commands the agent starts, and what they cost.

        A tree that cannot be read is reported in the pane, and the
        read goes on: the pane says what went wrong, and the next
        sample may work.

        Every pull is measured, and the measurement is put into the
        state: the pane says how fresh the tree is, and what it costs
        to keep it fresh.
        """
        while not self.state.exit_requested:
            pull = await self._pull_the_processes()
            self.state.set_process_pull(pull)
            await asyncio.sleep(self._pull_interval)

    async def _pull_the_processes(self) -> ProcessPull:
        """One pull of the tree of the agent, and what it cost.

        The pull is the read of the tree, the read of the machine, and
        the putting of both into the state.  The three are measured
        with the clock of the process, and the cost of them is what
        the pane shows in its *Update* row.

        The cost of the painting of the frame is **not** measured here:
        the pane is painted on every frame, whether a pull happened
        or not, and that cost belongs to every pane and not to the
        pull.

        Returns:
            What the pull cost, and the cadence it runs with.
        """
        started = time.monotonic()
        try:
            snapshot = await asyncio.to_thread(self._process_monitor.sample)
            system = await asyncio.to_thread(self._system_monitor.sample)
        except Exception as exc:  # noqa: BLE001 - the pane says it
            error = f"The tree could not be read: {exc}"
            if error != self._process_error:
                logger.warning("%s", error)
            self._process_error = error
            self.state.set_process_sample(None, None, error)
        else:
            if self._process_error:
                logger.info("The tree of the processes is read again.")
            self._process_error = ""
            self.state.set_process_sample(snapshot, system, "")
        return ProcessPull(
            interval_seconds=self._pull_interval,
            duration_ms=(time.monotonic() - started) * 1000.0,
        )

    def _report_startup_notices(self) -> None:
        """Tell the operator what the file of the configuration said.

        A chord that was refused is a warning, not a failed boot: the
        default stands, and the operator is told which setting of which
        file was refused and why.
        """
        for problem in self.hotkeys.problems:
            logger.warning("The hot-key was refused: %s", problem)

        notices = list(self.hotkeys.problems)

        if self.state_store is not None:
            for problem in self.state_store.problems:
                logger.warning("The state of the panes: %s", problem)
                notices.append(problem)

        if notices:
            self.state.show_notification("  ".join(notices), duration=12.0)
            return

        if config.created is not None:
            # The TUI creates the file silently -- the message would be
            # lost in the screen the TUI takes over.  It is shown in
            # the header instead.
            self.state.show_notification(
                f"The configuration template was created at {config.created} "
                f"— every setting in it is commented out, so the defaults "
                f"are used",
                duration=12.0,
            )

    def _insert_text(self, text: str) -> None:
        """Put text into the input, at the cursor.

        The line endings of a paste are turned into the line break of
        the input: the text of the clipboard arrives with the line
        endings of the system it was copied on.

        Args:
            text: The text to insert.
        """
        text = normalize_paste(text)
        pos = self.state.cursor_pos
        buffer = self.state.input_buffer
        self.state.input_buffer = buffer[:pos] + text + buffer[pos:]
        self.state.cursor_pos = pos + len(text)

    def _handle_enter_pressed(self) -> None:
        """Handle Enter key press (submission)."""
        # While the shell is on the screen the bar is the shell's: the
        # line goes to it and never to the model (R3 of #177).
        if self.shell_mode.active and not self.state.hitl_active:
            self.shell_mode.submit_typed_line()
            return

        # The text as the operator wrote it.  The line break at the end
        # of the text is the end of the message, and it is not a part of
        # it; the line breaks inside the text, and the indentation of a
        # pasted block, are.
        text = self.state.input_buffer.rstrip("\n")

        # The command that is matched is the text without the spaces
        # around it: "\exit " is the "\exit" command, and a text of
        # spaces is not a command at all.
        cmd = text.strip()

        # If HITL mode is active, submit input to waiting future
        if self.state.hitl_active:
            if self.state.hitl_future and not self.state.hitl_future.done():
                self.state.hitl_future.set_result(cmd)
            self.state.input_buffer = ""
            self.state.cursor_pos = 0
            return

        # The session has not been chosen yet: what was typed is the
        # answer to the picker, and the agent waits for it.
        if self._awaiting_session:
            self._handle_session_selection(cmd)
            return

        # Empty command
        if not cmd:
            return

        # Record in history
        self.state.command_history.append(text)
        self.state.history_index = -1
        self.state.input_buffer = ""
        self.state.cursor_pos = 0

        # "\$" + Enter is the way into the shell mode (#177).  The word
        # is a word of the console, and it carries the backslash that the
        # other words carry: a bare "$" is what a request to the model often
        # begins with, and the key to a shell is not a character to be typed
        # by accident.  The line is the word, and nothing else on it:
        # "\$ ls" is not a command of the shell, it is what it always
        # was -- a request to the model.
        if cmd == ENTER_WORD:
            self.shell_mode.enter()
            return

        # Handle built-in slash commands
        cmd_lower = cmd.lower()
        if cmd_lower in ("\\exit", "\\quit"):
            self.state.exit_requested = True
            return

        if cmd_lower == "\\clear":
            self.state.clear_markdown()
            self.state.show_notification("Document pane cleared.")
            return

        if is_help_command(cmd):
            self.state.set_markdown_content(self._build_help_markdown())
            return

        if cmd_lower == "\\keys":
            # The keys of the TUI, from the one table that owns them:
            # the keys of the command bar and the hot-keys of the panes.
            self.state.set_markdown_content(
                hotkeys.keys_markdown(self.hotkeys)
            )
            return

        if cmd_lower == "\\stats":
            self._render_stats_to_markdown()
            return

        name, _, argument = cmd.partition(" ")
        if name.lower() == "\\config":
            # The effective configuration and where every value came
            # from — and, with an argument, a change of the file:
            # "\config <setting> <value>" writes the value into it.
            self.state.set_markdown_content(
                handle_config_markdown(config, argument.strip())
            )
            return

        if name.lower() == "\\state":
            # The effective state of the agent, and the file every value
            # came from: "why is the pane the way it is?" — and the verb
            # that makes the agent forget.
            self._handle_state_command(argument.strip())
            return

        if cmd_lower == "\\toggle-hitl" and self.hitl_toggle:
            asyncio.create_task(self._toggle_hitl_action())
            return

        if cmd_lower == "\\hitl-status":
            self._render_hitl_status_to_markdown()
            return

        if is_question_command(cmd):
            # A predefined HITL question: the operator is asked in the
            # command bar, the answer comes back, and it is processed.
            # No tool is run and the model is not called.
            asyncio.create_task(self._run_question_command(cmd))
            return

        # The remaining HITL commands (\hitl-on, \hitl-off, \hitl-help) are
        # handled by the runtime toggle itself.
        if self.hitl_toggle and self.hitl_toggle.is_hitl_command(cmd):
            asyncio.create_task(self._run_hitl_command(cmd))
            return

        # ---- Tool selection commands ----
        if cmd_lower == "\\tools":
            self._render_tool_selection_menu()
            return

        if cmd_lower == "\\tool-list":
            self._render_tool_list()
            return

        if cmd_lower.startswith("\\tool-select"):
            self._handle_tool_select_command(cmd)
            return

        # ---- The skills the agent carries ---------------------------
        #
        # The procedures are built at start-up and the model is the only
        # one that saw them until now.  The pane reads the roots again on
        # every invocation: a skill copied into the project during the
        # session is shown by the command that follows the copy.
        if cmd_lower == "\\skills":
            self._render_skill_list()
            return

        # ---- The MCP servers of the file ----------------------------
        #
        # "What do my servers actually offer?"  The command asks each
        # enabled server for its catalog - one live tools/list request
        # per server - and renders it.  It reads the file of the servers
        # and the protocol, and nothing of the tool selection: the tools
        # the agent holds are the same before and after it runs.
        if cmd_lower == "\\mcp":
            if self._mcp_command_task and not self._mcp_command_task.done():
                self.state.show_notification(
                    "The MCP servers are still being asked.", duration=2.5
                )
                return
            self.state.show_notification(
                "Asking the MCP servers for their tools...", duration=2.0
            )
            self._mcp_command_task = asyncio.create_task(self._run_mcp_command())
            return

        # ---- Project management commands ----
        if self.project_manager_enabled:
            from components.tui.project_manager_view import handle_project_command_markdown

            if cmd_lower.startswith("\\project") or cmd_lower.startswith("\\projects"):
                try:
                    project_md = handle_project_command_markdown(cmd)
                except Exception as e:
                    project_md = f"# Project Command\n\n**Error:** {e}"
                if project_md:
                    self.state.set_markdown_content(project_md)
                return

        # ---- Chat history commands ----
        #
        # The commands read the database and the history of the session,
        # and a session with a long history takes seconds to read.  They
        # run in the background, like the picker of the sessions: in the
        # loop that paints the layout, they would freeze it.
        if self.chat_history_enabled and self._is_chat_command(cmd):
            self._chat_command_task = asyncio.create_task(
                self._run_chat_command(cmd)
            )
            return

        # Standard agent query: Launch async task
        if self.state.is_busy:
            self.state.show_notification("Agent is busy processing. Please wait.", duration=2.5)
            return

        # The agent gets the text as the operator wrote it.
        self._active_query_task = asyncio.create_task(
            self._execute_agent_query(text)
        )

    async def _execute_agent_query(self, query: str) -> None:
        """Execute agent workflow in background without freezing UI loop."""
        self.state.set_busy(True, query)
        self.state.markdown_content = ""

        try:
            response, stats = await self.prompt_handler_fn(
                cmd=query,
                agent=self.agent,
                enable_stats=self.stats_enabled,
                event_consumer=self.event_consumer,
            )

            # If response is None or empty, provide fallback
            if not response:
                response = "*No output returned from agent.*"

            # The answer of the run is the document that was already
            # on the screen: it was written while the operator watched
            # it.  The answer is complete, and the window of the pane
            # goes to the end of it.
            #
            # The report of the request follows the answer.  The console
            # of the CLI prints it under the rule of the answer, and the
            # TUI showed only the counters of the run in the telemetry
            # pane -- never the report of the request the operator made.
            # Both read it from ``format_request_report``, so the two
            # windows cannot say different things about the same run.
            #
            # A rule stands between them, with one blank line on either
            # side of it: the operator asked for the separation, and a
            # blank line alone let the report read as the last paragraph
            # of the answer.  The rule and its padding are built in one
            # place -- ``format_answer_with_report`` -- and not here.
            document = response
            if stats:
                from components.stats_handler import format_answer_with_report

                document = format_answer_with_report(response, stats)

            self.state.set_markdown_content(document, answer_is_complete=True)

            if stats:
                self.state.update_telemetry_stats(stats)
                # Persist stats to cache if configured
                from components.stats_handler import STATS_PERSIST
                if STATS_PERSIST:
                    from agent_cache_system import save_request_stats
                    save_request_stats(stats.to_dict())

        except Exception as e:
            from components.llm_errors import (
                describe,
                log_failure,
                provider_of_the_llm,
            )

            # The traceback goes to the log; the panel gets a message
            # that says what actually went wrong.
            log_failure(e)
            provider = provider_of_the_llm(getattr(self.agent, "llm", None))
            self.state.set_markdown_content(
                f"# Error during execution\n\n{describe(e, provider)}",
                answer_is_complete=True,
            )
            logger.error("Agent execution failed: %s", e)
        finally:
            self.state.set_busy(False)
            self._refresh_cache_metrics()

    def _build_help_markdown(self) -> str:
        """
        Build the help screen for the current session.

        The command list comes from the central registry, filtered by the
        feature flags that are actually enabled in this TUI session, so the
        help screen never advertises a command that would fail.

        Returns:
            str: Markdown document describing every available command.
        """
        options = HelpOptions(
            hitl=True,
            chat_history=self.chat_history_enabled,
            project_manager=self.project_manager_enabled,
            tui=True,
            )
        return build_help_markdown(options)

    def _render_stats_to_markdown(self) -> None:
        """Format request statistics summary into Markdown view."""
        from agent_cache_system import get_stats_summary
        summary = get_stats_summary()

        if "message" in summary:
            content = f"# Request Statistics\n\n{summary['message']}"
        else:
            content = f"""# 📊 Request Statistics Summary

| Metric | Value |
| :--- | :--- |
| **Total Requests** | {summary.get('total_requests', 0)} |
| **Total Tokens** | {summary.get('total_tokens', 0):,} |
| **Total LLM Calls** | {summary.get('total_llm_calls', 0):,} |
| **Total Tool Calls** | {summary.get('total_tool_calls', 0):,} |
| **Avg Tokens/Request** | {summary.get('avg_tokens_per_request', 0):,.1f} |
| **Avg Duration** | {summary.get('avg_duration_ms', 0):,.1f}ms |
| **Avg LLM Calls/Request** | {summary.get('avg_llm_calls_per_request', 0):,.1f} |
| **Total Errors** | {summary.get('total_errors', 0)} |
"""
        self.state.set_markdown_content(content)

    def _render_hitl_status_to_markdown(self) -> None:
        """Display HITL status in Markdown view."""
        if not self.hitl_toggle:
            self.state.set_markdown_content("# HITL Status\n\nHITL is not configured.")
            return

        status_info = self.hitl_toggle.status_sync()
        hitl_stats = self.event_consumer.get_hitl_stats() if self.event_consumer else {}

        content = f"""# 🤖 Human-in-the-Loop (HITL) Status

| Setting | Current Value |
| :--- | :--- |
| **HITL Enabled** | {'🟢 YES' if status_info.get('enabled') else '🔴 NO'} |
| **Method** | {hitl_stats.get('method', 'TUI Command Bar')} |
| **Timeout** | {describe_timeout(hitl_stats.get('timeout'))} |
| **Default Answer** | '{hitl_stats.get('default_answer', '')}' |
| **Questions Asked** | {hitl_stats.get('question_count', 0)} |
| **Timeouts** | {hitl_stats.get('timeout_count', 0)} |
| **Runtime Toggles** | {status_info.get('toggle_count', 0)} |
"""
        self.state.set_markdown_content(content)

    # ------------------------------------------------------------------
    # Tool selection
    # ------------------------------------------------------------------

    def _render_tool_selection_menu(self) -> None:
        """Render the tool category menu, with the loaded tools named.

        The menu is the picker of the categories - but the operator
        wants to know what the agent holds *now*, and the names of the
        tools that were picked at startup are under the menu.
        """
        from components.tui.tool_selection_view import (
            discover_all_tools,
            render_categories_markdown,
            render_loaded_tools_markdown,
        )

        try:
            tools = discover_all_tools()
        except Exception as e:
            self.state.set_markdown_content(
                f"# 🧰 Startup Tool Selection\n\n**Error:** {e}"
            )
            return

        from agent_tool_selection import group_tools_by_category, split_mcp_tools

        # The MCP servers are not a category of the menu: the operator
        # has already chosen them by writing the file of the servers.
        _, selectable_tools = split_mcp_tools(tools)

        groups = group_tools_by_category(selectable_tools)
        loaded = list(self.state.loaded_tools)
        scope = self.state.active_tool_scope

        menu = render_categories_markdown(
            groups, len(selectable_tools), loaded=loaded, scope=scope
        )
        self.state.set_markdown_content(
            menu
            + "\n"
            + render_loaded_tools_markdown(loaded, tools, scope=scope)
        )
        self.state.show_notification(
            "Type your selection in the command bar (e.g. 1,3,5 or 1-4) and press Enter.",
            duration=6.0,
        )

    def _render_tool_list(self) -> None:
        """Render every available tool, with the loaded ones marked."""
        from components.tui.tool_selection_view import (
            discover_all_tools,
            render_loaded_tools_markdown,
            render_tool_list_markdown,
        )

        try:
            tools = discover_all_tools()
        except Exception as e:
            self.state.set_markdown_content(
                f"# 🧰 Available Tools\n\n**Error:** {e}"
            )
            return

        loaded = list(self.state.loaded_tools)
        scope = self.state.active_tool_scope

        self.state.set_markdown_content(
            render_tool_list_markdown(tools, loaded=loaded, scope=scope)
            + "\n"
            + render_loaded_tools_markdown(loaded, tools, scope=scope)
        )

    def _render_skill_list(self) -> None:
        """Render the skills the agent carries, grouped by their root."""
        from components.config import config
        from components.tui.skills_view import (
            collect_skill_groups,
            render_skills_markdown,
        )

        try:
            groups = collect_skill_groups()
        except Exception as e:
            self.state.set_markdown_content(
                f"# 📜 Skills\n\n**Error:** {e}"
            )
            return

        self.state.set_markdown_content(
            render_skills_markdown(
                groups,
                enabled=bool(config.get("skills.enabled")),
            )
        )

    def _handle_tool_select_command(self, cmd: str) -> None:
        """
        Handle the non-interactive ``\tool-select <spec>`` command.

        Args:
            cmd: The full command string.
        """
        from agent_tool_selection import (
            _extract_category,
            group_tools_by_category,
            parse_tool_selection,
            split_mcp_tools,
        )
        from components.tui.tool_selection_view import discover_all_tools

        parts = cmd.strip().split(maxsplit=1)
        spec = parts[1].strip() if len(parts) > 1 else ""

        if not spec:
            self.state.set_markdown_content(
                "# 🧰 Tool Selection\n\n"
                "**Usage:** `\\tool-select <spec>`  "
                "(e.g. `\\tool-select 1-3,7`)"
            )
            return

        try:
            tools = discover_all_tools()
        except Exception as e:
            self.state.set_markdown_content(
                f"# 🧰 Tool Selection\n\n**Error:** {e}"
            )
            return

        # The MCP servers are not a category of the menu: the operator
        # has already chosen them by writing the file of the servers.
        mcp_tools, selectable_tools = split_mcp_tools(tools)

        groups = group_tools_by_category(selectable_tools)
        category_list = list(groups.keys())

        try:
            indexes = parse_tool_selection(spec, maximum=len(category_list))
        except ValueError as e:
            self.state.set_markdown_content(
                f"# 🧰 Tool Selection\n\n**Error:** {e}"
            )
            return

        selected_categories = {category_list[i - 1] for i in indexes}
        selected_tools = [
            t for t in selectable_tools
            if _extract_category(t.metadata.description) in selected_categories
        ]

        # The tools of the MCP servers are always with the agent.
        selected_tools = selected_tools + mcp_tools

        lines = [
            "# 🧰 Tool Selection Result",
            "",
            f"Selected **{len(selected_categories)}** categories "
            f"({len(selected_tools)} of {len(tools)} tools):",
            "",
        ]
        for cat in selected_categories:
            lines.append(f"- ✓ **{cat}** ({len(groups[cat])} tools)")
        if mcp_tools:
            lines.append(
                f"- ✓ **MCP servers** ({len(mcp_tools)} tools) — always included"
            )

        self.state.set_markdown_content("\n".join(lines))
        self.state.show_notification(
            f"Selected {len(selected_tools)} tools. Restart with --select to apply.",
            duration=5.0,
        )

    # ------------------------------------------------------------------
    # Chat session state
    # ------------------------------------------------------------------

    def _show_session_picker(self, note: str = "") -> None:
        """Put the picker of the sessions into the document pane.

        Args:
            note: A line under the header — what went wrong with the
                answer of the operator, for instance.
        """
        self.state.set_markdown_content(self._render_session_picker(note))

    def _render_session_picker(self, note: str = "") -> str:
        """Render the picker of the sessions.

        The sessions are read from the database, so this is the part of
        the picker that has to run in a thread when the answer of the
        operator is applied in the background.

        Args:
            note: A line under the header — what went wrong with the
                answer of the operator, for instance.

        Returns:
            The Markdown document of the picker.
        """
        from components.tui.chat_history_view import (
            PICKER_CONTEXT_STARTUP,
            render_session_picker_markdown,
        )

        try:
            from chat_manager.startup import get_chat_manager

            manager = get_chat_manager()
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("The chat manager could not be reached: %s", exc)
            manager = None

        # At the startup of the TUI the operator types the number alone -
        # there is no command to repeat.
        context = (
            PICKER_CONTEXT_STARTUP
            if self._awaiting_session
            else PICKER_CONTEXT_COMMAND
        )

        return render_session_picker_markdown(manager, note=note, context=context)

    def _handle_session_selection(self, answer: str) -> None:
        """Take the answer of the operator and apply it in the background.

        The rules are the rules of the classic console: a number picks
        the session at that position, ``new <name>`` creates one, and an
        empty answer keeps the session that is already active.

        The work is done by a background job.  It touches the database
        and the tokenizer, and a session with a long history takes
        seconds: done in the loop that paints the layout, it would
        freeze it — and the digit the operator typed would only appear
        when the freeze was over, as if the answer had come *after* the
        session was loaded.

        Args:
            answer: What the operator typed into the command bar.
        """
        from components.tui.chat_history_view import render_session_loading_markdown

        # A job that is still running owns the picker: a second answer
        # would be applied on top of the first one.
        if self._session_task is not None and not self._session_task.done():
            self.state.show_notification(
                "The session is still being loaded.", duration=3.0
            )
            return

        # The answer leaves the command bar at once and is shown in the
        # document pane: the operator sees that his answer was taken,
        # and the command bar is empty for the next thing he types.
        self.state.input_buffer = ""
        self.state.cursor_pos = 0
        self.state.set_markdown_content(render_session_loading_markdown(answer))

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            # No event loop: the caller is not the TUI (a script, a
            # test).  The work is done here and now, and it is finished
            # when this returns.
            asyncio.run(self._apply_session_selection(answer, wait=True))
            return

        self._session_task = asyncio.create_task(self._apply_session_selection(answer))

    async def _apply_session_selection(
        self,
        answer: str,
        wait: bool = False,
    ) -> None:
        """Apply the answer of the operator to the picker of the sessions.

        The database and the tokenizer do their work in a thread, so the
        layout keeps painting while they are busy.

        Args:
            answer: What the operator typed into the command bar.
            wait: Whether the refresh of the header is awaited instead of
                being left to a background job.  The headless caller
                wants everything finished when it returns.
        """
        from chat_manager.session_selector import apply_session_answer

        try:
            from chat_manager.startup import get_chat_manager

            manager = get_chat_manager()
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("The chat manager could not be reached: %s", exc)
            manager = None

        if manager is None or not manager.is_initialized:
            # There is nothing to choose from - the agent works in the
            # session it has, and the operator is not asked again.
            self._awaiting_session = False
            self.state.set_markdown_content(
                "# 💬 Select a Chat Session\n\n"
                "ChatHistoryManager is not initialized."
            )
            return

        # The database is read in a thread: the event loop keeps
        # painting the layout while the work is done.
        session, message = await asyncio.to_thread(
            apply_session_answer, manager, answer
        )

        if session is None:
            # The answer was not understood - the picker stays, and says
            # what it wants.
            picker = await asyncio.to_thread(self._render_session_picker, message)
            self.state.set_markdown_content(picker)
            self.state.show_notification(
                message or self._session_hint(), duration=8.0
            )
            return

        self._awaiting_session = False

        from components.tui.chat_history_view import render_session_chosen_markdown

        self.state.set_markdown_content(render_session_chosen_markdown(session))
        self.state.show_notification(
            message or f"Working in session '{session.session_name}'.",
            duration=6.0,
        )

        # The header follows the session that was picked: its name and
        # the number of the messages it holds.  Reading the history of a
        # long session takes seconds, so the count is read in the
        # background too - the operator does not wait for it.
        refresh = self._refresh_chat_session_state_async()
        if wait:
            await refresh
        else:
            self._state_refresh_task = asyncio.create_task(refresh)

    @staticmethod
    def _session_hint() -> str:
        """The line that tells the operator what the picker wants."""
        return (
            "Type the number of a session, 'new <name>' to create one, "
            "or press Enter to keep the current one."
        )

    def _refresh_chat_session_state(self) -> None:
        """Refresh the active chat session information in the TUI state."""
        info = self._collect_chat_session_state()
        if info is not None:
            self._apply_chat_session_state(info)

    async def _refresh_chat_session_state_async(self) -> None:
        """Refresh the state of the session - in the background.

        Reading the history of a session and counting its messages takes
        seconds when the session is long, so the work belongs in a
        thread and not in the loop that paints the layout.
        """
        info = await asyncio.to_thread(self._collect_chat_session_state)
        if info is not None:
            self._apply_chat_session_state(info)

    def _collect_chat_session_state(
        self,
    ) -> Optional[tuple[str, str, str, Optional[int]]]:
        """Read the state of the active session - the slow part.

        Returns:
            The name, the type and the id of the active session and the
            number of the messages it holds, or None when there is no
            active session.
        """
        try:
            from chat_manager.startup import get_chat_manager

            manager = get_chat_manager()
            if manager is None or not manager.is_initialized:
                return None

            session = manager.get_active_session()
            if session is None:
                return None

            # The number of the messages the model sees.  The history of
            # the session is read for it, and that is the expensive part
            # of the whole refresh.
            message_count: Optional[int] = None
            try:
                message_count = manager.count_buffered_messages()
            except Exception:
                message_count = None

            return (
                session.session_name,
                session.session_type.value,
                session.session_id,
                message_count,
            )
        except Exception:
            return None

    def _apply_chat_session_state(
        self,
        info: tuple[str, str, str, Optional[int]],
    ) -> None:
        """Put the state of the active session into the TUI state.

        Args:
            info: The name, the type and the id of the active session and
                the number of the messages it holds.
        """
        session_name, session_type, session_id, message_count = info

        self.state.update_chat_session(
            session_name=session_name,
            session_type=session_type,
            session_id=session_id,
        )

        if message_count is not None:
            self.state.memory_msg_count = message_count

    @staticmethod
    def _is_chat_command(cmd: str) -> bool:
        """Whether the command is a command of the chat history.

        Args:
            cmd: The command line the operator typed.

        Returns:
            True when the command belongs to the chat history.
        """
        from chat_manager.commands.handler import is_chat_command

        return is_chat_command(cmd)

    async def _run_chat_command(self, cmd: str) -> None:
        """Run a command of the chat history - in the background.

        The command reads the database and the history of the session,
        and a session with a long history takes seconds to read.  The
        work is done in a thread, so the layout keeps painting.

        Args:
            cmd: The command line the operator typed.
        """
        from components.tui.chat_history_view import handle_chat_command_markdown

        try:
            chat_md = await asyncio.to_thread(handle_chat_command_markdown, cmd)
        except Exception as e:
            chat_md = f"# Chat Command\n\n**Error:** {e}"

        if not chat_md:
            return

        self.state.set_markdown_content(chat_md)

        if cmd.strip().lower() == "\\chat-select":
            # The picker is open: the operator has to be told where the
            # answer goes.  The command bar is the only place he can
            # type it.  The notification comes before the refresh of the
            # header, so it is not waited for.
            self.state.show_notification(
                "Type \\chat-select <number> in the command bar "
                "and press Enter.",
                duration=8.0,
            )

        await self._refresh_chat_session_state_async()

    async def _run_mcp_command(self) -> None:
        """
        Ask the MCP servers for their tools - in the background.

        The handshake of a server is network I/O, and the ``stdio``
        transport spawns the server: done in the loop that paints the
        layout, it would freeze the pane until the slowest server
        answered.  The work is therefore done in a thread.

        A server that does not answer is a paragraph in the document and
        not an exception here: ``mcp_view`` guards each server on its
        own, so the ones that answered are shown in full.
        """
        from components.tui.mcp_view import handle_mcp_command_markdown

        try:
            mcp_md = await asyncio.to_thread(handle_mcp_command_markdown)
        except Exception as e:
            mcp_md = f"# 🔌 MCP Servers\n\n**Error:** {e}"

        self.state.set_markdown_content(mcp_md)

    async def _run_question_command(self, cmd: str) -> None:
        """Ask a predefined HITL question and show the outcome.

        The question is asked through the real HITL path: the answer is
        collected by the command bar, exactly as the answer of an agent
        question is.

        Args:
            cmd: The command line the operator typed.
        """
        if not self.event_consumer:
            self.state.set_markdown_content(
                "# HITL question\n\n**Error:** the event consumer is not "
                "available."
            )
            return

        try:
            report = await run_question_command(
                cmd,
                self.event_consumer,
                hitl_enabled=self.state.hitl_enabled,
            )
        except Exception as e:  # pragma: no cover - defensive
            logger.error("The \\question command failed: %s", e, exc_info=True)
            self.state.set_markdown_content(f"# HITL question\n\n**Error:** {e}")
            return

        if report:
            self.state.set_markdown_content(report)

    async def _run_hitl_command(self, cmd: str) -> None:
        r"""
        Run a HITL runtime-toggle command and show its output.

        Args:
            cmd: The HITL command to execute (e.g. ``\hitl-on``).
        """
        if not self.hitl_toggle:
            return

        try:
            result = await self.hitl_toggle.process_command(cmd)
        except Exception as e:  # pragma: no cover - defensive
            self.state.set_markdown_content(f"# HITL Command\n\n**Error:** {e}")
            return

        if result:
            self.state.set_markdown_content(
                "# HITL Command\n\n```text\n" + result + "\n```"
            )

        self.state.hitl_enabled = self.hitl_toggle.is_enabled

    async def _toggle_hitl_action(self) -> None:
        """Toggle HITL runtime state and notify."""
        if self.hitl_toggle:
            result = await self.hitl_toggle.process_command("\\toggle-hitl")
            self.state.hitl_enabled = self.hitl_toggle.is_enabled
            self.state.show_notification(f"HITL {'Enabled' if self.state.hitl_enabled else 'Disabled'}")

    def _refresh_cache_metrics(self) -> None:
        """Update cache hits from cache system summary."""
        try:
            from agent_cache_system import get_stats_summary
            summary = get_stats_summary()
            total_req = summary.get("total_requests", 0)
            self.state.update_cache_metrics(self.state.cache_hits, total_req)
        except Exception:
            pass

    def _apply_visibility(self) -> None:
        """Hide the panes the operator has hidden.

        A hidden pane leaves the layout, and the space goes to its
        sibling: the whole sidebar to the pane that is left.  The
        sidebar itself leaves the layout when it has no pane left, and
        the document pane takes the whole of the body -- a Rich
        partition whose children are all invisible is drawn as itself,
        and that is an endless recursion.
        """
        apply_pane_visibility(self.layout, self.state.hidden_panes)

    def _update_layout_panes(self) -> None:
        """Render and attach panels to the layout partitions."""
        # The panes the operator has hidden leave the layout, and their
        # space goes to their sibling.
        self._apply_visibility()

        # A question of the agent takes the bar back (#177).  The run is
        # stopped until the question is answered, and the answer is typed
        # in the command bar of the console: the shell is a place the
        # operator may leave at any moment, and the question is the one
        # thing in the console that cannot wait for him to leave it.
        if self.shell_mode.active and self.state.hitl_active:
            self.shell_mode.leave()
            self.state.show_notification(
                "The agent asked a question - the shell was left, and the "
                "question waits in the command bar.",
                duration=8.0,
            )

        # 1. Header
        #
        # The notice of the TUI is in the header, and not in a pane: a
        # notice that lives in a pane is silenced by the pane that
        # hides it.  The header grows by one line while a notice is
        # up.
        notice = self.state.get_notification() or ""
        header_panel = render_header(
            model_name=self.state.model_name,
            memory_count=self.state.memory_msg_count,
            hitl_enabled=self.state.hitl_enabled,
            session_start_time=self.state.session_start_time,
            is_busy=self.state.is_busy,
            notice=notice,
        )
        fit_header(self.layout, self.console, header_panel, bool(notice))
        self.layout["header"].update(header_panel)

        # 2. Markdown View (Main Body Left)
        #
        # The pane is told how many lines it has: the number is the
        # one the layout really uses, and it is the same number the
        # scroll of the pane is clamped to.
        self.state.document_height = pane_content_height(
            self.layout,
            "markdown_pane",
            default=max(10, self.console.height - 10),
        )
        # The pane is told how wide it is: the content is wrapped to
        # the width of the pane, and the pane is two thirds of the body
        # while the sidebar is on the screen -- and the whole of the
        # body when the operator has closed both of its panes.  A pane
        # that grows is a pane whose content is re-wrapped.
        pane_width = document_pane_width(
            self.console.width,
            sidebar_is_visible(self.state.hidden_panes),
        )
        if self.shell_mode.active:
            # The shell's own view takes the place of the document (#177).
            # The document of the console is not edited to make room for
            # it: it is not on the screen, and it is the same document --
            # at the same place, with the same scroll -- when the operator
            # leaves the shell.
            markdown_panel = self.shell_transcript_view.render(
                self.shell_mode.state,
                width=pane_width,
                max_height=self.state.document_height,
                focused=self.state.focus == hotkeys.FOCUS_DOCUMENT,
            )
        else:
            markdown_panel = self.markdown_view.render(
                self.state,
                max_height=self.state.document_height,
                focused=self.state.focus == hotkeys.FOCUS_DOCUMENT,
                width=pane_width,
            )
        self.layout["markdown_pane"].update(markdown_panel)

        # 3. Progress View (Sidebar Top)
        #
        # The pane is told how wide it is: the detail of a tool is
        # split to the width the pane really has, so that the whole
        # command is shown - in as many lines as it needs.
        #
        # The pane is told how tall it is as well: the content that
        # does not fit is reached with the keys of the pane, and the
        # number of lines that fit is the one the layout really uses.
        progress_scroll = self.state.scroll_of(hotkeys.FOCUS_PROGRESS)
        progress_scroll.height = pane_content_height(
            self.layout, "progress_pane"
        )
        progress_panel = self.progress_view.render(
            self.state,
            width=progress_pane_width(self.console.width),
            scroll=progress_scroll,
            focused=self.state.focus == hotkeys.FOCUS_PROGRESS,
        )
        self.layout["progress_pane"].update(progress_panel)

        # 4. Telemetry View (Sidebar Bottom)
        telemetry_scroll = self.state.scroll_of(hotkeys.FOCUS_TELEMETRY)
        telemetry_scroll.height = pane_content_height(
            self.layout, "telemetry_pane"
        )
        telemetry_panel = self.telemetry_view.render(
            self.state,
            width=progress_pane_width(self.console.width),
            scroll=telemetry_scroll,
            focused=self.state.focus == hotkeys.FOCUS_TELEMETRY,
        )
        self.layout["telemetry_pane"].update(telemetry_panel)

        # 5. Process View (Sidebar Bottom)
        #
        # The pane takes the place of the telemetry pane: only one of
        # the two is on the screen, and the state keeps them apart.
        #
        # The pane is not rendered while it is hidden: a pane nobody
        # looks at is not painted on every frame.
        if "process_pane" not in self.state.hidden_panes:
            process_scroll = self.state.scroll_of(hotkeys.FOCUS_PROCESS)
            process_scroll.height = pane_content_height(
                self.layout, "process_pane"
            )
            process_panel = self.process_view.render(
                self.state,
                width=progress_pane_width(self.console.width),
                scroll=process_scroll,
                focused=self.state.focus == hotkeys.FOCUS_PROCESS,
            )
            self.layout["process_pane"].update(process_panel)

        # 6. Footer Input Bar / HITL Modal / The line of the shell
        if self.shell_mode.active:
            # The line of the shell is a view of its own, in the place of
            # the command bar (#177): the bar of the console is not edited
            # to carry a mode, and the request the operator was writing is
            # still in it -- underneath, and untouched.
            shell_width = shell_input_width(self.console.width)
            footer_panel = self.shell_input_view.render(
                self.shell_mode.state,
                width=shell_width,
                running=self.shell_mode.state.running,
                awaiting=self.shell_mode.state.awaiting_answer,
            )
            fit_footer(
                self.layout,
                self.console,
                footer_panel,
                input_lines=visible_line_count(
                    self.shell_mode.state.input_buffer, shell_width
                ),
            )
        else:
            remaining = self.state.get_hitl_time_remaining()
            width = self._input_width()
            footer_panel = render_footer(
                input_buffer=self.state.input_buffer,
                cursor_pos=self.state.cursor_pos,
                hitl_active=self.state.hitl_active,
                hitl_prompt=self.state.hitl_prompt,
                hitl_time_remaining=remaining,
                hitl_default_answer=self.state.hitl_default_answer,
                is_busy=self.state.is_busy,
                hitl_input_type=self.state.hitl_input_type,
                width=width,
            )
            # The HITL panel is taller than the command bar -- it carries
            # the question *and* the line the answer is typed on.  The
            # partition is given the room the panel needs, or the answer is
            # cropped away and the operator types into the void.
            fit_footer(
                self.layout,
                self.console,
                footer_panel,
                self.state.hitl_active,
                input_lines=visible_line_count(self.state.input_buffer, width),
            )
        self.layout["footer"].update(footer_panel)
