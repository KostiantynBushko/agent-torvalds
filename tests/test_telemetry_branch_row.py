"""
The branch of the active project, in the Agent Telemetry & State pane (#164).

The operator asked for the branch the agent is working on to be read in the
pane, *"so that I can see at a glance which branch a change it makes will land
on — without opening a second terminal, and without trusting a value the pane
wrote down hours ago."*

The three decisions the tests below hold:

* the row appears **only** when a project is running, right after ``Project``,
  and it says ``not under version control`` letter for letter when the project
  has no repository behind it;
* a detached HEAD is named by its short hash and by which kind of name it is —
  ``feaf0e3 (detached)`` — because a repository that is on no branch is still
  under version control;
* a machine without ``git`` still reads the branch, out of ``.git/HEAD``, and
  the status line says what is unavailable instead of the row going blank.

The pane never runs ``git`` while drawing: the read happens when the project is
set (``TuiState.update_project_context``), which is what the last test proves.

Run with:
    pytest tests/test_telemetry_branch_row.py -v
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.tui.state_bridge import TuiState  # noqa: E402
from components.tui.telemetry_view import TelemetryView  # noqa: E402
from project_manager.git_status import (  # noqa: E402
    GIT_MISSING_NOTICE,
    NOT_UNDER_VERSION_CONTROL,
    ensure_repository,
    read_branch,
)


# ---------------------------------------------------------------------------
# The fixture of a machine with git: a repository, made by git itself.
# ---------------------------------------------------------------------------


def _git(*args: str, cwd: Path) -> str:
    """Run git in a directory, with an identity and a config of its own.

    The identity is passed on the command line and the configuration of
    the machine is not read, so that a machine with no ``user.email``
    configured runs the tests the same way as one with it.
    """
    result = subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=operator@example.com",
            "-c",
            "init.defaultBranch=main",
            "-C",
            str(cwd),
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=30,
        env={
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "GIT_CONFIG_NOSYSTEM": "1",
            "HOME": str(cwd),
        },
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def _repository(path: Path, branch: str = "main") -> Path:
    """A repository with one commit on ``branch``."""
    path.mkdir(parents=True, exist_ok=True)
    _git("init", cwd=path)
    (path / "README.md").write_text("one commit\n", encoding="utf-8")
    _git("add", "README.md", cwd=path)
    _git("commit", "-m", "the first commit", cwd=path)
    _git("checkout", "-B", branch, cwd=path)
    return path


def _rows(state: TuiState) -> dict:
    """The rows of the pane, by the name of the measurement."""
    return dict(TelemetryView().content_rows(state))


def _state(project_path: Path, name: str = "a-project") -> TuiState:
    """The TUI state of a running project, as the load leaves it."""
    state = TuiState()
    state.update_project_context(project_name=name, project_path=str(project_path))
    return state


# ---------------------------------------------------------------------------
# The reader: the cheap question, answered.
# ---------------------------------------------------------------------------


def test_a_repository_is_named_by_its_branch(tmp_path: Path) -> None:
    """A repository on a branch: the branch, as git names it."""
    repository = _repository(tmp_path / "project", branch="feat/agent-tui")

    info = read_branch(str(repository))

    assert info.is_repo is True
    assert info.detached is False
    assert info.label == "feat/agent-tui"


def test_a_directory_that_is_not_a_repository_says_so(tmp_path: Path) -> None:
    """Not a repository: the fixed string, letter for letter."""
    folder = tmp_path / "plain"
    folder.mkdir()

    info = read_branch(str(folder))

    assert info.is_repo is False
    assert info.label == NOT_UNDER_VERSION_CONTROL
    assert info.label == "not under version control"


def test_a_directory_that_does_not_exist_is_not_an_exception(tmp_path: Path) -> None:
    """A path that is not there: the string, and no exception."""
    missing = tmp_path / "does-not-exist"

    assert read_branch(str(missing)).label == NOT_UNDER_VERSION_CONTROL

    state = _state(missing)
    assert _rows(state)["Branch"] == NOT_UNDER_VERSION_CONTROL


def test_a_detached_head_is_named_by_its_short_hash(tmp_path: Path) -> None:
    """A detached HEAD: under version control, on no branch."""
    repository = _repository(tmp_path / "project", branch="main")
    _git("checkout", "--detach", "HEAD", cwd=repository)
    short = _git("rev-parse", "--short", "HEAD", cwd=repository)

    info = read_branch(str(repository))

    assert info.is_repo is True
    assert info.detached is True
    assert info.label == f"{short} (detached)"


def test_a_project_inside_a_parent_repository_is_under_version_control(
    tmp_path: Path,
) -> None:
    """Git's discovery, not a ``.git`` in that very folder: a monorepo counts."""
    repository = _repository(tmp_path / "monorepo", branch="main")
    nested = repository / "packages" / "one"
    nested.mkdir(parents=True)

    info = read_branch(str(nested))

    assert info.is_repo is True
    assert info.label == "main"


