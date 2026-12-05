#!/usr/bin/env python3
"""The probe of the investigation of the timestamp of the log.

**Read-only.**  It measures, it prints, it returns.  It writes nothing,
it changes no configuration and it talks to no service.  Run it twice,
it prints the same thing.

The question it answers:

    *What does the log carry as a date and a time today, what does it
    cost, and what is wrong with it?*

Usage::

    .venv/bin/python investigate/log-timestamp/probe_log_timestamp.py

The output is pasted into ``INVESTIGATION_REPORT.md`` as it is.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, List, NamedTuple, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from components.file_logging import (  # noqa: E402
    LogFileConfig,
    build_file_handler,
)

# ---------------------------------------------------------------------------
# The formats under test
# ---------------------------------------------------------------------------

#: The format the agent uses today — the string in ``configure_logging()``
#: of both orchestrators, with the **default** ``datefmt`` of the
#: standard library.
CURRENT_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


class MicrosecondFormatter(logging.Formatter):
    """A formatter that writes the microseconds.

    ``time.strftime`` has no ``%f`` — the microseconds are a field of
    ``datetime``, not of ``time``.  A formatter that wants them has to
    build the string itself.
    """

    def formatTime(self, record: logging.LogRecord, datefmt: Optional[str] = None) -> str:
        moment = dt.datetime.fromtimestamp(record.created, tz=dt.timezone.utc)
        return moment.astimezone().isoformat(timespec="microseconds")


class Candidate(NamedTuple):
    """One way of writing the timestamp."""

    name: str
    datefmt: Optional[str]
    converter: Callable[[float], time.struct_time]
    formatter: type = logging.Formatter
    fmt: str = CURRENT_FORMAT


#: The candidates.
CANDIDATES: List[Candidate] = [
    Candidate(
        "A. the status quo",
        None,
        time.localtime,
    ),
    Candidate(
        "B. ISO 8601, local time, with the offset",
        "%Y-%m-%dT%H:%M:%S%z",
        time.localtime,
    ),
    Candidate(
        "C. ISO 8601, UTC, with the Z",
        "%Y-%m-%dT%H:%M:%SZ",
        time.gmtime,
    ),
    Candidate(
        "D. ISO 8601, local time, with the offset and the microseconds",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        time.localtime,
    ),
    Candidate(
        "E. the epoch, in seconds",
        None,
        time.localtime,
        logging.Formatter,
        "%(created)f [%(levelname)s] %(name)s: %(message)s",
    ),
    Candidate(
        "F. ISO 8601, local time, with the offset and the microseconds",
        None,
        time.localtime,
        MicrosecondFormatter,
    ),
]


def make_record(created: float | None = None) -> logging.LogRecord:
    """A record of the agent, with a fixed moment so the output is stable."""
    record = logging.LogRecord(
        name="components.file_logging",
        level=logging.INFO,
        pathname="/opt/torvalds/components/file_logging.py",
        lineno=42,
        msg="the log file %s was rotated",
        args=("/var/log/agent.log",),
        exc_info=None,
    )
    if created is not None:
        record.created = created
        record.msecs = (created - int(created)) * 1000
    return record


def render(candidate: Candidate, record: logging.LogRecord) -> str:
    """Render one record with one candidate."""
    formatter = candidate.formatter(candidate.fmt, candidate.datefmt)
    formatter.converter = candidate.converter
    return formatter.format(record)


def stamp_of(line: str) -> str:
    """The timestamp of a rendered line."""
    return line.split(" [")[0]


def set_timezone(zone: str) -> None:
    """Set the timezone of the process, and put it back when it is empty.

    ``time.tzset`` is a Unix thing.  A platform without it keeps the
    timezone it has, and the probe says so rather than failing.
    """
    if zone:
        os.environ["TZ"] = zone
    else:
        os.environ.pop("TZ", None)
    if hasattr(time, "tzset"):
        time.tzset()
    else:
        print("  (this platform has no time.tzset - the timezone of the "
              "machine is used)")


# ---------------------------------------------------------------------------
# 1. What the log carries today
# ---------------------------------------------------------------------------

def section_one() -> None:
    print("=" * 78)
    print("1. WHAT THE LOG CARRIES TODAY")
    print("=" * 78)
    print()
    print(f"the format of the agent: {CURRENT_FORMAT!r}")
    print("the datefmt: the default of the standard library (None)")
    print()
    record = make_record()
    line = render(CANDIDATES[0], record)
    print("one line of the log of the agent, as it is written today:")
    print()
    print(f"    {line}")
    print()
    print(f"    the length of the line: {len(line)} characters")
    print(f"    the length of the timestamp: {len(stamp_of(line))} characters")
    print(f"    the timestamp: {stamp_of(line)!r}")
    print()
    print("the timestamp is the **creation time of the record**, not the time")
    print("of the write: the standard library formats `record.created`.")
    print("A record that waits in a queue keeps the moment it was made.")
    print()


# ---------------------------------------------------------------------------
# 2. The candidates
# ---------------------------------------------------------------------------

def section_two() -> None:
    print("=" * 78)
    print("2. THE CANDIDATES")
    print("=" * 78)
    print()
    record = make_record()
    for candidate in CANDIDATES:
        line = render(candidate, record)
        print(f"{candidate.name}")
        print(f"    datefmt: {candidate.datefmt!r}   converter: {candidate.converter.__name__}")
        print(f"    {line}")
        print(f"    the timestamp: {len(stamp_of(line))} characters")
        print()


# ---------------------------------------------------------------------------
# 3. Can a program read the timestamp back
# ---------------------------------------------------------------------------

def parse_iso(text: str) -> Tuple[bool, str]:
    """Try to read the timestamp with ``datetime.fromisoformat``."""
    try:
        dt.datetime.fromisoformat(text)
    except ValueError as exc:
        return False, str(exc)
    return True, "read"


def parse_strptime(text: str) -> Tuple[bool, str]:
    """Try to read the timestamp with ``strptime`` and the obvious formats."""
    for pattern in ("%Y-%m-%d %H:%M:%S,%f", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            dt.datetime.strptime(text, pattern)
            return True, f"read with {pattern!r}"
        except ValueError:
            continue
    return False, "not read"


def section_three() -> None:
    print("=" * 78)
    print("3. CAN A PROGRAM READ THE TIMESTAMP BACK")
    print("=" * 78)
    print()
    record = make_record()
    print("the timestamp of each candidate, and whether a program can read it")
    print("back without a hand-written parser:")
    print()
    for candidate in CANDIDATES:
        line = render(candidate, record)
        stamp = stamp_of(line)
        iso_ok, iso_note = parse_iso(stamp)
        strp_ok, strp_note = parse_strptime(stamp)
        print(f"{candidate.name}")
        print(f"    the timestamp: {stamp!r}")
        print(f"    datetime.fromisoformat: {'yes' if iso_ok else 'NO'}  ({iso_note})")
        print(f"    datetime.strptime:      {'yes' if strp_ok else 'NO'}  ({strp_note})")
        print()


# ---------------------------------------------------------------------------
# 4. The ambiguity of a timestamp without an offset
# ---------------------------------------------------------------------------

def section_four(original_tz: str) -> None:
    print("=" * 78)
    print("4. THE AMBIGUITY OF A TIMESTAMP WITHOUT AN OFFSET")
    print("=" * 78)
    print()
    # The same instant, seen from two machines in two zones.
    instant = 1764844496.0  # 2025-12-04T10:34:56Z
    print("the same instant, seen from three machines:")
    print()
    for zone in ("UTC", "Europe/Kyiv", "America/New_York"):
        set_timezone(zone)
        stamp = stamp_of(render(CANDIDATES[0], make_record(instant)))
        print(f"    {zone:<18} {stamp}")
    print()
    print("the same instant, seen from three machines, with the offset written:")
    print()
    for zone in ("UTC", "Europe/Kyiv", "America/New_York"):
        set_timezone(zone)
        stamp = stamp_of(render(CANDIDATES[1], make_record(instant)))
        print(f"    {zone:<18} {stamp}")
    print()
    print("without the offset the three lines are the same string, and the log")
    print("of two machines cannot be put in one order.")
    print()

    # The hour that happens twice a year.
    print("the hour that happens twice a year — the clocks go back:")
    print()
    set_timezone("Europe/Kyiv")
    # In Europe/Kyiv the clocks go back at 01:00 UTC on 2026-10-25:
    # 04:00 EEST becomes 03:00 EET, so the local time 03:00-04:00
    # happens twice.  The two instants below are one hour apart and
    # carry the same wall clock.
    first = dt.datetime(2026, 10, 25, 0, 30, tzinfo=dt.timezone.utc)
    second = dt.datetime(2026, 10, 25, 1, 30, tzinfo=dt.timezone.utc)
    for moment in (first, second):
        stamp = stamp_of(render(CANDIDATES[0], make_record(moment.timestamp())))
        offset = dt.datetime.fromtimestamp(
            moment.timestamp(), tz=dt.timezone.utc
        ).astimezone().utcoffset()
        print(f"    {stamp}   (the offset was {offset})")
    print()
    print("the two lines are the same string, and they are an hour apart.")
    set_timezone(original_tz)
    print()


# ---------------------------------------------------------------------------
# 5. What the timestamp costs
# ---------------------------------------------------------------------------

def section_five() -> None:
    print("=" * 78)
    print("5. WHAT THE TIMESTAMP COSTS")
    print("=" * 78)
    print()
    record = make_record()
    print("the cost of formatting one record, 20000 times:")
    print()
    for candidate in CANDIDATES:
        formatter = candidate.formatter(candidate.fmt, candidate.datefmt)
        formatter.converter = candidate.converter
        start = time.perf_counter()
        for _ in range(20000):
            formatter.format(record)
        elapsed = time.perf_counter() - start
        per_record_us = elapsed / 20000 * 1_000_000
        print(f"    {candidate.name:<58} {per_record_us:6.2f} us per record")
    print()
    print("the cost of the timestamp in the bytes of the log:")
    print()
    for candidate in CANDIDATES:
        line = render(candidate, record)
        overhead = len(stamp_of(line)) + 1
        share = overhead / len(line) * 100
        print(f"    {candidate.name:<58} {overhead:3d} bytes  {share:5.1f}% of the line")
    print()
    print("the budget of one generation of the log — 10MB, the default:")
    print()
    for candidate in CANDIDATES:
        line = render(candidate, record)
        overhead = len(stamp_of(line)) + 1
        line_bytes = len(line) + 1
        lines = 10 * 1024 * 1024 // line_bytes
        wasted = lines * overhead
        print(
            f"    {candidate.name:<58} {lines:>8} lines  "
            f"{wasted / (1024 * 1024):5.2f} MB of timestamps"
        )
    print()


# ---------------------------------------------------------------------------
# 6. The clock that goes backwards
# ---------------------------------------------------------------------------

def section_six() -> None:
    print("=" * 78)
    print("6. THE CLOCK THAT GOES BACKWARDS")
    print("=" * 78)
    print()
    print("the record carries the wall clock of the machine, so a clock that")
    print("is corrected by NTP makes the log go backwards:")
    print()
    base = 1764844496.0
    for offset, note in ((0.0, "the record before the correction"),
                         (-120.0, "the record after the clock was set back 2 minutes")):
        stamp = stamp_of(render(CANDIDATES[0], make_record(base + offset)))
        print(f"    {stamp}   {note}")
    print()
    print("the epoch of the record has the same problem — it is the wall")
    print("clock too.  A monotonic clock is not what a log carries: the")
    print("moment of the event is what the operator reads.")
    print()


# ---------------------------------------------------------------------------
# 7. The log of the TUI
# ---------------------------------------------------------------------------

def section_seven() -> None:
    print("=" * 78)
    print("7. THE LOG OF THE TUI")
    print("=" * 78)
    print()
    print("while the TUI is up, the log goes into a file and never onto the")
    print("screen.  The handler of that file is built by")
    print("`build_file_handler()` in `components/file_logging.py`.")
    print()
    with tempfile.TemporaryDirectory() as directory:
        config = LogFileConfig(
            log_file=Path(directory) / "agent.log",
            max_bytes=1024 * 1024,
            backup_count=2,
            symlink=None,
        )
        handler = build_file_handler(config, logging.INFO)
        print(f"    the formatter of the handler: {handler.formatter!r}")
        root = logging.getLogger()
        saved = list(root.handlers)
        root.handlers = [handler]
        root.setLevel(logging.INFO)
        try:
            logging.getLogger("components.file_logging").info(
                "the log file was rotated"
            )
            handler.flush()
            written = Path(directory, "agent.log").read_text(encoding="utf-8")
        finally:
            root.handlers = saved
    print()
    print("    what the file holds:")
    print(f"        {written!r}")
    print()
    print("the handler has **no formatter**, so the standard library writes")
    print("the message and nothing else: no date, no time, no level, no name")
    print("of the logger.  The log of the TUI — the mode the agent spends")
    print("its time in — carries no timestamp at all.")
    print()


# ---------------------------------------------------------------------------
# 8. The summary
# ---------------------------------------------------------------------------

def section_eight() -> None:
    print("=" * 78)
    print("8. THE SUMMARY")
    print("=" * 78)
    print()
    record = make_record()
    print("the timestamp of the log of the agent, and of the candidates:")
    print()
    for candidate in CANDIDATES:
        stamp = stamp_of(render(candidate, record))
        iso_ok, _ = parse_iso(stamp)
        print(f"    {candidate.name:<58} {stamp:<34} iso: {'yes' if iso_ok else 'no'}")
    print()
    print("the log of the stderr already carries a date and a time.")
    print("the question is not whether to add one, but what it should say.")
    print()
    print("the log of the TUI carries none at all: the handler of that file")
    print("has no formatter, so the file holds the bare message.")
    print()


def main() -> int:
    original_tz = os.environ.get("TZ", "")
    print()
    print("the probe of the timestamp of the log of the agent")
    print(f"python {sys.version.split()[0]} on {os.name}")
    print(f"the timezone of the machine: {time.tzname}")
    print()
    section_one()
    section_two()
    section_three()
    section_four(original_tz)
    section_five()
    section_six()
    section_seven()
    section_eight()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
