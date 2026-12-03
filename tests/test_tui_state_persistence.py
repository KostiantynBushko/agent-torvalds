"""
The panes of the TUI are remembered between the runs.

The operator asked for it: the *Agent Processes & Cost* pane is opened
with a key, it is read while a long command runs, and the next start
hid it again.  The state of the panes lives in a file of its own — the
configuration file is the operator's — and the file of the project wins
over the global one when it is there.

What the tests hold together:

* **the six states of the panes** — the three states of the bottom of
  the sidebar and the two states of the progress pane — round-trip
  through the state file and back;
* **a value that cannot be used is refused**, with a warning, and the
  default stands: the TUI starts;
* **a key the state does not carry leaves the default alone**;
* **only the key that changed is written** — a value that was inherited
  from the global file is never copied into the file of the project;
* **a TUI without a store remembers nothing**, and writes nothing: the
  tests of the TUI never touch a file of the operator;
* **a file that cannot be written is a warning**, and the TUI goes on.

Run with:
    pytest tests/test_tui_state_persistence.py -v
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.state import State  # noqa: E402
from components.tui.state_bridge import (  # noqa: E402
    KEY_PROGRESS_PANE,
    KEY_SIDEBAR_VIEW,
    SIDEBAR_VIEW_NONE,
    SIDEBAR_VIEW_PROCESS,
    SIDEBAR_VIEW_TELEMETRY,
    TuiState,
)

#: Every state the operator can reach with the three keys.
#:
#: The bottom of the sidebar has three states — the telemetry, the
#: processes, or neither of them — and the progress pane is on the
#: screen or it is not.  Six states in all.
THE_SIX_STATES = (
    frozenset({"process_pane"}),
    frozenset({"telemetry_pane"}),
    frozenset({"telemetry_pane", "process_pane"}),
    frozenset({"process_pane", "progress_pane"}),
    frozenset({"telemetry_pane", "progress_pane"}),
    frozenset({"telemetry_pane", "process_pane", "progress_pane"}),
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def an_app(state: TuiState = None, store: State = None):
    """A TUI application that is not running.

    The panes of the store are applied to the state first, the way the
    orchestrator applies them when the TUI starts: a toggle writes the
    state that is on the screen, and the state on the screen is the one
    that was restored.

    Args:
        state: The state of the TUI.  A new one when it is omitted.
        store: The file that carries the state between the runs.  None
            means the TUI remembers nothing.

    Returns:
        The application.
    """
    from components.tui.tui_app import TuiApp

    tui_state = state or TuiState()
    if store is not None:
        tui_state.restore_panes(store)

    return TuiApp(
        agent=MagicMock(),
        prompt_handler_fn=MagicMock(),
        state=tui_state,
        console=MagicMock(),
        state_store=store,
    )


def a_store(tmp_path: Path, project: bool = False) -> State:
    """A store that reads the files of a temporary directory.

    Args:
        tmp_path: The directory of the test.
        project: Whether the store carries a project.

    Returns:
        The store.
    """
    project_root = tmp_path / "project" if project else None
    if project_root is not None:
        project_root.mkdir(parents=True, exist_ok=True)
    return State(
        path=tmp_path / "state" / "state.json",
        project_root=project_root,
        environ={},
    )


def a_file(path: Path, document) -> Path:
    """Write a document into a file, and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return path


def read_json(path: Path) -> dict:
    """Read a document out of a file."""
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# The states
# ---------------------------------------------------------------------------

class TestTheStates:
    """The state of the panes, and the state file."""

    def test_the_six_states_round_trip(self, tmp_path):
        """Every state the operator can reach comes back as it was."""
        for panes in THE_SIX_STATES:
            state = TuiState()
            state.hidden_panes = set(panes)

            store = a_store(tmp_path)
            store.set(KEY_SIDEBAR_VIEW, state.pane_state()[KEY_SIDEBAR_VIEW])
            store.set(KEY_PROGRESS_PANE, state.pane_state()[KEY_PROGRESS_PANE])

            restored = TuiState()
            restored.restore_panes(store)

            assert restored.hidden_panes == set(panes), panes

    def test_the_state_file_carries_the_names_of_the_operator(self):
        """The file speaks about the panes, and not about the layout."""
        state = TuiState()
        state.hidden_panes = {"telemetry_pane"}

        values = state.pane_state()

        assert values[KEY_SIDEBAR_VIEW] == SIDEBAR_VIEW_PROCESS
        assert values[KEY_PROGRESS_PANE] is True

    def test_the_three_states_of_the_bottom_of_the_sidebar(self):
        """The telemetry, the processes, and neither of them."""
        state = TuiState()

        state.hidden_panes = {"process_pane"}
        assert state.pane_state()[KEY_SIDEBAR_VIEW] == SIDEBAR_VIEW_TELEMETRY

        state.hidden_panes = {"telemetry_pane"}
        assert state.pane_state()[KEY_SIDEBAR_VIEW] == SIDEBAR_VIEW_PROCESS

        state.hidden_panes = {"telemetry_pane", "process_pane"}
        assert state.pane_state()[KEY_SIDEBAR_VIEW] == SIDEBAR_VIEW_NONE

    def test_the_default_is_the_telemetry(self):
        """The pane the operator did not ask for is the one that is
        hidden."""
        state = TuiState()

        assert state.hidden_panes == {"process_pane"}
        assert state.pane_state()[KEY_SIDEBAR_VIEW] == SIDEBAR_VIEW_TELEMETRY


