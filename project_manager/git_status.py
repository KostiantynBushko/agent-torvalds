"""
Git Status Module - Check uncommitted and modified files in a project.

Provides git status checking capabilities for inspecting the current state
of a project's working tree, including modified, staged, and untracked files.

Category: Project Management
"""

import logging
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class GitFileStatus:
    """Status of a single file in the git working tree."""

    path: str
    status: str  # e.g., 'M', 'A', 'D', '??', 'M ', ' M', etc.
    staged: bool
    modified: bool
    untracked: bool
    deleted: bool
    renamed: bool = False

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "path": self.path,
            "status": self.status,
            "staged": self.staged,
            "modified": self.modified,
            "untracked": self.untracked,
            "deleted": self.deleted,
            "renamed": self.renamed,
        }


@dataclass
class GitStatusResult:
    """Result of a git status check."""

    path: str
    is_git_repo: bool
    branch: str
    commit_hash: str
    files: List[GitFileStatus] = field(default_factory=list)
    has_uncommitted: bool = False
    has_staged: bool = False
    has_untracked: bool = False
    has_modified: bool = False
    error: Optional[str] = None

    @property
    def uncommitted_count(self) -> int:
        """Count of uncommitted (modified + staged + untracked) files."""
        return len(self.files)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "path": self.path,
            "is_git_repo": self.is_git_repo,
            "branch": self.branch,
            "commit_hash": self.commit_hash,
            "has_uncommitted": self.has_uncommitted,
            "has_staged": self.has_staged,
            "has_untracked": self.has_untracked,
            "has_modified": self.has_modified,
            "uncommitted_count": self.uncommitted_count,
            "files": [f.to_dict() for f in self.files],
            "error": self.error,
        }


#: The words the pane shows when a project has no version control behind it.
NOT_UNDER_VERSION_CONTROL = "not under version control"

#: The notice the status line carries when ``git`` is not on the machine.
#:
#: It is said out loud because every other thing the agent does with
#: version control needs the binary: ``git init``, ``git status`` and
#: every commit. The branch, and only the branch, is still read - from
#: ``.git/HEAD`` - so the readout keeps naming one.
GIT_MISSING_NOTICE = (
    "git not found on PATH: the branch is read from .git; "
    "initialising, status and commits are unavailable"
)


@dataclass
class GitBranchInfo:
    """Is the directory a repository, and which branch it is on.

    The answer of :meth:`GitStatusChecker.read_branch`: the cheap
    question the telemetry pane asks, and nothing else.  It is not a
    :class:`GitStatusResult` - that one walks every file of the working
    tree to build its list, which is far too heavy to ask again for an
    answer that changes a handful of times in a session.

    Attributes:
        is_repo: Whether git's own discovery finds a repository at the
            path or in one of its parents.
        branch: The branch, when the repository is on one.
        detached: Whether HEAD is detached - a repository that is under
            version control and on no branch.
        commit_hash: The short hash of the detached HEAD.
        git_available: Whether the ``git`` binary could be run.  False
            means the answer was read from ``.git/HEAD``, and the status
            line has to say so.
        error: What went wrong, when something did.
    """

    is_repo: bool = False
    branch: str = ""
    detached: bool = False
    commit_hash: str = ""
    git_available: bool = True
    error: Optional[str] = None

    @property
    def label(self) -> str:
        """The value of the branch row.

        A repository says its branch; a detached HEAD says the short
        hash and which kind of name it is, the way the project row says
        which kind of project it is - ``feaf0e3 (detached)``.  A
        directory that is not under version control says so, letter for
        letter, and so does a reader that could not answer: a cell that
        guesses is worse than a cell that says it does not know.
        """
        if not self.is_repo:
            return NOT_UNDER_VERSION_CONTROL
        if self.detached:
            if not self.commit_hash:
                return NOT_UNDER_VERSION_CONTROL
            return f"{self.commit_hash} (detached)"
        return self.branch or NOT_UNDER_VERSION_CONTROL

    @property
    def notice(self) -> str:
        """What the status line has to say about this answer, or ``""``.

        Only one thing is said today: that ``git`` is not on the
        machine, so the branch was read from ``.git/HEAD`` and the
        rest of version control - initialising, status, commits - is
        unavailable.
        """
        return "" if self.git_available else GIT_MISSING_NOTICE


