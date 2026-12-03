"""
The state of the agent between the runs — ``~/.local/state/torvalds/state.json``.

The operator asked for the panes of the TUI to be remembered: the
*Agent Processes & Cost* pane is opened with a key, it is read while a
long command runs, and the next start hid it again.  The state of the
last run belongs in a file of its own, and the file of the XDG standard
that is called **state** is the home of it.

What is pinned here:

- the **location** — the XDG directory, ``$XDG_STATE_HOME`` for the
  file that is somewhere else, and the folder of the project;
- the **override** — the file of the project wins, per key, and the
  global file fills the gaps;
- the **write** — it is atomic, it is private, and it carries only the
  keys that changed;
- the **file of the project** — it is written when it is there, and it
  is **never created**;
- the **degradation** — a broken file is a warning and not a failed
  boot, and the file of the operator is left as it is.

Run with:
    pytest tests/test_state.py -v
"""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.state import (  # noqa: E402
    APP_DIR_NAME,
    METADATA_KEYS,
    PROJECT_STATE_RELATIVE,
    SCHEMA_VERSION,
    STATE_FILENAME,
    STATE_HOME_ENV,
    STATE_PATH_ENV,
    Source,
    State,
    default_state_dir,
    default_state_path,
    project_state_path,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def write_json(path: Path, document) -> Path:
    """Write a document into a file, and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return path


def read_json(path: Path) -> dict:
    """Read a document out of a file."""
    return json.loads(path.read_text(encoding="utf-8"))


def a_state(tmp_path: Path, project: bool = False) -> State:
    """A state that reads the files of a temporary directory.

    Args:
        tmp_path: The directory of the test.
        project: Whether the state carries a project.

    Returns:
        The state, reading the global file and the file of the project.
    """
    project_root = tmp_path / "project" if project else None
    if project_root is not None:
        project_root.mkdir(parents=True, exist_ok=True)
    return State(
        path=tmp_path / "state" / STATE_FILENAME,
        project_root=project_root,
        environ={},
    )


def global_file(tmp_path: Path) -> Path:
    """The path of the global file of a state."""
    return tmp_path / "state" / STATE_FILENAME


def project_file(tmp_path: Path) -> Path:
    """The path of the file of the project of a state."""
    return tmp_path / "project" / ".torvalds" / STATE_FILENAME


# ---------------------------------------------------------------------------
# The location
# ---------------------------------------------------------------------------

class TestTheLocation:
    """Where the state file lives."""

    def test_the_state_lives_under_the_xdg_state_directory(self):
        """The default: ``~/.local/state/torvalds/state.json``."""
        expected = Path("~/.local/state").expanduser() / APP_DIR_NAME
        assert default_state_dir({}) == expected
        assert default_state_path({}) == expected / STATE_FILENAME

    def test_the_xdg_state_home_is_honoured(self):
        """The operator names the directory, and it wins."""
        env = {STATE_HOME_ENV: "/opt/state"}
        assert default_state_dir(env) == Path("/opt/state") / APP_DIR_NAME
        assert default_state_path(env) == (
            Path("/opt/state") / APP_DIR_NAME / STATE_FILENAME
        )

    def test_a_relative_xdg_state_home_is_refused(self):
        """A relative path would make the state depend on the directory
        the agent was started in."""
        env = {STATE_HOME_ENV: "state"}
        expected = Path("~/.local/state").expanduser() / APP_DIR_NAME
        assert default_state_dir(env) == expected

    def test_the_environment_variable_names_the_file(self):
        """The file may live somewhere else altogether."""
        env = {STATE_PATH_ENV: "/opt/elsewhere.json"}
        assert default_state_path(env) == Path("/opt/elsewhere.json")

    def test_the_state_of_a_project_lives_beside_its_skills(self):
        """The folder of the agent, under the root of the project."""
        assert project_state_path("/opt/project") == Path(
            "/opt/project/.torvalds/state.json"
        )
        assert PROJECT_STATE_RELATIVE == ".torvalds/state.json"


# ---------------------------------------------------------------------------
# The reading
# ---------------------------------------------------------------------------

class TestTheReading:
    """What the state holds when it is read."""

    def test_a_file_that_is_not_there_is_not_an_error(self, tmp_path):
        """The normal state of a fresh installation."""
        state = a_state(tmp_path)

        assert state.problems == []
        assert state.get("ui.sidebar_view") is None
        assert state.present is False

    def test_the_global_file_is_read(self, tmp_path):
        """The values of the global file are in force."""
        write_json(global_file(tmp_path), {"ui": {"sidebar_view": "process"}})

        state = a_state(tmp_path)

        assert state.get("ui.sidebar_view") == "process"
        assert state.source("ui.sidebar_view") == Source.state_file(
            global_file(tmp_path)
        )

    def test_a_broken_file_is_a_warning_and_not_a_failure(self, tmp_path):
        """The defaults stand, and the operator is told."""
        broken = global_file(tmp_path)
        broken.parent.mkdir(parents=True, exist_ok=True)
        broken.write_text("{ this is not json", encoding="utf-8")

        state = a_state(tmp_path)

        assert state.problems
        assert state.get("ui.sidebar_view") is None

    def test_a_broken_file_is_not_rewritten(self, tmp_path):
        """The file of the operator is left as it is."""
        broken = global_file(tmp_path)
        broken.parent.mkdir(parents=True, exist_ok=True)
        broken.write_text("{ this is not json", encoding="utf-8")

        state = a_state(tmp_path)
        state.set("ui.sidebar_view", "process")
        state.save()

        assert broken.read_text(encoding="utf-8") == "{ this is not json"

    def test_a_file_that_is_not_an_object_is_refused(self, tmp_path):
        """A document that is not an object holds no keys."""
        path = global_file(tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[1, 2, 3]", encoding="utf-8")

        state = a_state(tmp_path)

        assert state.problems
        assert state.get("ui.sidebar_view") is None


# ---------------------------------------------------------------------------
# The override
# ---------------------------------------------------------------------------

class TestTheOverride:
    """The file of the project wins over the global file."""

    def test_the_project_wins_per_key(self, tmp_path):
        """The key the project carries is its own."""
        write_json(
            global_file(tmp_path),
            {"ui": {"sidebar_view": "telemetry", "progress_pane": False}},
        )
        write_json(project_file(tmp_path), {"ui": {"sidebar_view": "process"}})

        state = a_state(tmp_path, project=True)

        assert state.get("ui.sidebar_view") == "process"
        assert state.source("ui.sidebar_view") == Source.project_state_file(
            project_file(tmp_path)
        )

    def test_the_global_fills_the_gaps(self, tmp_path):
        """The key the project does not carry falls back to the global."""
        write_json(
            global_file(tmp_path),
            {"ui": {"sidebar_view": "telemetry", "progress_pane": False}},
        )
        write_json(project_file(tmp_path), {"ui": {"sidebar_view": "process"}})

        state = a_state(tmp_path, project=True)

        assert state.get("ui.progress_pane") is False
        assert state.source("ui.progress_pane") == Source.state_file(
            global_file(tmp_path)
        )

    def test_the_project_file_alone_is_enough(self, tmp_path):
        """The global file may not be there at all."""
        write_json(project_file(tmp_path), {"ui": {"sidebar_view": "process"}})

        state = a_state(tmp_path, project=True)

        assert state.get("ui.sidebar_view") == "process"

    def test_a_null_in_the_project_unsets_the_key(self, tmp_path):
        """``null`` falls back to the default, and not to the global file."""
        write_json(global_file(tmp_path), {"ui": {"sidebar_view": "telemetry"}})
        write_json(project_file(tmp_path), {"ui": {"sidebar_view": None}})

        state = a_state(tmp_path, project=True)

        assert state.get("ui.sidebar_view") is None
        assert state.get("ui.sidebar_view", "the default") == "the default"


# ---------------------------------------------------------------------------
# The writing
# ---------------------------------------------------------------------------

class TestTheWriting:
    """What the agent writes, and where."""

    def test_the_global_file_is_created_on_the_first_write(self, tmp_path):
        """The file of the agent is its own, and it is created."""
        state = a_state(tmp_path)

        state.set("ui.sidebar_view", "process")
        assert state.save() is None

        written = read_json(global_file(tmp_path))
        assert written["ui"]["sidebar_view"] == "process"
        assert written["schema_version"] == SCHEMA_VERSION
        assert written["updated_at"]

    def test_the_file_is_private(self, tmp_path):
        """The state carries the paths of the operator."""
        state = a_state(tmp_path)

        state.set("ui.sidebar_view", "process")
        state.save()

        mode = stat.S_IMODE(global_file(tmp_path).stat().st_mode)
        assert mode == 0o600

    def test_no_half_written_file_is_left_behind(self, tmp_path):
        """The write is atomic: the file is written beside the old one."""
        state = a_state(tmp_path)

        state.set("ui.sidebar_view", "process")
        state.save()

        assert list((tmp_path / "state").glob("*.tmp")) == []

    def test_only_the_keys_that_changed_are_written(self, tmp_path):
        """An inherited value is not copied into the file of the project."""
        write_json(
            global_file(tmp_path),
            {"ui": {"sidebar_view": "telemetry", "progress_pane": False}},
        )
        write_json(project_file(tmp_path), {"ui": {"sidebar_view": "process"}})

        state = a_state(tmp_path, project=True)
        state.set("ui.progress_pane", True)
        state.save()

        written = read_json(project_file(tmp_path))
        assert written["ui"]["progress_pane"] is True
        # The value the project inherited was not copied into it.
        assert written["ui"].get("sidebar_view", "process") == "process"

    def test_the_global_file_is_not_touched_when_the_project_wins(
        self, tmp_path
    ):
        """The file that loses the override is left as it is."""
        write_json(
            global_file(tmp_path), {"ui": {"sidebar_view": "telemetry"}}
        )
        write_json(project_file(tmp_path), {"ui": {"sidebar_view": "process"}})

        state = a_state(tmp_path, project=True)
        state.set("ui.sidebar_view", "none")
        state.save()

        assert read_json(global_file(tmp_path))["ui"]["sidebar_view"] == "telemetry"

    def test_the_keys_of_somebody_else_survive_a_write(self, tmp_path):
        """The file is read again before it is written."""
        write_json(global_file(tmp_path), {"somebody": {"else": "keeps it"}})

        state = a_state(tmp_path)
        state.set("ui.sidebar_view", "process")
        state.save()

        written = read_json(global_file(tmp_path))
        assert written["somebody"]["else"] == "keeps it"
        assert written["ui"]["sidebar_view"] == "process"

    def test_the_project_file_is_written_when_it_is_there(self, tmp_path):
        """The file that wins the override is the file that is written."""
        write_json(global_file(tmp_path), {"ui": {"sidebar_view": "telemetry"}})
        write_json(project_file(tmp_path), {"ui": {"sidebar_view": "process"}})

        state = a_state(tmp_path, project=True)
        state.set("ui.sidebar_view", "none")
        state.save()

        assert read_json(project_file(tmp_path))["ui"]["sidebar_view"] == "none"

    def test_the_project_file_is_not_created(self, tmp_path):
        """The file of the project is opt-in: the operator creates it."""
        state = a_state(tmp_path, project=True)

        state.set("ui.sidebar_view", "process")
        state.save()

        assert not project_file(tmp_path).exists()
        # The global file carries the state instead.
        assert read_json(global_file(tmp_path))["ui"]["sidebar_view"] == "process"

    def test_a_broken_project_file_is_not_overwritten(self, tmp_path):
        """The file of the operator is left as it is."""
        broken = project_file(tmp_path)
        broken.parent.mkdir(parents=True, exist_ok=True)
        broken.write_text("{ not json", encoding="utf-8")

        state = a_state(tmp_path, project=True)
        state.set("ui.sidebar_view", "process")
        state.save()

        assert broken.read_text(encoding="utf-8") == "{ not json"
        # The state went to the global file instead.
        assert read_json(global_file(tmp_path))["ui"]["sidebar_view"] == "process"

    def test_a_write_that_cannot_happen_is_a_problem(self, tmp_path):
        """The agent boots, and the operator is told."""
        blocker = tmp_path / "blocker"
        blocker.write_text("not a directory", encoding="utf-8")

        state = State(path=blocker / "state.json", environ={})

        state.set("ui.sidebar_view", "process")
        problem = state.save()

        assert problem is not None
        assert state.problems

    def test_nothing_to_write_is_not_a_problem(self, tmp_path):
        """A state that did not change is not written."""
        state = a_state(tmp_path)

        assert state.save() is None
        assert not global_file(tmp_path).exists()


# ---------------------------------------------------------------------------
# The values
# ---------------------------------------------------------------------------

class TestTheValues:
    """What the state says about itself."""

    def test_every_value_carries_its_source(self, tmp_path):
        """Four layers without a source is a debugging nightmare."""
        write_json(global_file(tmp_path), {"ui": {"sidebar_view": "telemetry"}})
        write_json(project_file(tmp_path), {"ui": {"progress_pane": True}})

        state = a_state(tmp_path, project=True)
        rows = {row.key: row for row in state.effective()}

        assert rows["ui.sidebar_view"].source.startswith("state file")
        assert rows["ui.progress_pane"].source.startswith("project state file")

    def test_the_metadata_is_not_a_value(self, tmp_path):
        """The version of the file and the moment it was written are not
        values of the state."""
        write_json(
            global_file(tmp_path),
            {"schema_version": 1, "updated_at": "2026-01-01T00:00:00Z"},
        )

        state = a_state(tmp_path)
        keys = [row.key for row in state.effective()]

        for key in METADATA_KEYS:
            assert key not in keys

    def test_the_changed_keys_are_known(self, tmp_path):
        """The caller can see what is waiting to be written."""
        state = a_state(tmp_path)

        state.set("ui.sidebar_view", "process")

        assert state.dirty == {"ui.sidebar_view": "process"}