# ---------------------------------------------------------------------------
# The restoration
# ---------------------------------------------------------------------------

class TestTheRestoration:
    """What the state does when the TUI starts."""

    def test_a_key_that_is_not_there_leaves_the_default_alone(self, tmp_path):
        """The state carries one key, and the other one stands."""
        store = a_store(tmp_path)
        store.set(KEY_SIDEBAR_VIEW, SIDEBAR_VIEW_PROCESS)
        store.save()

        state = TuiState()
        state.restore_panes(store)

        assert state.hidden_panes == {"telemetry_pane"}
        # The progress pane is where it was: on the screen.
        assert "progress_pane" not in state.hidden_panes

    def test_a_view_that_cannot_be_used_is_refused(self, tmp_path):
        """The default stands, and the operator is told."""
        store = a_store(tmp_path)
        store.set(KEY_SIDEBAR_VIEW, "the-view-that-is-not-there")
        store.save()

        state = TuiState()
        problems = state.restore_panes(store)

        assert problems
        assert state.hidden_panes == {"process_pane"}

    def test_a_progress_pane_that_cannot_be_used_is_refused(self, tmp_path):
        """It must be true or false."""
        store = a_store(tmp_path)
        store.set(KEY_PROGRESS_PANE, "yes please")
        store.save()

        state = TuiState()
        problems = state.restore_panes(store)

        assert problems
        assert state.hidden_panes == {"process_pane"}

    def test_a_null_leaves_the_default_alone(self, tmp_path):
        """A key that is unset falls back to the default."""
        a_file(
            tmp_path / "state" / "state.json",
            {"ui": {"sidebar_view": None}},
        )

        store = a_store(tmp_path)
        state = TuiState()
        problems = state.restore_panes(store)

        assert not problems
        assert state.hidden_panes == {"process_pane"}


# ---------------------------------------------------------------------------
# The writing
# ---------------------------------------------------------------------------

class TestTheWriting:
    """What the TUI writes when the operator changes a pane."""

    def test_the_toggle_writes_the_file(self, tmp_path):
        """The processes are on the screen, and the file says so."""
        store = a_store(tmp_path)
        app = an_app(store=store)

        app._hotkey_toggle_process()

        written = read_json(tmp_path / "state" / "state.json")
        assert written["ui"]["sidebar_view"] == SIDEBAR_VIEW_PROCESS

    def test_the_progress_pane_is_written_too(self, tmp_path):
        """The three keys of the operator are remembered alike."""
        store = a_store(tmp_path)
        app = an_app(store=store)

        app._hotkey_toggle_progress()

        written = read_json(tmp_path / "state" / "state.json")
        assert written["ui"]["progress_pane"] is False

    def test_only_the_key_that_changed_is_written(self, tmp_path):
        """An inherited value is never copied into the file of the
        project."""
        a_file(
            tmp_path / "state" / "state.json",
            {"ui": {"sidebar_view": SIDEBAR_VIEW_TELEMETRY}},
        )
        a_file(
            tmp_path / "project" / ".torvalds" / "state.json",
            {"ui": {"sidebar_view": SIDEBAR_VIEW_PROCESS}},
        )

        store = a_store(tmp_path, project=True)
        app = an_app(store=store)

        app._hotkey_toggle_progress()

        written = read_json(tmp_path / "project" / ".torvalds" / "state.json")
        assert written["ui"]["progress_pane"] is False
        assert written["ui"]["sidebar_view"] == SIDEBAR_VIEW_PROCESS

    def test_the_project_file_is_written_when_it_is_there(self, tmp_path):
        """The file that wins the override is the file that is written."""
        a_file(
            tmp_path / "project" / ".torvalds" / "state.json",
            {"ui": {"sidebar_view": SIDEBAR_VIEW_PROCESS}},
        )

        store = a_store(tmp_path, project=True)
        app = an_app(store=store)

        app._hotkey_toggle_telemetry()

        written = read_json(tmp_path / "project" / ".torvalds" / "state.json")
        assert written["ui"]["sidebar_view"] == SIDEBAR_VIEW_TELEMETRY
        # The global file was not created.
        assert not (tmp_path / "state" / "state.json").exists()

    def test_the_project_file_is_not_created(self, tmp_path):
        """The file of the project is opt-in: the operator creates it."""
        store = a_store(tmp_path, project=True)
        app = an_app(store=store)

        app._hotkey_toggle_process()

        assert not (tmp_path / "project" / ".torvalds" / "state.json").exists()
        assert (tmp_path / "state" / "state.json").exists()

    def test_a_tui_without_a_store_writes_nothing(self, tmp_path):
        """The tests of the TUI never touch a file of the operator."""
        app = an_app(store=None)

        app._hotkey_toggle_process()

        assert not (tmp_path / "state" / "state.json").exists()

    def test_a_file_that_cannot_be_written_is_a_warning(self, tmp_path):
        """The TUI goes on, and the operator is told."""
        store = a_store(tmp_path)
        store.save = MagicMock(return_value="the file is read-only")
        app = an_app(store=store)

        app._hotkey_toggle_process()

        # The TUI is still alive, and the notice is on the screen.
        assert app.state.get_notification() is not None

    def test_a_write_that_raises_is_a_warning(self, tmp_path):
        """The TUI never dies because a file could not be written."""
        store = a_store(tmp_path)
        store.save = MagicMock(side_effect=OSError("the disk is full"))
        app = an_app(store=store)

        app._hotkey_toggle_process()

        assert app.state.get_notification() is not None


