"""Break each rule of the contract once, and prove the suite notices.

The acceptance of phase B is not "the tests pass" — a test that passes for the
wrong reason passes just as green.  It is that R1, R2, R3 and R5 each have a test
that **fails when the rule is broken**.  So each rule is broken here, in a copy of
the file, one at a time: patch, run the test that holds it, restore, verify the
checksum.

Run from the root of the project:

    python scripts/break_the_rules.py
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Mutation:
    """One rule, one way to break it, and the tests that must notice.

    Attributes:
        rule: The rule of ``docs/proposals/rag-module.md``, by name.
        path: The file to break, relative to the project.
        old: The text to replace.
        new: What to replace it with — something the rule forbids.
        tests: The tests that must fail while the mutation is in place.
    """

    rule: str
    path: str
    old: str
    new: str
    tests: tuple[str, ...]


MUTATIONS = (
    Mutation(
        rule="R1 — importing the package imports nothing of the agent",
        path="RAG/__init__.py",
        old="from __future__ import annotations\n",
        new="from __future__ import annotations\n\nimport llama_index\n",
        tests=("RAG/tests/test_standalone.py",),
    ),
    Mutation(
        rule="R2 — no path of the offline work reaches for a socket",
        path="RAG/store.py",
        old="        chunks_path = directory / StoreFormat.CHUNKS\n",
        new=(
            "        import socket\n\n"
            '        socket.create_connection(("127.0.0.1", 9), timeout=0.01)\n'
            "        chunks_path = directory / StoreFormat.CHUNKS\n"
        ),
        tests=(
            "RAG/tests/test_no_network.py::test_a_full_build_and_search_never_reaches_for_a_socket",
        ),
    ),
    Mutation(
        rule="R3 — no hidden state, and one place that reads the environment",
        path="RAG/embedder.py",
        old="from __future__ import annotations\n",
        new=(
            "from __future__ import annotations\n\n"
            "import os\n\n"
            '_CACHE: dict[str, float] = {}\n'
            '_DEFAULT = os.environ.get("TORVALDS_RAG_EMBEDDER", "hash")\n'
            '_CACHE.setdefault(_DEFAULT, 0.0)\n'
        ),
        tests=(
            "RAG/tests/test_settings.py::test_only_the_settings_read_the_environment",
            "RAG/tests/test_settings.py::test_the_package_holds_no_module_level_state",
        ),
    ),
    Mutation(
        rule="R5 — the file system is a parameter",
        path="RAG/index.py",
        old="        index_path.parent.mkdir(parents=True, exist_ok=True)\n",
        new=(
            "        index_path.parent.mkdir(parents=True, exist_ok=True)\n"
            '        (Path(self.settings.root) / "stray.txt").write_text("x", encoding="utf-8")\n'
        ),
        tests=(
            "RAG/tests/test_index.py::test_a_build_writes_inside_the_index_directory_and_nowhere_else",
        ),
    ),
)


def digest(path: Path) -> str:
    """Return the sha256 of a file, to prove it was restored."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(tests: tuple[str, ...]) -> bool:
    """Return whether every named test passes with the code as it is now."""
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-x", "-q", *tests],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    return completed.returncode == 0


def main() -> int:
    """Break each rule, check that the suite notices, and restore the file.

    Returns:
        ``0`` when every mutation was caught and every file was restored, ``1``
        otherwise.
    """
    failures = 0
    for mutation in MUTATIONS:
        path = ROOT / mutation.path
        original = path.read_bytes()
        before = digest(path)

        occurrences = original.decode("utf-8").count(mutation.old)
        if occurrences != 1:
            print(
                f"SKIP  {mutation.rule}: the anchor is in {mutation.path} "
                f"{occurrences} times, and a mutation must have exactly one home"
            )
            failures += 1
            continue

        broken = original.decode("utf-8").replace(mutation.old, mutation.new, 1)
        path.write_text(broken, encoding="utf-8")
        try:
            caught = not run(mutation.tests)
        finally:
            path.write_bytes(original)

        restored = digest(path) == before
        status = "CAUGHT" if caught else "MISSED"
        print(f"{status:<7} {mutation.rule}")
        for test in mutation.tests:
            print(f"          {test}")
        if not restored:
            print(f"          the file was NOT restored: {mutation.path}")
            failures += 2
        if not caught:
            failures += 1

    print()
    if failures:
        print(f"{failures} problem(s): a rule is not held by a test, or a file is not restored")
        return 1
    print(f"all {len(MUTATIONS)} rules are held by a test that fails when they are broken")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
