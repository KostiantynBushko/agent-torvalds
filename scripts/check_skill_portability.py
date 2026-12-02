#!/usr/bin/env python3
"""
The check that the skills of a project travel.

Rule
----
A skill is a **procedure**, and a procedure that names a file of one
repository cannot be used in another one.  The agent that loads it in a
project where that file does not exist is left with a name it cannot
resolve: it guesses, or it invents, and the procedure it follows is
neither the one that was written nor the one the project needs.

So a skill names **no file of the repository it ships in**.  What it names
instead is one of two things:

* a **convention** — a name that a kind of project may use: a
  ``CHANGELOG.md``, a ``pyproject.toml``, a ``README.md``;
* a **place to look** — the skill says where the file of the project is
  found, and the agent reads the name from the project it works in.

The rule is what makes the skills of a project reusable, and it is the
rule that lets the skills of a **third-party** repository be loaded: the
repository brings its own procedures, and they are procedures of a project,
not of the machine of the operator.

How the check works
-------------------
Every path-like token of a skill body is compared with the files of the
repository the skills belong to.  A token that names one of them is a
finding — unless it is a convention, or the folder a skill writes into.

The repository is read with ``git ls-files``: the tracked files are the
ones that are published, and those are the ones a skill must not name.
When git is not available the tree is walked instead, and the folders that
never carry a source file are skipped.

Usage::

    python scripts/check_skill_portability.py
    python scripts/check_skill_portability.py assets/skills
    python scripts/check_skill_portability.py /path/to/other/project
    python scripts/check_skill_portability.py /path/to/other/project/skills

A path that holds no ``skills`` folder is a path to a **project**, and the
folder under it is the one that is checked.

Exit codes:
    0  every skill travels
    1  a skill names a file of the repository — the build must not proceed
    2  the check itself could not run

Category: CI / Tooling
Retriever Keywords: skill, skills, portability, portable, procedure, travel,
                    third party, SKILL.md
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Set, Tuple

#: The root of this repository.
REPO_ROOT = Path(__file__).resolve().parents[1]

#: The folder the skills of a project live in.
SKILLS_DIRNAME = "skills"

#: The folder the skills that ship with the agent live in.  They are a
#: part of the product, and they are tracked — the folder of the project
#: is local, and it is kept out of git.
AGENT_SKILLS = Path("assets") / SKILLS_DIRNAME

#: The file that holds a skill.
SKILL_FILENAME = "SKILL.md"

#: The names a skill may name: the conventions of a kind of project, and
#: the folders a skill writes into.
#:
#: A name of this list is not a coupling.  ``CHANGELOG.md`` is a name that
#: a project may use; ``investigate`` is the folder the investigation
#: skill writes into.  Everything else that belongs to one repository is
#: a coupling, and the check says so.
ALLOWED_NAMES = frozenset(
    {
        # The conventions of a kind of project.
        "AGENTS.md",
        "CHANGELOG.md",
        "CLAUDE.md",
        "CONTRIBUTING.md",
        "Cargo.toml",
        "LICENSE",
        "Makefile",
        "README.md",
        "go.mod",
        "package.json",
        "pom.xml",
        "pyproject.toml",
        "pytest.ini",
        "requirements.txt",
        "setup.cfg",
        "setup.py",
        "tox.ini",
        # The folders a skill writes into.
        "investigate",
        # The files the investigation skill writes.
        "IMPLEMENTATION_PLAN.md",
        "INVESTIGATION_REPORT.md",
        "PROPOSAL.md",
        "REQUIREMENTS.md",
    }
)

#: A token that looks like a path to a file.
#:
#: The shape is a name, a slash and a name with a known extension.  A
#: token of this shape is either a file of the repository or a name that
#: is generic — and both are worth checking.
PATH_TOKEN = re.compile(
    r"(?<![\w./-])"
    r"([\w.-]+(?:/[\w.-]+)*"
    r"\.(?:py|md|toml|ini|cfg|txt|sh|yaml|yml|json|lock))"
    r"(?![\w/-])"
)

#: The frontmatter of a skill — the metadata is not part of the procedure.
FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


class Finding:
    """One skill that names a file of the repository."""

    def __init__(self, skill: Path, token: str, line: int, root: Path) -> None:
        self.skill = skill
        self.token = token
        self.line = line
        self.root = root

    def __str__(self) -> str:
        # The path is relative to the repository: a finding is published
        # in a pull request, and a path of the machine of the operator is
        # never published.
        try:
            skill = self.skill.relative_to(self.root)
        except ValueError:
            skill = self.skill
        return (
            f"{skill}:{self.line}: the skill names {self.token} — "
            f"a file of this repository.  A skill that travels names a "
            f"convention, and says where to look for the rest."
        )


def tracked_files(root: Path) -> List[Path]:
    """Return the tracked files of the repository, relative to its root.

    Git is asked first: the tracked files are the ones that are published,
    and those are the ones a skill must not name.  When git is not there,
    the tree is walked, and the folders that never carry a source file are
    skipped.
    """
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=180,
        )
    except (OSError, subprocess.SubprocessError):
        result = None  # type: ignore[assignment]

    if result is not None and result.returncode == 0:
        names = [name for name in result.stdout.split("\0") if name]
        return [Path(name) for name in names]

    names: List[Path] = []
    skip = {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache"}
    for path in root.rglob("*"):
        if any(part in skip for part in path.parts):
            continue
        if path.is_file():
            names.append(path.relative_to(root))
    return names


def repository_names(root: Path) -> Tuple[Set[str], Set[str]]:
    """Return the names of the repository: its files and its folders.

    The two sets are used in different ways: a file that a skill names is
    a coupling, and a folder that a skill names is a coupling too — unless
    the folder is one of the names every project may use.
    """
    files: Set[str] = set()
    folders: Set[str] = set()

    for relative in tracked_files(root):
        parts = relative.parts
        files.add("/".join(parts))
        files.add(parts[-1])
        for index in range(len(parts) - 1):
            folders.add("/".join(parts[: index + 1]))
        if len(parts) > 1:
            folders.add(parts[0])

    return files, folders


def skill_files(skills_root: Path) -> List[Path]:
    """Return the skill files under a folder."""
    if not skills_root.is_dir():
        return []
    return sorted(
        path
        for path in skills_root.glob(f"*/{SKILL_FILENAME}")
        if path.is_file()
    )


def body_of(path: Path) -> str:
    """Return the body of a skill — the procedure, without the metadata."""
    text = path.read_text(encoding="utf-8")
    match = FRONTMATTER.match(text)
    return text[match.end():] if match else text


def line_of(text: str, offset: int) -> int:
    """Return the number of the line the offset falls on."""
    return text.count("\n", 0, offset) + 1


def check_skill(
    path: Path,
    files: Set[str],
    folders: Set[str],
    root: Path = REPO_ROOT,
) -> List[Finding]:
    """Return the findings of one skill.

    A token is a finding when it names a file of the repository, or when
    it points into a folder of the repository.  The names that every
    project may use are left alone — they are conventions, not couplings.
    """
    text = body_of(path)
    findings: List[Finding] = []

    for match in PATH_TOKEN.finditer(text):
        token = match.group(1)
        normalized = token[2:] if token.startswith("./") else token
        base = normalized.rsplit("/", 1)[-1]
        first = normalized.split("/", 1)[0]

        if normalized in ALLOWED_NAMES or base in ALLOWED_NAMES:
            continue
        if first in ALLOWED_NAMES:
            continue

        if normalized in files or base in files:
            findings.append(
                Finding(path, token, line_of(text, match.start()), root)
            )
            continue

        if "/" in normalized:
            folder = normalized.rsplit("/", 1)[0]
            if folder in folders or first in folders:
                findings.append(
                    Finding(path, token, line_of(text, match.start()), root)
                )

    return findings


def check(skills_root: Path, repo_root: Path) -> List[Finding]:
    """Return the findings of every skill under a folder."""
    files, folders = repository_names(repo_root)
    findings: List[Finding] = []
    for path in skill_files(skills_root):
        findings.extend(check_skill(path, files, folders, repo_root))
    return findings


def resolve_skills_root(path: Path) -> Path:
    """Return the folder of the skills a path points at.

    A path that holds a ``skills`` folder is the folder of the skills
    itself; a path that holds none is a project, and the folder under it
    is the one of its skills.
    """
    if path.name == SKILLS_DIRNAME:
        return path
    candidate = path / SKILLS_DIRNAME
    if candidate.is_dir():
        return candidate
    return path


def report(findings: Sequence[Finding], stream=sys.stderr) -> None:
    """Print the findings."""
    for finding in findings:
        print(str(finding), file=stream)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Check that the skills of a project name no file of that "
            "project — the rule that lets them travel."
        )
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help=(
            "The skills folder or the project to check.  Defaults to the "
            "skills that ship with this repository, under the assets."
        ),
    )
    parser.add_argument(
        "--repo-root",
        default=str(REPO_ROOT),
        help="The root of the repository the skills belong to.",
    )
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    paths = (
        [Path(item).resolve() for item in args.paths]
        or [repo_root / AGENT_SKILLS]
    )

    findings: List[Finding] = []
    for path in paths:
        skills_root = resolve_skills_root(path)
        if not skills_root.is_dir():
            print(f"error: {path} holds no skills folder", file=sys.stderr)
            return 2
        findings.extend(check(skills_root, repo_root))

    if findings:
        report(findings)
        print(
            f"\n{len(findings)} finding(s): a skill names a file of the "
            f"repository, and does not travel.",
            file=sys.stderr,
        )
        return 1

    print("Every skill travels: no skill names a file of the repository.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
