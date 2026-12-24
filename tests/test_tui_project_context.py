"""
The path of the active project, which decides where `Ctrl+A` writes.

The defect this file was written for (#159, reported by the operator on
2026-12-23): *"the Ctrl-A saves into ~/.torvalds/artifacts/ even the agent
operates with the project and project path is provided, so it must save
under ${PWD}/.torvalds/artifacts instead, where ${PWD} must be project
absolute path"*.

The cause was not the artifact module -- it placed correctly -- but the
population of ``TuiState.project_path``: the application read it from the
first entry of ``list_projects()``, which **does not carry a path at all**.
The path was therefore always empty, and an empty path means the home
directory of the machine.

The tests below hold the two halves of the fix:

* the path is the root the agent runs in, whatever the registry says;
* a run in a project writes its artifact under that project, and never
  into the home directory.

Run with:
    pytest tests/test_tui_project_context.py -v
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components import artifact  # noqa: E402
from components.tui.project_context import project_context  # noqa: E402
from components.tui.state_bridge import TuiState  # noqa: E402
from components.tui.turns import RunTranscript  # noqa: E402

#: The payload of ``list_projects`` as the tool really returns it: it has
#: no ``path`` key, and that is the whole defect.
REAL_PAYLOAD = {
    "workspace_path": "/a/workspace",
    "count": 2,
    "projects": [
        {
            "name": "agent-torvalds",
            "type": "Python",
            "confidence": 1.0,
            "git_repo": True,
            "has_actions": True,
        },
        {
            "name": "another-project",
            "type": "Go",
            "confidence": 0.9,
            "git_repo": True,
            "has_actions": False,
        },
    ],
}


class TestThePathOfTheProject:
    """The path is the root the agent runs in."""

    def test_the_path_survives_a_registry_with_no_paths(self):
        """The real payload has no path, and the root is still the place."""
        context = project_context(Path("/work/the-project"), REAL_PAYLOAD)

        assert context["project_path"] == "/work/the-project"

    def test_the_path_is_not_taken_from_the_registry(self):
        """The first registered project is not the project the agent is in."""
        payload = {
            "projects": [
                {"name": "first", "type": "Python", "path": "/elsewhere/first"},
            ]
        }

        context = project_context(Path("/work/the-project"), payload)

        assert context["project_path"] == "/work/the-project"

    def test_the_path_survives_a_registry_that_could_not_be_read(self):
        """A lookup that failed must not send the artifact to the home."""
        context = project_context(Path("/work/the-project"), None)

        assert context["project_path"] == "/work/the-project"
        assert context["project_name"] == ""
        assert context["project_type"] == ""
        assert context["registered_projects"] == []

    def test_the_names_come_from_the_first_project(self):
        """The registry names the project it knows first."""
        context = project_context(Path("/work/the-project"), REAL_PAYLOAD)

        assert context["project_name"] == "agent-torvalds"
        assert context["project_type"] == "Python"
        assert context["registered_projects"] == [
            "agent-torvalds",
            "another-project",
        ]

    def test_the_path_is_empty_when_no_root_is_known(self):
        """No root means no project path, and the home directory stands."""
        context = project_context("", REAL_PAYLOAD)

        assert context["project_path"] == ""

    def test_a_payload_that_is_not_a_mapping_is_survived(self):
        """Whatever ``list_projects`` handed back, the path stands."""
        context = project_context(Path("/work/the-project"), ["not", "a", "mapping"])

        assert context["project_path"] == "/work/the-project"


def a_transcript(prompt: str) -> RunTranscript:
    """The record of a run that asked ``prompt``."""
    transcript = RunTranscript()
    transcript.begin(prompt)
    return transcript


class TestTheArtifactFollowsTheProject:
    """The chain from the state to the file on the disk."""

    def test_a_run_in_a_project_writes_under_the_project(self, tmp_path):
        """The regression: the artifact of a run in a project is not in the home.

        Args:
            tmp_path: The directory of the test -- the project and the home.
        """
        root = tmp_path / "the-project"
        root.mkdir()
        home = tmp_path / "the-home"
        home.mkdir()

        state = TuiState()
        state.update_project_context(**project_context(root, REAL_PAYLOAD))

        path = artifact.save_artifact(
            "The answer of the run.",
            a_transcript("install the package"),
            project_path=state.project_path,
            home=home,
        )

        assert root in path.parents
        assert path.parent == root / ".torvalds" / "artifacts"
        assert home not in path.parents

    def test_the_home_directory_is_the_place_of_a_run_on_its_own(self, tmp_path):
        """A run with no project still writes to the home directory.

        Args:
            tmp_path: The directory of the test -- the home.
        """
        home = tmp_path / "the-home"
        home.mkdir()

        state = TuiState()
        state.update_project_context(**project_context("", REAL_PAYLOAD))

        path = artifact.save_artifact(
            "The answer of the run.",
            a_transcript("install the package"),
            project_path=state.project_path,
            home=home,
        )

        assert path.parent == home / ".torvalds" / "artifacts"