# ---------------------------------------------------------------------------
# The forgetting
# ---------------------------------------------------------------------------

class TestTheForgetting:
    """The command that makes the agent forget."""

    def _run(self, app, command: str) -> str:
        """Type a command in the TUI, and read the document pane."""
        app.state.input_buffer = command
        app._handle_enter_pressed()
        return app.state.markdown_content

    def test_the_command_forgets_a_key(self, tmp_path):
        """The value is gone from the file that carried it."""
        store = a_store(tmp_path)
        store.set(KEY_SIDEBAR_VIEW, SIDEBAR_VIEW_PROCESS)
        store.save()
        app = an_app(store=store)

        content = self._run(app, "\\state forget ui.sidebar_view")

        assert "ui.sidebar_view" in content
        assert "ui" not in read_json(tmp_path / "state" / "state.json")

    def test_the_panes_go_back_to_where_the_project_shipped_them(self, tmp_path):
        """The screen is what the files say, and the next start agrees
        with it."""
        store = a_store(tmp_path)
        store.set(KEY_SIDEBAR_VIEW, SIDEBAR_VIEW_PROCESS)
        store.save()
        app = an_app(store=store)

        # The processes are on the screen, because the file says so.
        assert "process_pane" not in app.state.hidden_panes

        self._run(app, "\\state forget ui.sidebar_view")

        # The telemetry is on the screen again: the default.
        assert app.state.hidden_panes == {"process_pane"}

    def test_every_key_can_be_forgotten(self, tmp_path):
        """The agent starts over."""
        store = a_store(tmp_path)
        store.set(KEY_SIDEBAR_VIEW, SIDEBAR_VIEW_PROCESS)
        store.set(KEY_PROGRESS_PANE, False)
        store.save()
        app = an_app(store=store)

        content = self._run(app, "\\state forget all")

        assert "Every key is forgotten" in content
        assert "ui" not in read_json(tmp_path / "state" / "state.json")
        assert app.state.hidden_panes == {"process_pane"}

    def test_a_forget_without_a_key_asks_what(self, tmp_path):
        """A word that empties the files is not typed by accident."""
        store = a_store(tmp_path)
        store.set(KEY_SIDEBAR_VIEW, SIDEBAR_VIEW_PROCESS)
        store.save()
        app = an_app(store=store)

        content = self._run(app, "\\state forget")

        assert "forget" in content
        # Nothing was forgotten.
        assert "ui" in read_json(tmp_path / "state" / "state.json")

    def test_a_key_that_is_not_remembered_says_so(self, tmp_path):
        """There is nothing to forget."""
        store = a_store(tmp_path)
        app = an_app(store=store)

        content = self._run(app, "\\state forget ui.sidebar_view")

        assert "Nothing was forgotten" in content

    def test_a_tui_without_a_store_says_so(self):
        """The TUI of the tests has no store, and it says so."""
        app = an_app(store=None)

        content = self._run(app, "\\state forget ui.sidebar_view")

        assert "not available" in content

    def test_the_forget_does_not_write_the_panes_back(self, tmp_path):
        """A forgotten key is not a chosen one: the file does not carry
        the panes again."""
        store = a_store(tmp_path)
        store.set(KEY_SIDEBAR_VIEW, SIDEBAR_VIEW_PROCESS)
        store.save()
        app = an_app(store=store)

        self._run(app, "\\state forget ui.sidebar_view")

        # The file does not carry the panes, and the screen is the default.
        assert "ui" not in read_json(tmp_path / "state" / "state.json")
        assert app.state.hidden_panes == {"process_pane"}
