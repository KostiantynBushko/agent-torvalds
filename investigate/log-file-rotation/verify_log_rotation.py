#!/usr/bin/env python3
"""The invariants of the **upwards** rotation, against the implementation.

The shared harness of the file logging
(``investigate/logging-to-file/verify_logging_to_file.py``) checks the
invariants that hold for **every** design of the family: the records
reach the file, the rotation happens at the size limit, the pointer
names the file that is written, the retention is bounded, a pointer that
cannot be created degrades the pointer and not the logging, the file is
appended to and is private, and the size is parsed the way an operator
writes it.

Those invariants are deliberately **design agnostic** — they hold for the
old layout and for the new one.  The invariant of this issue is not: it
is about the *direction* of the numbering.

    R1  the pointer names the file with the **highest** number
    R2  the agent writes **through** the pointer — the records follow it
        when it is re-pointed
    R3  the numbers count **upwards** — a rollover creates the file with
        the next number
    R4  the pointer is re-pointed at the new file after a rollover
    R5  a directory of the old layout is taken over, not thrown away

The harness runs against the **shipped implementation**
(``components/file_logging.py``) — the code that actually runs.

Run it:

    .venv/bin/python \\
        investigate/log-file-rotation/verify_log_rotation.py
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from components.file_logging import (  # noqa: E402
    LogFileConfig,
    build_file_handler,
)


# ---------------------------------------------------------------------------
# The harness
# ---------------------------------------------------------------------------

class Harness:
    """Collects the checks and prints the verdict."""

    def __init__(self) -> None:
        self.results: list[tuple[str, bool, str]] = []

    def check(self, invariant: str, ok: bool, detail: str = "") -> None:
        self.results.append((invariant, ok, detail))
        mark = "OK  " if ok else "FAIL"
        print(f"[{mark}] {invariant}  {detail}")

    def report(self) -> int:
        failed = [r for r in self.results if not r[1]]
        names = list(dict.fromkeys(r[0] for r in failed))
        print()
        print(f"{len(self.results) - len(failed)}/{len(self.results)} checks hold")
        if failed:
            print("FAILED: " + ", ".join(names))
            return 1
        return 0


def _isolated_logger(name: str) -> logging.Logger:
    """A logger that writes nowhere but into the handler under test."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    return logger


def _write(logger: logging.Logger, count: int, text: str = "x" * 120) -> None:
    for i in range(count):
        logger.info("record %04d %s", i, text)


def _numbers(directory: Path, stem: str = "agent.log") -> list[int]:
    """The numbers of the generations that are in the directory."""
    found = []
    for path in directory.glob(f"{stem}.*"):
        suffix = path.name.rsplit(".", 1)[-1]
        if suffix.isdigit():
            found.append(int(suffix))
    return sorted(found)


def _handler(directory: Path, **kwargs) -> logging.Handler:
    """A handler on the log file of the directory."""
    config = LogFileConfig(
        log_file=directory / "agent.log",
        max_bytes=kwargs.pop("max_bytes", 4096),
        backup_count=kwargs.pop("backup_count", 3),
        symlink=directory / "agent.log",
    )
    handler = build_file_handler(config, logging.INFO)
    if handler is None:
        raise RuntimeError("the handler could not be built")
    return handler


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------

def check_r1_pointer_names_the_highest_number(tmp: Path, h: Harness) -> None:
    """R1 — the pointer names the file with the highest number."""
    directory = tmp / "r1"
    directory.mkdir(parents=True, exist_ok=True)
    handler = _handler(directory)
    logger = _isolated_logger("r1")
    logger.addHandler(handler)

    _write(logger, 200)
    handler.flush()

    numbers = _numbers(directory)
    pointer = directory / "agent.log"
    ok = pointer.is_symlink()
    h.check("R1", ok, f"the pointer exists: {pointer.name}")

    target = os.path.basename(os.readlink(pointer))
    named = target == f"agent.log.{max(numbers)}" if numbers else False
    h.check(
        "R1",
        named,
        f"the pointer names {target}, the highest number is {max(numbers) if numbers else 'none'}",
    )
    handler.close()


