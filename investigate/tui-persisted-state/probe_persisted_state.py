#!/usr/bin/env python3
"""
The probe of the state that is remembered.

It drives the **real** application -- the real ``TuiApp``, the real
hot-keys, the real store -- through a session, and then through the
next start, and it shows what the operator would see and what the files
carry.

What it shows:

  * a session that hides the processes of the agent, and the file that
    carries the choice;
  * the next start, where the panes are the ones the operator left;
  * a project that asks for its own way, and the file of the project
    winning over the global one;
  * the six states of the panes, and the round-trip of each of them
    through the file and back;
  * a value the file carries and the panes cannot use: the default
    stands, and the operator is told.

Everything it writes stays in a temporary directory of its own: the
files of the operator are never touched.

Run with:
    python investigate/tui-persisted-state/probe_persisted_state.py
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from components.state import State  # noqa: E402
from components.tui.state_bridge import (  # noqa: E402
    KEY_PROGRESS_PANE,
    KEY_SIDEBAR_VIEW,
    TuiState,
)
from components.tui.tui_app import TuiApp  # noqa: E402

#: The section of the file that carries the panes.
#:
#: The file is nested -- ``{"ui": {"sidebar_view": "process"}}`` -- and
#: the store reads it into the dotted keys the code speaks in.
THE_SECTION = "ui"

#: The keys of the section, without the prefix.
KEY_VIEW = "sidebar_view"
KEY_PROGRESS = "progress_pane"

THE_SIX_STATES = (
    frozenset({"process_pane"}),
    frozenset({"telemetry_pane"}),
    frozenset({"telemetry_pane", "process_pane"}),
    frozenset({"process_pane", "progress_pane"}),
    frozenset({"telemetry_pane", "progress_pane"}),
    frozenset({"telemetry_pane", "process_pane", "progress_pane"}),
)


def a_session(store: State, state: TuiState = None) -> TuiApp:
    """The application of a session, with the panes of the store applied.

    This is what the orchestrator does when the TUI starts: the store is
    built, the panes are restored, and the application is handed the
    store so that a change is written.
    """
    tui_state = state or TuiState()
    for problem in tui_state.restore_panes(store):
        store.problems.append(problem)

    return TuiApp(
        agent=MagicMock(),
        prompt_handler_fn=MagicMock(),
        state=tui_state,
        console=MagicMock(),
        state_store=store,
    )


def the_state_of_the_file(path: Path) -> str:
    """The state the file carries, in one line."""
    if not path.exists():
        return "the file is not there"
    document = json.loads(path.read_text(encoding="utf-8"))
    return json.dumps(document.get(THE_SECTION, {}), sort_keys=True)


def the_view(state: TuiState) -> str:
    """The view of the bottom of the sidebar that is on the screen."""
    values = state.pane_state()
    view = values[KEY_SIDEBAR_VIEW]
    progress = (
        "the progress pane is on"
        if values[KEY_PROGRESS_PANE]
        else "the progress pane is hidden"
    )
    return f"{view} ({progress})"


def the_first_session(work: Path) -> None:
    """A session where the operator hides the processes of the agent."""
    print("=" * 72)
    print("THE FIRST SESSION")
    print("=" * 72)

    store = State(
        path=work / "state" / "state.json",
        project_root=work / "project",
        environ={},
    )
    app = a_session(store)

    print(f"  the session opens with      : {the_view(app.state)}")

    app._hotkey_toggle_process()
    print(f"  after Ctrl+R                : {the_view(app.state)}")
    print(
        "  the global file carries     : "
        f"{the_state_of_the_file(work / 'state' / 'state.json')}"
    )

    app._hotkey_toggle_progress()
    print(f"  after the progress pane     : {the_view(app.state)}")
    print(
        "  the global file carries     : "
        f"{the_state_of_the_file(work / 'state' / 'state.json')}"
    )
    print()


def the_second_session(work: Path) -> None:
    """The next start: the panes are the ones the operator left."""
    print("=" * 72)
    print("THE NEXT START")
    print("=" * 72)

    store = State(
        path=work / "state" / "state.json",
        project_root=work / "project",
        environ={},
    )
    app = a_session(store)

    print(f"  the session opens with      : {the_view(app.state)}")
    print(
        "  the processes are on screen  : "
        f"{'process_pane' not in app.state.hidden_panes}"
    )
    print()


def the_project_of_its_own(work: Path) -> None:
    """A project that asks for its own way."""
    print("=" * 72)
    print("A PROJECT OF ITS OWN")
    print("=" * 72)

    project = work / "project" / ".torvalds"
    project.mkdir(parents=True, exist_ok=True)
    (project / "state.json").write_text(
        json.dumps({THE_SECTION: {KEY_VIEW: "telemetry"}}, indent=2),
        encoding="utf-8",
    )

    store = State(
        path=work / "state" / "state.json",
        project_root=work / "project",
        environ={},
    )
    app = a_session(store)

    print("  the project asks for        : telemetry")
    print(f"  the session opens with      : {the_view(app.state)}")
    print(
        "  the global file says        : "
        f"{the_state_of_the_file(work / 'state' / 'state.json')}"
    )

    app._hotkey_toggle_progress()
    print(f"  after the progress pane     : {the_view(app.state)}")
    print(
        "  the project file carries    : "
        f"{the_state_of_the_file(project / 'state.json')}"
    )
    print(
        "  the global file carries     : "
        f"{the_state_of_the_file(work / 'state' / 'state.json')}"
    )
    print("  the inherited value was not copied into the file of the project")
    print()


def the_six_states(work: Path) -> None:
    """Every state the operator can reach, through the file and back."""
    print("=" * 72)
    print("THE SIX STATES")
    print("=" * 72)

    for panes in THE_SIX_STATES:
        state = TuiState()
        state.hidden_panes = set(panes)

        store = State(
            path=work / "six" / "state.json",
            project_root=None,
            environ={},
        )
        for key, value in state.pane_state().items():
            store.set(key, value)
        store.save()

        restored = TuiState()
        restored.restore_panes(store)

        same = (
            "the same"
            if restored.hidden_panes == set(panes)
            else "DIFFERENT"
        )
        print(f"  {sorted(panes)}")
        print(
            "    the file carries           : "
            f"{the_state_of_the_file(work / 'six' / 'state.json')}"
        )
        print(f"    and back it is             : {sorted(restored.hidden_panes)} -- {same}")
    print()


def a_value_that_cannot_be_used(work: Path) -> None:
    """The file carries a view that does not exist."""
    print("=" * 72)
    print("A VALUE THAT CANNOT BE USED")
    print("=" * 72)

    path = work / "broken" / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({THE_SECTION: {KEY_VIEW: "the-view-that-is-not-there"}}),
        encoding="utf-8",
    )

    store = State(path=path, project_root=None, environ={})
    state = TuiState()
    problems = state.restore_panes(store)

    print(f"  the file carries            : {the_state_of_the_file(path)}")
    print(f"  the session opens with      : {the_view(state)}")
    print(f"  the operator is told        : {problems}")
    print()


def the_command(work: Path) -> None:
    """The ``\\state`` command, in the document pane of the real TUI."""
    print("=" * 72)
    print("THE COMMAND")
    print("=" * 72)

    store = State(
        path=work / "state" / "state.json",
        project_root=work / "project",
        environ={},
    )
    app = a_session(store)
    app._hotkey_toggle_process()

    app.state.input_buffer = "\\state"
    app._handle_enter_pressed()
    print(app.state.markdown_content)
    print()


def main() -> int:
    """Run the probe."""
    work = Path(tempfile.mkdtemp(prefix="probe-persisted-state-"))
    try:
        print()
        print("The probe of the state that is remembered.")
        print(f"Everything it writes stays in {work}.")
        print()

        the_first_session(work)
        the_second_session(work)
        the_project_of_its_own(work)
        the_six_states(work)
        a_value_that_cannot_be_used(work)
        the_command(work)

        print("=" * 72)
        print("The end of the probe.")
        print("=" * 72)
        print()
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