class GitStatusChecker:
    """
    Checks git status of a project directory.

    Provides detailed information about uncommitted changes, staged files,
    untracked files, and the overall git state of a project.

    Args:
        default_timeout: Default timeout in seconds for git commands (default: 10)
    """

    def __init__(self, default_timeout: int = 10):
        self.default_timeout = default_timeout

    def check_status(
        self,
        path: str,
        include_untracked: bool = True,
        timeout: Optional[int] = None,
    ) -> GitStatusResult:
        """
        Check git status of a directory.

        Args:
            path: Directory path to check
            include_untracked: Whether to include untracked files (default: True)
            timeout: Timeout in seconds for git commands

        Returns:
            GitStatusResult with detailed status information
        """
        effective_timeout = timeout or self.default_timeout
        project_path = Path(path).resolve()

        if not project_path.is_dir():
            return GitStatusResult(
                path=str(project_path),
                is_git_repo=False,
                branch="",
                commit_hash="",
                error=f"Path is not a directory: {project_path}",
            )

        try:
            # Check if it's a git repo
            is_repo = self._is_git_repo(str(project_path), effective_timeout)

            if not is_repo:
                return GitStatusResult(
                    path=str(project_path),
                    is_git_repo=False,
                    branch="",
                    commit_hash="",
                )

            # Get branch name
            branch = self._get_branch(str(project_path), effective_timeout)

            # Get commit hash
            commit_hash = self._get_commit_hash(str(project_path), effective_timeout)

            # Get file statuses
            files = self._get_file_statuses(
                str(project_path),
                include_untracked=include_untracked,
                timeout=effective_timeout,
            )

            # Determine overall status flags
            has_staged = any(f.staged for f in files)
            has_modified = any(f.modified for f in files)
            has_untracked = any(f.untracked for f in files)
            has_uncommitted = has_staged or has_modified or has_untracked

            return GitStatusResult(
                path=str(project_path),
                is_git_repo=True,
                branch=branch,
                commit_hash=commit_hash,
                files=files,
                has_uncommitted=has_uncommitted,
                has_staged=has_staged,
                has_untracked=has_untracked,
                has_modified=has_modified,
            )

        except Exception as e:
            logger.error(f"Git status check failed for {project_path}: {e}")
            return GitStatusResult(
                path=str(project_path),
                is_git_repo=True,
                branch="",
                commit_hash="",
                error=str(e),
            )

    def _run_git_command(
        self,
        path: str,
        args: List[str],
        timeout: int,
    ) -> subprocess.CompletedProcess:
        """Run a git command with timeout."""
        return subprocess.run(
            ["git", "-C", path] + args,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def _is_git_repo(self, path: str, timeout: int) -> bool:
        """Check if path is inside a git repository."""
        try:
            result = self._run_git_command(
                path,
                ["rev-parse", "--is-inside-work-tree"],
                timeout,
            )
            return result.returncode == 0 and result.stdout.strip() == "true"
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return False

    def _get_branch(self, path: str, timeout: int) -> str:
        """Get current branch name."""
        try:
            result = self._run_git_command(
                path,
                ["branch", "--show-current"],
                timeout,
            )
            return result.stdout.strip() if result.returncode == 0 else ""
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return ""

    def _get_commit_hash(self, path: str, timeout: int) -> str:
        """Get current commit hash (short)."""
        try:
            result = self._run_git_command(
                path,
                ["rev-parse", "--short", "HEAD"],
                timeout,
            )
            return result.stdout.strip() if result.returncode == 0 else ""
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return ""

    def read_branch(self, path: str, timeout: Optional[int] = None) -> GitBranchInfo:
        """Answer whether the path is a repository, and its branch.

        This is the branch half of :meth:`check_status`, and nothing
        else: it runs ``rev-parse --is-inside-work-tree`` and then
        ``branch --show-current``, and it does **not** walk the working
        tree.  The pane that asks it rebuilds its rows on every frame,
        and the file list of a large project is not a thing to build
        thirty times a second.

        A ``branch --show-current`` that succeeds and prints nothing is
        a detached HEAD - the one state where the command answers with
        silence - so the short hash is read, and read only then.  If
        that read fails too, the cell does not carry a guess.

        Args:
            path: The directory to ask about.  The answer covers the
                repository the directory sits in, not only the directory
                itself: a project inside a parent repository is under
                version control.
            timeout: Seconds a single ``git`` call may take.  ``None``
                means the ``default_timeout`` of the checker.

        Returns:
            :class:`GitBranchInfo`.  When ``git`` is not on PATH the
            answer is read from ``.git/HEAD`` instead, and
            ``git_available`` is False so the status line can say so.
        """
        effective_timeout = timeout or self.default_timeout
        project_path = Path(path).resolve()

        if not project_path.is_dir():
            return GitBranchInfo(is_repo=False)

        try:
            result = self._run_git_command(
                str(project_path),
                ["rev-parse", "--is-inside-work-tree"],
                effective_timeout,
            )
        except FileNotFoundError:
            # ``git`` is not installed on this machine.  The branch is
            # still written down - in ``.git/HEAD`` - so the row keeps
            # naming one, and the notice says what is unavailable.
            return self._read_branch_from_disk(project_path, git_available=False)
        except (subprocess.TimeoutExpired, OSError) as error:
            logger.warning(f"git rev-parse failed for {project_path}: {error}")
            return GitBranchInfo(is_repo=False, error=str(error))

        if result.returncode != 0 or result.stdout.strip() != "true":
            return GitBranchInfo(is_repo=False)

        branch = self._get_branch(str(project_path), effective_timeout)
        if branch:
            return GitBranchInfo(is_repo=True, branch=branch)

        commit_hash = self._get_commit_hash(str(project_path), effective_timeout)
        return GitBranchInfo(is_repo=True, detached=True, commit_hash=commit_hash)

    def _read_branch_from_disk(
        self,
        path: Path,
        git_available: bool,
    ) -> GitBranchInfo:
        """Read the branch out of ``.git/HEAD``, without running ``git``.

        The fallback of :meth:`read_branch` for a machine without the
        binary.  ``HEAD`` holds either ``ref: refs/heads/<branch>`` - a
        branch, born or not - or the forty characters of a commit, which
        is a detached HEAD.

        Args:
            path: The directory the answer is wanted for.
            git_available: What to report about the binary, so that the
                notice on the status line is not lost on the way here.

        Returns:
            :class:`GitBranchInfo`, with ``is_repo`` False when no
            ``.git`` is found on the way up.
        """
        head = self._find_head(path)
        if head is None:
            return GitBranchInfo(is_repo=False, git_available=git_available)

        try:
            text = head.read_text(encoding="utf-8", errors="replace").strip()
        except OSError as error:
            logger.warning(f"Failed to read {head}: {error}")
            return GitBranchInfo(
                is_repo=True,
                git_available=git_available,
                error=str(error),
            )

        prefix = "ref: refs/heads/"
        if text.startswith(prefix):
            branch = text[len(prefix):].strip()
            if branch:
                return GitBranchInfo(
                    is_repo=True,
                    branch=branch,
                    git_available=git_available,
                )

        if self._is_commit_hash(text):
            return GitBranchInfo(
                is_repo=True,
                detached=True,
                commit_hash=text[:7],
                git_available=git_available,
            )

        return GitBranchInfo(is_repo=True, git_available=git_available)

    @staticmethod
    def _find_head(path: Path) -> Optional[Path]:
        """The ``HEAD`` of the repository the path belongs to, or ``None``.

        The search is git's own discovery: the directory, then its
        parents, up to the filesystem boundary.  A project inside a
        parent repository is therefore found, and no repository is
        created inside it.

        A worktree has no ``.git`` directory: it has a **file** that
        names one - ``gitdir: <path>`` - and the ``HEAD`` of the
        worktree is one directory deeper, in the git directory the file
        points at.
        """
        current = path
        while True:
            dot_git = current / ".git"

            if dot_git.is_dir():
                return dot_git / "HEAD"

            if dot_git.is_file():
                try:
                    line = dot_git.read_text(
                        encoding="utf-8",
                        errors="replace",
                    ).strip()
                except OSError:
                    return None
                if not line.startswith("gitdir:"):
                    return None
                target = line[len("gitdir:"):].strip()
                git_dir = Path(target)
                if not git_dir.is_absolute():
                    git_dir = current / git_dir
                return git_dir / "HEAD"

            if current.parent == current:
                return None
            current = current.parent

    @staticmethod
    def _is_commit_hash(text: str) -> bool:
        """Whether the text is the full name of a commit: forty lowercase hex."""
        return len(text) == 40 and all(
            character in "0123456789abcdef" for character in text
        )

    def _get_file_statuses(
        self,
        path: str,
        include_untracked: bool = True,
        timeout: int = 10,
    ) -> List[GitFileStatus]:
        """
        Get detailed file statuses from git status.

        Uses 'git status --porcelain' for machine-readable output.
        """
        files: List[GitFileStatus] = []

        try:
            # Build porcelain command
            args = ["status", "--porcelain"]
            if not include_untracked:
                args.append("--untracked-files=no")

            result = self._run_git_command(path, args, timeout)

            if result.returncode != 0:
                logger.warning(f"git status failed: {result.stderr}")
                return files

            for line in result.stdout.strip().split("\n"):
                if not line.strip():
                    continue

                file_status = self._parse_porcelain_line(line)
                if file_status:
                    files.append(file_status)

        except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
            logger.warning(f"Failed to get file statuses: {e}")

        return files

    @staticmethod
    def _parse_porcelain_line(line: str) -> Optional[GitFileStatus]:
        """
        Parse a single line from 'git status --porcelain' output.

        The porcelain format uses a 2-character status code:
        - First character: staged area (index)
        - Second character: working tree
        - Common codes: M (modified), A (added), D (deleted), ?? (untracked), R (renamed)
        """
        if len(line) < 3:
            return None

        # Status codes are first 2-3 characters, followed by space, then path
        status_part = line[:3].rstrip()
        path_part = line[3:].strip() if len(line) > 3 else line[2:].strip()

        # Handle rename format: "R100\told_path -> new_path"
        if "\t" in path_part and status_part[0] in ("R", "T"):
            path_part = path_part.split("\t")[-1].strip()

        staged_char = status_part[0] if len(status_part) >= 1 else " "
        working_char = status_part[1] if len(status_part) >= 2 else " "

        # Determine flags
        is_staged = staged_char not in (" ", "?")
        is_modified = (staged_char == "M" or working_char == "M")
        is_untracked = (staged_char == "?" or working_char == "?")
        is_deleted = (staged_char == "D" or working_char == "D")
        is_renamed = (staged_char == "R" or working_char == "R")

        return GitFileStatus(
            path=path_part,
            status=status_part,
            staged=is_staged,
            modified=is_modified,
            untracked=is_untracked,
            deleted=is_deleted,
            renamed=is_renamed,
        )

    def get_summary(self, path: str, include_untracked: bool = True) -> Dict[str, Any]:
        """
        Get a summary of git status without detailed file list.

        Args:
            path: Directory path to check
            include_untracked: Whether to include untracked files

        Returns:
            Dictionary with summary information
        """
        result = self.check_status(path, include_untracked=include_untracked)

        return {
            "path": result.path,
            "is_git_repo": result.is_git_repo,
            "branch": result.branch,
            "commit_hash": result.commit_hash,
            "has_uncommitted": result.has_uncommitted,
            "has_staged": result.has_staged,
            "has_untracked": result.has_untracked,
            "has_modified": result.has_modified,
            "uncommitted_count": result.uncommitted_count,
            "error": result.error,
        }


def read_branch(path: str, timeout: int = 10) -> GitBranchInfo:
    """The branch of a path, and whether it is under version control.

    A module-level door onto :meth:`GitStatusChecker.read_branch` for
    the callers that hold a path and nothing else - the TUI state, and
    the test that asks it.

    Args:
        path: The directory to ask about.
        timeout: Seconds a single ``git`` call may take.

    Returns:
        :class:`GitBranchInfo`.
    """
    return GitStatusChecker(default_timeout=timeout).read_branch(
        path,
        timeout=timeout,
    )


@dataclass
class RepoInitResult:
    """The answer of :func:`ensure_repository`.

    Attributes:
        is_repo: Whether the path is under version control now.
        created: Whether a repository was made by this call.
        git_available: Whether the ``git`` binary could be run.
        error: What went wrong, when something did.
    """

    is_repo: bool
    created: bool = False
    git_available: bool = True
    error: Optional[str] = None


def ensure_repository(path: str, timeout: int = 10) -> RepoInitResult:
    """Start a repository in a project that has none (#164).

    The row of the pane says ``not under version control`` for a
    project that has no version control behind it, and the agent makes
    that state rare: at the **load of a project** - where the operator
    asked for the project - a folder that is not under version control
    gets one, and the row then has a branch to name.

    The call belongs to the load and never to the pane: a readout that
    can create a repository is a readout that runs the filesystem to
    draw itself.

    * "Found" is git's discovery, not a ``.git`` in that very folder.
      A project inside a parent repository counts as under version
      control, and **no** repository is created inside it - nesting a
      repository in a monorepo is the hazard.
    * The initialisation stops at ``init``.  The agent never commits
      without the operator's approval for that action
      (``DEVELOPMENT_RULES.md``, rule 2), so the first commit is the
      operator's call.
    * A machine without ``git``, a folder that cannot be written and a
      read-only filesystem all leave the project as it was, and the row
      goes on saying ``not under version control``.

    Args:
        path: The project folder.
        timeout: Seconds the initialisation may take.

    Returns:
        :class:`RepoInitResult`.
    """
    project_path = Path(path).resolve()

    if not project_path.is_dir():
        return RepoInitResult(
            is_repo=False,
            error=f"Path is not a directory: {project_path}",
        )

    checker = GitStatusChecker(default_timeout=timeout)
    info = checker.read_branch(str(project_path), timeout=timeout)

    if info.is_repo:
        # Found on the way up: a monorepo is left alone.
        return RepoInitResult(is_repo=True)

    if not info.git_available:
        return RepoInitResult(
            is_repo=False,
            git_available=False,
            error=GIT_MISSING_NOTICE,
        )

    try:
        result = subprocess.run(
            ["git", "-C", str(project_path), "init"],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError) as error:
        logger.warning(f"git init failed for {project_path}: {error}")
        return RepoInitResult(is_repo=False, error=str(error))

    if result.returncode != 0:
        message = result.stderr.strip() or f"git init exited {result.returncode}"
        logger.warning(f"git init failed for {project_path}: {message}")
        return RepoInitResult(is_repo=False, error=message)

    logger.info(f"Initialised a git repository in {project_path}")
    return RepoInitResult(is_repo=True, created=True)
