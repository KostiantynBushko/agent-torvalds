#!/usr/bin/env python3
"""
The probe of the portability of the skills.

It answers one question: **how many names of the repository does a skill
carry?**  A skill that names a file of the repository cannot be used in
another project, so the count is the measure of the coupling.

Two versions are measured:

* the skills **as they are** — the folders under ``skills/``;
* the skills **as they were** — the same folders, read from ``master``.

The comparison is the evidence of the change: a number that goes down is a
coupling that was removed.

The probe is **read-only**: it reads the tree and the history, and it
writes to the temporary directory of the machine at most.  It never writes
to the repository, never changes a configuration and never talks to a
service.

Usage::

    python investigate/skill-portability/probe_skill_portability.py
    python investigate/skill-portability/probe_skill_portability.py --revision master

Category: CI / Tooling
Retriever Keywords: probe, skill, skills, portability, coupling, measurement
"""

from __future__ import annotations

import argparse
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, Optional, Sequence

#: The root of the repository.
ROOT = Path(__file__).resolve().parents[2]

#: The checker of the portability.
CHECKER = ROOT / "scripts" / "check_skill_portability.py"


def load_checker():
    """Return the module of the portability checker."""
    spec = importlib.util.spec_from_file_location("check_skill_portability", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def skills_at(revision: str) -> Dict[str, str]:
    """Return the skills of a revision, as name → the text of the file.

    The files are read from git, so nothing is written to the repository.
    """
    result = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", revision, "--", "skills"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git ls-tree failed: {result.stderr.strip()}")

    skills: Dict[str, str] = {}
    for path in result.stdout.splitlines():
        if not path.endswith("/SKILL.md"):
            continue
        name = path.split("/")[1]
        blob = subprocess.run(
            ["git", "show", f"{revision}:{path}"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if blob.returncode == 0:
            skills[name] = blob.stdout
    return skills


def count_for(checker, bodies: Dict[str, str]) -> Dict[str, int]:
    """Return the number of couplings of every skill."""
    counts: Dict[str, int] = {}

    for name, text in sorted(bodies.items()):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(text, encoding="utf-8")

            files, folders = checker.repository_names(ROOT)
            findings = checker.check_skill(folder / "SKILL.md", files, folders, ROOT)

        counts[name] = len(findings)

    return counts


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Measure the portability of the skills.")
    parser.add_argument(
        "--revision",
        default="master",
        help="The revision the skills are compared against.",
    )
    args = parser.parse_args(argv)

    checker = load_checker()

    print(f"the repository : {ROOT.name}")
    print(f"the revision   : {args.revision}")
    print()

    before = count_for(checker, skills_at(args.revision))

    current: Dict[str, str] = {}
    for path in sorted((ROOT / "skills").glob("*/SKILL.md")):
        current[path.parent.name] = path.read_text(encoding="utf-8")
    after = count_for(checker, current)

    names = sorted(set(before) | set(after))
    width = max((len(name) for name in names), default=4)

    print(f"{'skill'.ljust(width)}  {'before':>7}  {'after':>6}")
    print("-" * (width + 18))
    total_before = 0
    total_after = 0
    for name in names:
        old = before.get(name, 0)
        new = after.get(name, 0)
        total_before += old
        total_after += new
        print(f"{name.ljust(width)}  {old:>7}  {new:>6}")
    print("-" * (width + 18))
    print(f"{'total'.ljust(width)}  {total_before:>7}  {total_after:>6}")

    print()
    if total_after:
        print("A skill still names a file of the repository, and does not travel.")
        return 1

    print("Every skill travels: no skill names a file of the repository.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
