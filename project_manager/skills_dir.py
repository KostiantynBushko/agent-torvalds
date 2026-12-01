"""
The skills folder of a project — created at start-up, and kept out of git.

Why this module exists
----------------------
A **skill** is a procedure the agent loads on demand, and the procedures
of a project live in the ``.torvalds/skills`` folder under the root of
the project.  That folder is **local**: it holds what the operator and the
agent write on this machine, and it is never published.  It is therefore
kept out of git — the rule is the same for every project, and the agent
that is developed with itself is no exception.

The folder is named after the agent, and not ``skills``: a third-party
repository may ship procedures of its own under a ``skills`` folder at the
root of its own, and a folder of the agent under the same name would take
them for its own — and would keep them out of git while the repository
owns them.

The rule and the folder were two different things before, and they were
in each other's way: the skills that ship with the agent were tracked
under the root of the repository, and the root of a repository cannot
carry a folder that is gitignored.  The skills that ship with the agent
live under ``assets/skills/`` now — they are a part of the product, and
they are tracked — and the folder of the project is free to be local.

So this module does three things at the start-up of the agent:

* it **creates** the ``.torvalds/skills`` folder under the root of the
  project, so that the folder is there when a skill is copied into it;
* it **keeps the folder out of git**, by writing the rule into the
  ``.gitignore`` of the project — unless the repository **tracks** the
  folder, which is the case of a repository that ships procedures of its
  own under that name.  The rule of git never touches a file that is
  already tracked, and a repository that owns the folder keeps it;
* it **moves** the folder of the older layout — ``<project>/skills`` —
  into the new one, when the repository ignores it: that folder was the
  local folder of the agent, and the procedures in it are the work of the
  operator.

What is *not* in this module
----------------------------
The skills themselves are read by ``components/skills.py`` — this module
knows where the folder of the project is, and not what is in it.

Category: Project Management
Retriever Keywords: skills, skills folder, gitignore, project root, local,
                    create, ignore, assets, migrate, third-party
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)

#: The folder the agent keeps under the root of a project.
AGENT_PROJECT_DIRNAME = ".torvalds"

#: The folder the local skills of a project live in, under the folder of
#: the agent.
LOCAL_SKILLS_DIRNAME = "skills"

#: The path of the local skills of a project, relative to its root.
LOCAL_SKILLS_RELATIVE = f"{AGENT_PROJECT_DIRNAME}/{LOCAL_SKILLS_DIRNAME}"

#: The folder the skills of the **project itself** live in — the one a
#: third-party repository ships its own procedures under.
PROJECT_SKILLS_DIRNAME = "skills"

#: The rule that keeps the local folder out of git.
GITIGNORE_ENTRY = ".torvalds/skills/"

#: The forms of the rule that are read as "the folder is ignored".
#:
#: A rule that ignores the local folder under **any** name is accepted:
#: the folder is ignored, and that is what matters.  A rule that ignores
#: a folder of the same name somewhere else — ``docs/skills/`` — is not
#: one of these, and it does not count.
GITIGNORE_FORMS = (
    ".torvalds/skills/",
    "/.torvalds/skills/",
    "/.torvalds/skills",
    ".torvalds/skills",
)

#: The forms of the rule of the **older** layout — the folder at the
#: root of the project.  They are what tells the folder of the agent
#: apart from a folder the repository owns: the rule is written by the
#: agent, and it is the mark of the folder that belongs to it.
LEGACY_GITIGNORE_FORMS = ("skills/", "/skills/", "/skills", "skills")

#: The lines that are written into the ``.gitignore`` of the project.
GITIGNORE_BLOCK = (
    "# The skills of the project — the procedures the agent loads on "
    "demand.\n"
    "# They are local to this machine, and they are never published.\n"
    f"{GITIGNORE_ENTRY}\n"
)


@dataclass(frozen=True)
class SkillsDirResult:
    """What the start-up did with the folder of the skills of a project.

    Attributes:
        path: The folder of the local skills of the project.
        created: Whether the folder was created by this call.
        gitignore_updated: Whether the rule was written into the
            ``.gitignore`` of the project.
        tracked: Whether the repository tracks the folder — in which case
            the rule is not written, and the repository keeps the folder.
        migrated: Whether the folder of the older layout was moved into
            the folder of the agent.
        project_owns_skills: Whether the repository carries a ``skills``
            folder of its own — the procedures it ships are read as well,
            and the folder of the agent does not stand in their way.
        message: The line that is shown to the operator.
    """

    path: Path
    created: bool = False
    gitignore_updated: bool = False
    tracked: bool = False
    migrated: bool = False
    project_owns_skills: bool = False
    message: str = ""


def project_skills_dir(root: Path) -> Path:
    """Return the folder the local skills of a project live in.

    The folder is named after the agent — ``.torvalds/skills`` — and not
    ``skills``: a third-party repository may carry a ``skills`` folder of
    its own, and the agent must never take it for its own.

    Args:
        root: The root of the project.

    Returns:
        The folder.  It does not have to exist.
    """
    return root / AGENT_PROJECT_DIRNAME / LOCAL_SKILLS_DIRNAME


def _run_git(path: Path, *args: str) -> Optional[str]:
    """Run a git command in *path*, and return its output.

    Returns:
        The output of the command, or ``None`` when git is not there or
        the command failed.  A machine without git is not an error: the
        folder is created, and the rule is written into the
        ``.gitignore`` all the same.
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(path), *args],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    if result.returncode != 0:
        return None

    return result.stdout


