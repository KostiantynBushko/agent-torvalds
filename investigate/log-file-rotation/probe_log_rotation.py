#!/usr/bin/env python3
"""Read-only probe: what does the log directory look like, and where does
the pointer point?

The probe writes into a temporary directory of its own and prints what it
finds.  It never touches the log directory of the operator and it never
changes a file of the repository.

Run it:

    python investigate/log-file-rotation/probe_log_rotation.py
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


def show(directory: Path, title: str) -> None:
    """Print the directory, marking the pointer and the file it names."""
    print(f"\n{title}")
    print("-" * len(title))
    for entry in sorted(directory.iterdir()):
        if entry.is_symlink():
            target = os.readlink(entry)
            print(f"  {entry.name:<20} -> {target}   (pointer)")
        else:
            size = entry.stat().st_size
            print(f"  {entry.name:<20} {size:>10} bytes")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="torvalds-log-probe-") as raw:
        directory = Path(raw)
        config = LogFileConfig(
            log_file=directory / "agent.log",
            max_bytes=4096,
            backup_count=4,
            symlink=directory / "agent.log",
        )
        handler = build_file_handler(config, logging.INFO)
        if handler is None:
            print("the handler could not be built")
            return 1

        logger = logging.getLogger("probe")
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)

        for index in range(400):
            logger.info("record %04d %s", index, "x" * 120)
        handler.flush()

        show(directory, "the directory after the rotation")

        pointer = directory / "agent.log"
        numbered = sorted(
            directory.glob("agent.log.*"),
            key=lambda p: int(p.suffix[1:]),
        )
        print("\nwhere the pointer points")
        print("-" * len("where the pointer points"))
        print(f"  the pointer names      : {Path(os.readlink(pointer)).name}")
        print(f"  the file being written : {Path(handler.live_path).name}")
        print(f"  the highest number is  : {numbered[-1].name}")
        print(
            "  the pointer names the newest file: "
            f"{Path(os.readlink(pointer)).name == numbered[-1].name}"
        )

        handler.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