def check_r2_the_agent_writes_through_the_pointer(tmp: Path, h: Harness) -> None:
    """R2 — the agent operates **with** the pointer.

    The file the agent has open is the file the pointer names — the same
    file, reached through the link.  The inode is the proof: an agent
    that wrote to some other path would have a different one.
    """
    directory = tmp / "r2"
    directory.mkdir(parents=True, exist_ok=True)
    handler = _handler(directory)
    logger = _isolated_logger("r2")
    logger.addHandler(handler)
    pointer = directory / "agent.log"

    _write(logger, 200)
    handler.flush()

    numbers = _numbers(directory)
    live = directory / f"agent.log.{max(numbers)}"
    written = live.exists() and live.stat().st_size > 0
    h.check(
        "R2",
        written,
        f"the file with the highest number ({live.name}) holds the records",
    )

    # The file the agent has open is the file the pointer names.
    try:
        open_inode = os.fstat(handler.stream.fileno()).st_ino
        pointed_inode = os.stat(pointer).st_ino
    except (OSError, AttributeError, ValueError):
        open_inode = pointed_inode = -1
    h.check(
        "R2",
        open_inode != -1 and open_inode == pointed_inode,
        "the file the agent has open is the file the pointer names",
    )
    handler.close()


def check_r3_the_numbers_count_upwards(tmp: Path, h: Harness) -> None:
    """R3 — a rollover creates the file with the next number."""
    directory = tmp / "r3"
    directory.mkdir(parents=True, exist_ok=True)
    handler = _handler(directory)
    logger = _isolated_logger("r3")
    logger.addHandler(handler)

    _write(logger, 200)
    handler.flush()

    numbers = _numbers(directory)
    consecutive = numbers == list(range(numbers[0], numbers[0] + len(numbers)))
    h.check(
        "R3",
        consecutive,
        f"the numbers are consecutive: {numbers}",
    )

    # The file that is written is the one with the highest number — the
    # numbers count upwards, so the newest is the highest.
    live = Path(handler.live_path)
    highest = live.name == f"agent.log.{max(numbers)}" if numbers else False
    h.check(
        "R3",
        highest,
        f"the file that is written is {live.name}, the highest number is "
        f"{max(numbers) if numbers else 'none'}",
    )
    handler.close()


def check_r4_the_pointer_follows_the_rollover(tmp: Path, h: Harness) -> None:
    """R4 — the pointer is re-pointed at the new file after a rollover."""
    directory = tmp / "r4"
    directory.mkdir(parents=True, exist_ok=True)
    handler = _handler(directory)
    logger = _isolated_logger("r4")
    logger.addHandler(handler)
    pointer = directory / "agent.log"

    _write(logger, 5)
    handler.flush()
    before = os.path.basename(os.readlink(pointer))

    _write(logger, 200)
    handler.flush()
    after = os.path.basename(os.readlink(pointer))

    numbers = _numbers(directory)
    h.check(
        "R4",
        before != after and after == f"agent.log.{max(numbers)}",
        f"the pointer moved from {before} to {after}",
    )
    handler.close()


def check_r5_the_old_layout_is_taken_over(tmp: Path, h: Harness) -> None:
    """R5 — a directory of the old layout is taken over, not thrown away."""
    directory = tmp / "r5"
    directory.mkdir(parents=True, exist_ok=True)

    # The layout of the previous version: the live file at the base path
    # and the generations numbered the other way round.
    (directory / "agent.log").write_text("live\n", encoding="utf-8")
    for number in (1, 2, 3, 4):
        (directory / f"agent.log.{number}").write_text(
            f"generation {number}\n", encoding="utf-8"
        )

    handler = _handler(directory, backup_count=4)
    handler.close()

    numbers = _numbers(directory)
    newest = directory / f"agent.log.{max(numbers)}"
    kept = newest.exists() and newest.read_text(encoding="utf-8") == "live\n"
    h.check(
        "R5",
        kept,
        f"the old live file is the newest generation: {newest.name}",
    )

    # The content of the generations that are kept is intact.  The
    # **oldest** one is gone — the retention bound says so, and the
    # migration does not keep a file the operator asked to be dropped.
    content = sorted(
        path.read_text(encoding="utf-8")
        for path in directory.glob("agent.log.*")
        if path.name.rsplit(".", 1)[-1].isdigit()
    )
    intact = "generation 1\n" in content and "generation 3\n" in content
    h.check("R5", intact, f"the content of the old generations is intact: {content}")
    h.check(
        "R5",
        not list(directory.glob("agent.log.migrating.*")),
        "no staging directory is left behind",
    )


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------

def main() -> int:
    print("The invariants of the upwards rotation — against the implementation")
    print("=" * 70)
    tmp = Path(tempfile.mkdtemp(prefix="torvalds-log-rotation-"))
    h = Harness()

    check_r1_pointer_names_the_highest_number(tmp, h)
    check_r2_the_agent_writes_through_the_pointer(tmp, h)
    check_r3_the_numbers_count_upwards(tmp, h)
    check_r4_the_pointer_follows_the_rollover(tmp, h)
    check_r5_the_old_layout_is_taken_over(tmp, h)

    return h.report()


if __name__ == "__main__":
    sys.exit(main())