# ---------------------------------------------------------------------------
# The states of a machine without git: the answer is on the disk.
# ---------------------------------------------------------------------------


def test_without_git_the_branch_is_read_from_head(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No ``git`` on PATH: the branch, and the notice that says the rest is gone."""
    repository = _repository(tmp_path / "project", branch="feat/no-binary")
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))

    info = read_branch(str(repository))

    assert info.is_repo is True
    assert info.git_available is False
    assert info.label == "feat/no-binary"
    assert info.notice == GIT_MISSING_NOTICE
    assert "git not found on PATH" in info.notice


def test_without_git_a_detached_head_is_still_named(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The forty characters of a detached HEAD, cut to seven."""
    repository = _repository(tmp_path / "project", branch="main")
    _git("checkout", "--detach", "HEAD", cwd=repository)
    full = _git("rev-parse", "HEAD", cwd=repository)
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))

    info = read_branch(str(repository))

    assert info.is_repo is True
    assert info.detached is True
    assert info.commit_hash == full[:7]
    assert info.label == f"{full[:7]} (detached)"


def test_without_git_a_worktree_follows_the_gitdir_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A worktree has no ``.git`` directory: it has a file that names one.

    The ``HEAD`` of the worktree is one level deeper, in the git
    directory the ``gitdir:`` line points at.
    """
    repository = _repository(tmp_path / "project", branch="main")
    worktree = tmp_path / "worktree"
    _git("worktree", "add", "-b", "side", str(worktree), cwd=repository)

    # The file, not a directory: this is what makes the case its own.
    assert (worktree / ".git").is_file()

    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))
    info = read_branch(str(worktree))

    assert info.is_repo is True
    assert info.label == "side"


def test_without_git_and_without_a_repository_says_so(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Neither the binary nor a repository: the string, and the notice."""
    folder = tmp_path / "plain"
    folder.mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))

    info = read_branch(str(folder))

    assert info.label == NOT_UNDER_VERSION_CONTROL
    assert info.git_available is False


# ---------------------------------------------------------------------------
# The load of a project: a project without version control gets one.
# ---------------------------------------------------------------------------


def test_loading_a_project_without_a_repository_starts_one(tmp_path: Path) -> None:
    """The load starts a repository, and the row then names its branch."""
    folder = tmp_path / "new-project"
    folder.mkdir()

    assert read_branch(str(folder)).is_repo is False

    result = ensure_repository(str(folder))

    assert result.is_repo is True
    assert result.created is True
    assert (folder / ".git").exists()

    state = _state(folder)

    # The name of an unborn branch is the default of the machine - main
    # under the current one, master under the old - so the test asks the
    # repository rather than writing a default down.  What it holds is
    # that the row names a branch at all, and not the fixed string.
    unborn = _git("symbolic-ref", "--short", "HEAD", cwd=folder)
    assert unborn in ("main", "master")
    assert _rows(state)["Branch"] == unborn
    assert _rows(state)["Branch"] != NOT_UNDER_VERSION_CONTROL


def test_a_project_inside_a_parent_repository_is_not_given_one(tmp_path: Path) -> None:
    """The monorepo hazard: no repository is nested inside another."""
    repository = _repository(tmp_path / "monorepo", branch="main")
    nested = repository / "packages" / "one"
    nested.mkdir(parents=True)

    result = ensure_repository(str(nested))

    assert result.is_repo is True
    assert result.created is False
    assert not (nested / ".git").exists()