def is_git_repository(path: Path) -> bool:
    """Return whether *path* is inside a git work tree."""
    output = _run_git(path, "rev-parse", "--is-inside-work-tree")
    return bool(output and output.strip() == "true")


def skills_are_tracked(path: Path, relative: str = LOCAL_SKILLS_RELATIVE) -> bool:
    """Return whether the repository tracks the folder of the skills.

    A third-party repository that ships procedures of its own keeps them
    under the ``skills`` folder of its root, and they are **tracked**.
    The rule of git does not touch a file that is tracked, and a
    repository that owns the folder keeps it: the rule is not written for
    it.

    Args:
        path: The root of the project.
        relative: The folder, relative to the root of the project.

    Returns:
        Whether the repository tracks it.
    """
    output = _run_git(path, "ls-files", "--", relative)
    if output is None:
        return False

    return bool([line for line in output.splitlines() if line.strip()])


def _gitignore_rules(path: Path) -> List[str]:
    """Return the rules of the ``.gitignore`` of the project.

    The comments and the empty lines are left out — a rule is a line that
    says something.
    """
    gitignore = path / ".gitignore"
    if not gitignore.is_file():
        return []

    try:
        text = gitignore.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        logger.warning("Could not read %s: %s", gitignore, exc)
        return []

    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def _ignores(path: Path, forms: Tuple[str, ...]) -> bool:
    """Return whether the ``.gitignore`` of the project holds one of *forms*."""
    return any(rule in forms for rule in _gitignore_rules(path))


def gitignore_has_entry(path: Path) -> bool:
    """Return whether the ``.gitignore`` of the project ignores the folder."""
    return _ignores(path, GITIGNORE_FORMS)


def legacy_skills_are_ignored(path: Path) -> bool:
    """Return whether the ``.gitignore`` of the project ignores the old folder.

    The rule of the older layout — ``skills/`` — is what tells the
    folder of the agent apart from a folder the repository owns: the
    agent wrote that rule, and the folder it ignores is the folder the
    agent writes into.
    """
    return _ignores(path, LEGACY_GITIGNORE_FORMS)


def migrate_legacy_skills_dir(root: Path) -> Optional[Path]:
    """Move the folder of the older layout into the folder of the agent.

    The local folder of the skills used to be ``<project>/skills``, and a
    project that was worked in carries the procedures of its operator in
    it.  The folder is **ignored** by the repository — that is how the
    agent kept it local — and it is not tracked: it is the folder of the
    agent, and the procedures in it are the work of the machine.

    A folder that is **tracked** belongs to the repository, and a folder
    that is not ignored was never the folder of the agent: both are left
    alone.  A folder that is already there is left alone as well.

    Args:
        root: The root of the project.

    Returns:
        The folder the procedures were moved into, or ``None`` when
        nothing was moved.
    """
    legacy = root / PROJECT_SKILLS_DIRNAME
    target = project_skills_dir(root)

    if not legacy.is_dir() or target.exists():
        return None

    if skills_are_tracked(root, PROJECT_SKILLS_DIRNAME):
        return None

    if not legacy_skills_are_ignored(root):
        return None

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(legacy), str(target))
    except (OSError, shutil.Error) as exc:
        logger.warning("Could not move %s into %s: %s", legacy, target, exc)
        return None

    logger.info("The skills of %s were moved into %s", legacy, target)
    return target


