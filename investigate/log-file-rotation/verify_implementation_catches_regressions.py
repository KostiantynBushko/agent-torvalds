#!/usr/bin/env python3
"""The proof that the harness of the rotation catches the deliberate drifts.

The harness of the shared file logging
(``investigate/logging-to-file/verify_implementation_catches_regressions.py``)
proves that the **design agnostic** invariants hold for the shipped
implementation.  The invariant of this issue is not design agnostic — it
is about the *direction* of the numbering — so it has a drift proof of
its own.

This script copies the implementation and the harness into a temporary
directory, breaks the implementation **one drift at a time**, runs the
harness against the broken copy, and restores the file afterwards.

Every drift must make the harness fail, and it must fail on the
invariant the drift attacks.

Run it:

    .venv/bin/python \\
        investigate/log-file-rotation/verify_implementation_catches_regressions.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
IMPLEMENTATION = REPO_ROOT / "components" / "file_logging.py"
HARNESS = HERE / "verify_log_rotation.py"


# ---------------------------------------------------------------------------
# The drifts
# ---------------------------------------------------------------------------

# (name, invariant, the original text, the broken text)
DRIFTS: list[tuple[str, str, str, str]] = [
    (
        "D1 — the pointer names a rotated file, not the one with the "
        "highest number",
        "R1",
        "        target = os.path.abspath(self._live_path())",
        "        target = os.path.abspath(\n"
        "            self._generation_path(max(1, self._generation - 1))\n"
        "        )",
    ),
    (
        "D2 — the pointer is not re-pointed after a rollover",
        "R4",
        "        self._create_generation(self._generation)\n"
        "        self.refresh_symlink()",
        "        self._create_generation(self._generation)",
    ),
    (
        "D3 — the numbers count backwards: the file that is written is "
        "the one with the lowest number",
        "R3",
        "        self._generation += 1\n"
        "        self._create_generation(self._generation)",
        "        self._generation += 1\n"
        "        self._create_generation(self._generation)\n"
        "        self._generation = 1",
    ),
    (
        "D4 — the agent writes to a file that is not the one the pointer "
        "names",
        "R2",
        "        for link in self._pointer_paths():\n"
        "            if os.path.islink(link):\n"
        "                return link\n"
        "        return self._live_path()",
        "        return self._generation_path(max(1, self._generation - 1))",
    ),
    (
        "D5 — the old layout is thrown away instead of taken over",
        "R5",
        "        self._migrate()\n",
        "",
    ),
]


def run_drift(name: str, invariant: str, old: str, new: str) -> bool:
    """Apply one drift, run the harness, and report whether it was caught."""
    work = Path(tempfile.mkdtemp(prefix="torvalds-log-rotation-drift-"))
    try:
        # The harness expects the implementation at <root>/components/ and
        # itself at <root>/investigate/log-file-rotation/.
        implementation = work / "components" / "file_logging.py"
        harness_dir = work / "investigate" / "log-file-rotation"
        harness = harness_dir / HARNESS.name
        implementation.parent.mkdir(parents=True, exist_ok=True)
        harness_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(IMPLEMENTATION, implementation)
        shutil.copy2(HARNESS, harness)

        source = implementation.read_text(encoding="utf-8")
        if old not in source:
            print(f"[FAIL] {name}")
            print("       the original text is not in the implementation any more:")
            print(f"       {old!r}")
            return False

        implementation.write_text(source.replace(old, new, 1), encoding="utf-8")

        result = subprocess.run(
            [sys.executable, str(harness)],
            capture_output=True,
            text=True,
            cwd=str(work),
            timeout=120,
        )
        output = result.stdout + result.stderr

        if result.returncode == 0:
            print(f"[FAIL] {name}")
            print("       the harness still passed — the drift was NOT caught")
            return False

        # Which invariants failed, for the record.
        failed = []
        for line in output.splitlines():
            if line.startswith("FAILED:"):
                failed = line.split(":", 1)[1].strip().split(", ")

        if invariant not in failed:
            print(f"[FAIL] {name}")
            print(f"       the harness failed, but not on {invariant}")
            print(f"       the invariants that failed: {', '.join(failed) or 'none'}")
            print(output[-2000:])
            return False

        only = "only" if failed == [invariant] else "also"
        print(f"[OK  ] {name}")
        print(
            f"       caught by {invariant} "
            f"(failed: {', '.join(failed) or 'none'}; {only} that one)"
        )
        return True
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    print("Does the harness catch the deliberate drifts in the implementation?")
    print("=" * 70)
    print()

    caught = 0
    for name, invariant, old, new in DRIFTS:
        if run_drift(name, invariant, old, new):
            caught += 1
        print()

    print(f"{caught}/{len(DRIFTS)} drifts caught")
    return 0 if caught == len(DRIFTS) else 1


if __name__ == "__main__":
    sys.exit(main())