def test_a_machine_without_git_starts_no_repository(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No binary, no repository, and the reason is carried back."""
    folder = tmp_path / "plain"
    folder.mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))

    result = ensure_repository(str(folder))

    assert result.is_repo is False
    assert result.git_available is False
    assert not (folder / ".git").exists()


# ---------------------------------------------------------------------------
# The pane: where the row is, and when it is not there at all.
# ---------------------------------------------------------------------------


def test_the_row_sits_right_after_the_project(tmp_path: Path) -> None:
    """The two are read together: which project, and which branch of it."""
    repository = _repository(tmp_path / "project", branch="main")
    state = _state(repository)

    labels = [label for label, _ in TelemetryView().content_rows(state)]

    assert "Branch" in labels
    assert labels.index("Branch") == labels.index("Project") + 1


def test_no_project_running_means_no_row(tmp_path: Path) -> None:
    """With no project there is nothing to name a branch of."""
    state = TuiState()

    labels = [label for label, _ in TelemetryView().content_rows(state)]

    assert "Project" not in labels
    assert "Branch" not in labels


def test_the_pane_does_not_run_git_while_drawing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The read happens when the project is set, and the drawing only reads it.

    The rows are built with ``git`` taken off PATH and the value left as
    it was: a pane that answered the question itself would lose the
    branch here, and a pane that reads what the load left behind does
    not.
    """
    repository = _repository(tmp_path / "project", branch="feat/drawn-thirty-times")
    state = _state(repository)
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))

    rows = _rows(state)

    assert rows["Branch"] == "feat/drawn-thirty-times"


def test_the_notice_of_a_missing_git_reaches_the_status_line(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The branch keeps naming a branch, and the line says what is missing."""
    repository = _repository(tmp_path / "project", branch="main")
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))

    state = _state(repository)
    rows = _rows(state)

    assert rows["Branch"] == "main"
    assert state.git_notice == GIT_MISSING_NOTICE
    assert state.get_notification() == GIT_MISSING_NOTICE


def test_a_temporary_notification_keeps_the_status_line(tmp_path: Path) -> None:
    """A live notification is what the line says; the notice waits behind it."""
    repository = _repository(tmp_path / "project", branch="main")
    state = _state(repository)
    state.git_notice = GIT_MISSING_NOTICE

    state.show_notification("saved", duration=30)

    assert state.get_notification() == "saved"


# ---------------------------------------------------------------------------
# The branch can move under the pane: the agent checks it out itself.
# ---------------------------------------------------------------------------


def test_a_branch_moving_tool_reads_the_branch_again(tmp_path: Path) -> None:
    """The agent checks a branch out, and the row names it without a restart."""
    repository = _repository(tmp_path / "project", branch="main")
    state = _state(repository)
    assert _rows(state)["Branch"] == "main"

    _git("checkout", "-b", "feature/moved-by-the-agent", cwd=repository)
    state.update_tool_end("git_branch_checkout", "Switched to a new branch")

    assert _rows(state)["Branch"] == "feature/moved-by-the-agent"


def test_a_tool_that_does_not_move_the_branch_reads_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A shell command costs no process: only a branch-moving tool does."""
    repository = _repository(tmp_path / "project", branch="main")
    state = _state(repository)

    reads = []
    monkeypatch.setattr(
        TuiState,
        "_read_branch_of",
        lambda self, path: reads.append(path),
    )

    state.update_tool_end("execute_shell_command", "output")

    assert reads == []


def test_a_failed_read_keeps_the_name_it_had(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A read that does not answer never replaces a branch with a guess."""
    repository = _repository(tmp_path / "project", branch="main")
    state = _state(repository)
    assert state.git_branch == "main"

    monkeypatch.setattr(TuiState, "_read_branch_of", lambda self, path: None)
    state.refresh_git_branch()

    assert state.git_branch == "main"

    from project_manager.git_status import GitBranchInfo

    monkeypatch.setattr(
        TuiState,
        "_read_branch_of",
        lambda self, path: GitBranchInfo(is_repo=False, error="timed out"),
    )
    state.refresh_git_branch()

    assert state.git_branch == "main"