def ensure_project_skills_dir(
    project_path: str | Path,
    add_to_gitignore: bool = True,
    migrate_legacy: bool = True,
) -> SkillsDirResult:
    """Create the folder of the skills of a project, and keep it local.

    The folder is created under the root of the project, and the rule
    that keeps it out of git is written into the ``.gitignore`` of the
    project — unless the repository tracks the folder already, which is
    the case of a repository that ships procedures of its own under that
    name.

    Args:
        project_path: The root of the project.
        add_to_gitignore: Whether the rule is written into the
            ``.gitignore`` of the project.  Off when the caller wants
            the folder and nothing else.
        migrate_legacy: Whether the folder of the older layout is moved
            into the new one.  On by default: the procedures in it are
            the work of the operator, and they belong where the agent
            writes them now.

    Returns:
        What was done.  The message is the line the operator reads.
    """
    root = Path(project_path).expanduser()

    if not root.is_dir():
        return SkillsDirResult(
            path=project_skills_dir(root),
            message=f"The project {root} is not there — no skills folder was created.",
        )

    skills_dir = project_skills_dir(root)
    created = not skills_dir.is_dir()

    migrated = None
    if migrate_legacy:
        migrated = migrate_legacy_skills_dir(root)

    try:
        skills_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning("Could not create %s: %s", skills_dir, exc)
        return SkillsDirResult(
            path=skills_dir,
            migrated=migrated is not None,
            message=f"The skills folder of the project was not created: {exc}",
        )

    tracked = skills_are_tracked(root)
    project_owns = skills_are_tracked(root, PROJECT_SKILLS_DIRNAME)

    gitignore_updated = False
    if add_to_gitignore and not tracked and not gitignore_has_entry(root):
        gitignore_updated = _write_gitignore_entry(root)

    return SkillsDirResult(
        path=skills_dir,
        created=created,
        gitignore_updated=gitignore_updated,
        tracked=tracked,
        migrated=migrated is not None,
        project_owns_skills=project_owns,
        message=_message(
            skills_dir,
            created,
            gitignore_updated,
            tracked,
            migrated is not None,
            project_owns,
        ),
    )


def _write_gitignore_entry(root: Path) -> bool:
    """Write the rule into the ``.gitignore`` of the project.

    Returns:
        Whether the rule was written.
    """
    gitignore = root / ".gitignore"

    try:
        existing = (
            gitignore.read_text(encoding="utf-8", errors="replace")
            if gitignore.is_file()
            else ""
        )
        with gitignore.open("a", encoding="utf-8") as handle:
            if existing and not existing.endswith("\n"):
                handle.write("\n")
            if existing:
                handle.write("\n")
            handle.write(GITIGNORE_BLOCK)
    except OSError as exc:
        logger.warning("Could not write %s: %s", gitignore, exc)
        return False

    logger.info("The rule that keeps the skills folder local was written into %s", gitignore)
    return True


def _message(
    skills_dir: Path,
    created: bool,
    gitignore_updated: bool,
    tracked: bool,
    migrated: bool,
    project_owns: bool,
) -> str:
    """Return the line the operator reads."""
    if migrated:
        return (
            f"The skills of the project were moved into "
            f"({LOCAL_SKILLS_RELATIVE}/) — the folder of the older layout "
            f"belongs to the agent now."
        )

    if tracked:
        line = (
            f"The local skills of the project are tracked by the repository "
            f"({LOCAL_SKILLS_RELATIVE}/) — the repository keeps that folder, "
            f"and no rule was written."
        )
    elif created and gitignore_updated:
        line = (
            f"The skills folder of the project is there "
            f"({LOCAL_SKILLS_RELATIVE}/), and it is kept out of git."
        )
    elif created:
        line = (
            f"The skills folder of the project is there "
            f"({LOCAL_SKILLS_RELATIVE}/)."
        )
    elif gitignore_updated:
        line = (
            f"The skills folder of the project is kept out of git "
            f"({LOCAL_SKILLS_RELATIVE}/)."
        )
    else:
        line = (
            f"The skills folder of the project is there "
            f"({LOCAL_SKILLS_RELATIVE}/)."
        )

    if project_owns:
        line += (
            f"  The project carries a skills folder of its own "
            f"({PROJECT_SKILLS_DIRNAME}/) — it is read as well, and the "
            f"folder of the agent does not stand in its way."
        )

    return line
