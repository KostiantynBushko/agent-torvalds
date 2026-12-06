"""
File logging for the Torvalds agent — a rotating log file with a pointer
to the file with the highest number.

The operator asked for it on 2026-10-27:

    *"I want be able to redirect logging into file, this solution must have
    a posibility to rotare log when reaching current log file predefined
    size. Inside directory we must have soft link to current log file the
    files"*

Three requirements, one directory:

1.  the logging goes into a **file**;
2.  the file is **rotated** when it reaches a **predefined size**;
3.  the directory holds a **pointer to the current log file**, next to the
    rotated ones.

This module is the implementation of that request.  It is the **standard
library only** — ``logging``, ``logging.handlers``, ``os``, ``pathlib`` —
and it is self-contained, so it can be imported by either orchestrator
and copied into a temporary directory by the verification harness.

The design
----------

The rotation is **upwards**: the file that is written is the one with the
**highest** number, and a rollover creates the file with the **next**
number.  The standard handler numbers the generations the other way
round — it renames the live file to ``agent.log.1`` and shifts the rest
up, so the *highest* number is the *oldest* file and the live file is the
one without a number.  Here the number of a file says how recent it is,
and the pointer always names the file with the highest number::

    agent.log -> agent.log.4
    agent.log.1
    agent.log.2
    agent.log.3
    agent.log.4

The **pointer** is the log file path itself: ``agent.log`` is a symlink
to the file with the highest number, so the path the operator named
always leads to the log that is being written.  ``--log-symlink`` gives
the pointer a **second** name, for the operator who wants one of their
own next to it.

The agent writes **through** the pointer, so the path it writes to never
changes — the pointer is re-pointed at the new file and the stream is
reopened.

A filesystem that cannot hold a symlink (Windows without the symlink
privilege, some network mounts) **degrades**: the base path holds the log
itself and the generations are numbered the way the previous version
numbered them.  The path the operator named keeps working — the pointer is
a convenience, the log is not.

The subclass adds the two things the standard handler does not have:

*   **the pointer** to the file with the highest number, and
*   **the file mode** — ``0600``, because the standard handler creates
    the file with ``0666 & ~umask`` (``0664`` on this machine), and a log
    of this agent carries the system prompt, the user's requests, the
    tool output and the model's answers.

What degrades and what does not
--------------------------------

The project's rule is that a missing feature **degrades** — it does not
take the agent down:

| Failure | What happens |
|---|---|
| The log directory cannot be created | A warning, the stderr logging continues, the agent boots. |
| The log file cannot be opened | A warning, the stderr logging continues, the agent boots. |
| The pointer cannot be created (Windows without the symlink privilege, a filesystem without symlinks) | A warning, the file logging continues **at the path the operator named**: the base path holds the log itself and the generations are numbered the way the previous version numbered them. |
| The size cannot be parsed | The agent **stops** with the message. A typo is not a degradation: a log that never rotates is the exact failure this feature exists to prevent. |
| ``--log-max-files 0`` | The agent **stops** with the message. Zero generations means no rotation at all, and the file grows until the disk is full. |

The file logging is **off by default**.  The agent's behaviour does not
change until the operator asks for it, and a file that nobody asked for
is a file nobody cleans up.  When it is on, the file is a **tee**: the
stderr handler stays, so the operator still sees the output in the
terminal and the file carries the history.

Usage
-----

::

    from components.file_logging import (
        add_logging_arguments,
        build_file_handler,
        resolve_config,
    )

    # in parse_args():
    add_logging_arguments(parser)

    # in main(), after the arguments are parsed:
    config = resolve_config(
        log_file=args.log_file,
        log_dir=args.log_dir,
        max_size=args.log_max_size,
        max_files=args.log_max_files,
        symlink=args.log_symlink,
    )
    handler = build_file_handler(config, level)   # None when it degrades

Category: Infrastructure / Logging
Retriever Keywords: logging, file, rotate, rotation, symlink, log file,
                    rotating file handler, logrotate, stdout, stderr
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

__all__ = [
    "DEFAULT_LOG_DIR",
    "DEFAULT_MAX_FILES",
    "DEFAULT_MAX_SIZE",
    "DEFAULT_TIMESTAMP",
    "ENV_LOG_DIR",
    "ENV_LOG_FILE",
    "ENV_LOG_MAX_FILES",
    "ENV_LOG_MAX_SIZE",
    "ENV_LOG_SYMLINK",
    "ENV_LOG_TIMESTAMP",
    "LOG_DATE_FORMAT",
    "LOG_DATE_FORMAT_UTC",
    "LOG_FORMAT",
    "LOG_FORMAT_EPOCH",
    "LOG_FORMAT_NO_TIMESTAMP",
    "LogFileConfig",
    "SIZE_UNITS",
    "SymlinkedRotatingFileHandler",
    "TIMESTAMP_CHOICES",
    "TIMESTAMP_EPOCH",
    "TIMESTAMP_LOCAL",
    "TIMESTAMP_NONE",
    "TIMESTAMP_UTC",
    "add_logging_arguments",
    "build_file_handler",
    "build_formatter",
    "default_symlink_path",
    "install_file_logging",
    "parse_size",
    "positive_int",
    "resolve_config",
    "resolve_timestamp",
    "size_argument",
    "timestamp_argument",
]


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The configuration surface
# ---------------------------------------------------------------------------

#: The directory that holds the log, the symlink and the rotated files.
#: It follows the convention the project already uses — ``~/.torvalds/``
#: for the chat history, ``~/.cache/torvalds/`` for the cache — and it is
#: **not** the working tree: the agent runs from wherever it is started.
DEFAULT_LOG_DIR = "~/.torvalds/logs"

#: The size at which the log is rotated.
DEFAULT_MAX_SIZE = "10MB"

#: How many generations are kept next to the live log file.
DEFAULT_MAX_FILES = 5

#: The environment variables.  They matter for the runs the agent does
#: not start itself — a ``systemd`` unit, a ``supervisord`` program, a
#: shell profile.  The flag wins over the environment.
ENV_LOG_FILE = "TORVALDS_LOG_FILE"
ENV_LOG_DIR = "TORVALDS_LOG_DIR"
ENV_LOG_MAX_SIZE = "TORVALDS_LOG_MAX_SIZE"
ENV_LOG_MAX_FILES = "TORVALDS_LOG_MAX_FILES"
ENV_LOG_SYMLINK = "TORVALDS_LOG_SYMLINK"

#: The environment variable of the timestamp of the log.
ENV_LOG_TIMESTAMP = "TORVALDS_LOG_TIMESTAMP"


# ---------------------------------------------------------------------------
# The timestamp of the log
# ---------------------------------------------------------------------------

#: The ways the timestamp of the log can be written.
TIMESTAMP_LOCAL = "local"
TIMESTAMP_UTC = "utc"
TIMESTAMP_EPOCH = "epoch"
TIMESTAMP_NONE = "none"

#: The values the operator may write.
TIMESTAMP_CHOICES = (
    TIMESTAMP_LOCAL,
    TIMESTAMP_UTC,
    TIMESTAMP_EPOCH,
    TIMESTAMP_NONE,
)

#: The way the timestamp is written when nobody asked for another one.
DEFAULT_TIMESTAMP = TIMESTAMP_LOCAL

#: The format of the line of the log.
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

#: The format of the line when the timestamp is the epoch.
LOG_FORMAT_EPOCH = "%(created)f [%(levelname)s] %(name)s: %(message)s"

#: The format of the line when the operator asked for no timestamp.
LOG_FORMAT_NO_TIMESTAMP = "[%(levelname)s] %(name)s: %(message)s"

#: The date format of the timestamp: **ISO 8601**, in the local time of
#: the machine, **with the offset**.  The offset is what makes the
#: timestamp unambiguous — without it the same instant is three different
#: strings on three machines, and the hour that happens twice a year is
#: written twice with the same string.
LOG_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S%z"

#: The date format of the timestamp in UTC.
LOG_DATE_FORMAT_UTC = "%Y-%m-%dT%H:%M:%SZ"


# ---------------------------------------------------------------------------
# The size limit
# ---------------------------------------------------------------------------

#: The units the operator may write in the command line.
SIZE_UNITS: dict[str, int] = {
    "": 1,
    "B": 1,
    "K": 1024,
    "KB": 1024,
    "M": 1024 ** 2,
    "MB": 1024 ** 2,
    "G": 1024 ** 3,
    "GB": 1024 ** 3,
}


def parse_size(value: str | int) -> int:
    """Parse a human size — ``10MB``, ``512K``, ``1G`` — into bytes.

    A plain number is a number of bytes.  An unknown unit is a **typo**,
    and a typo must be reported rather than silently ignored: a log that
    never rotates because the size was not understood is the exact failure
    this feature exists to prevent.

    Args:
        value: The size as the operator wrote it, or a number of bytes.

    Returns:
        The size in bytes.

    Raises:
        ValueError: The size is empty, carries no number, carries an
            unknown unit, or is not greater than zero.
    """
    if isinstance(value, bool):  # bool is an int — and it is never a size
        raise ValueError(f"the size is not a number: {value!r}")
    if isinstance(value, int):
        if value <= 0:
            raise ValueError(f"the size must be greater than zero: {value}")
        return value

    text = str(value).strip().upper()
    if not text:
        raise ValueError("the size is empty")

    # Split the number from the unit.
    index = 0
    while index < len(text) and (text[index].isdigit() or text[index] == "."):
        index += 1
    number, unit = text[:index], text[index:].strip()

    if not number:
        raise ValueError(f"the size has no number in it: {value!r}")
    if unit not in SIZE_UNITS:
        raise ValueError(
            f"unknown size unit {unit!r} in {value!r} — use B, KB, MB or GB"
        )

    size = int(float(number) * SIZE_UNITS[unit])
    if size <= 0:
        raise ValueError(f"the size must be greater than zero: {value!r}")
    return size


def size_argument(value: str) -> int:
    """The ``argparse`` type of ``--log-max-size``.

    It turns the :class:`ValueError` of :func:`parse_size` into the
    ``ArgumentTypeError`` that ``argparse`` reports as a usage error, so
    a typo stops the agent with a message instead of a traceback.
    """
    try:
        return parse_size(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def positive_int(value: str | int) -> int:
    """Parse a number that must be at least one.

    Zero generations would disable the rotation entirely — the handler
    would reopen the same file in append mode and it would grow until the
    disk is full.  Zero is therefore **refused**, not accepted.
    """
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"not a number: {value!r}") from exc
    if number < 1:
        raise ValueError(
            f"the number of log files must be at least 1 — {number} would "
            f"disable the rotation"
        )
    return number


def positive_int_argument(value: str) -> int:
    """The ``argparse`` type of ``--log-max-files``."""
    try:
        return positive_int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


# ---------------------------------------------------------------------------
# The timestamp
# ---------------------------------------------------------------------------

def build_formatter(timestamp: str = DEFAULT_TIMESTAMP) -> logging.Formatter:
    """Build the formatter of the line of the log.

    The four ways the timestamp can be written:

    ==========  ==========================================
    ``local``   ISO 8601, the local time, with the offset
    ``utc``     ISO 8601, UTC, with the ``Z``
    ``epoch``   the seconds since the epoch
    ``none``    no timestamp at all
    ==========  ==========================================

    The formatter is built **here**, and not in the orchestrators, for
    two reasons: the two orchestrators cannot drift apart, and the
    handler of the file of the TUI carries the same line as the stderr.

    The measurement behind the default is in
    ``investigate/log-timestamp/``.
    """
    if timestamp == TIMESTAMP_NONE:
        return logging.Formatter(LOG_FORMAT_NO_TIMESTAMP)
    if timestamp == TIMESTAMP_EPOCH:
        return logging.Formatter(LOG_FORMAT_EPOCH)
    if timestamp == TIMESTAMP_UTC:
        formatter = logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT_UTC)
        # The converter is a class attribute of the formatter, and
        # ``basicConfig()`` has no argument for it — the UTC timestamp
        # needs a formatter of its own.
        formatter.converter = time.gmtime
        return formatter
    return logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT)


def resolve_timestamp(
    timestamp: str | None = None,
    environ: Optional[Mapping[str, str]] = None,
) -> str:
    """Resolve the way the timestamp of the log is written.

    The **flag wins over the environment**, and the environment wins over
    the default — the same order every other setting of the log uses.

    A value that is not one of the four **degrades** to the default: the
    timestamp is how the log *looks*, and a log that does not look the
    way the operator asked for is better than an agent that does not
    start.  The degradation is reported, so the operator sees it in the
    log itself.

    Args:
        timestamp: The value the operator wrote, or ``None`` to read the
            environment.
        environ: The environment to read.  Defaults to ``os.environ``.

    Returns:
        One of :data:`TIMESTAMP_CHOICES`.
    """
    env = os.environ if environ is None else environ
    raw = timestamp if timestamp is not None else env.get(ENV_LOG_TIMESTAMP)
    if raw is None or not str(raw).strip():
        return DEFAULT_TIMESTAMP
    text = str(raw).strip().lower()
    if text not in TIMESTAMP_CHOICES:
        logger.warning(
            "The timestamp %r is not one of %s — the log writes the "
            "timestamp of the local time with the offset.",
            raw,
            ", ".join(TIMESTAMP_CHOICES),
        )
        return DEFAULT_TIMESTAMP
    return text


def timestamp_argument(value: str) -> str:
    """The ``argparse`` type of ``--log-timestamp``.

    A value that is not one of the four is a **typo**, and a typo in the
    command line is reported by ``argparse`` as a usage error.
    """
    text = str(value).strip().lower()
    if text not in TIMESTAMP_CHOICES:
        raise argparse.ArgumentTypeError(
            f"unknown timestamp {value!r} — use {', '.join(TIMESTAMP_CHOICES)}"
        )
    return text


# ---------------------------------------------------------------------------
# The handler
# ---------------------------------------------------------------------------

class SymlinkedRotatingFileHandler(logging.handlers.RotatingFileHandler):
    """A rotating file handler whose pointer names the file with the highest number.

    The rotation runs **upwards**.  The standard handler numbers the
    generations the other way round: it renames the live file to
    ``agent.log.1`` and shifts the rest up, so the *highest* number is the
    *oldest* file and the live file is the one without a number.  Here the
    live file is the one with the **highest** number, a rollover creates the
    file with the next number instead of renaming the live one away, and the
    pointer always names the file with the highest number.

    The agent writes **through** the pointer, so the path it writes to never
    changes — the pointer is re-pointed at the new file and the stream is
    reopened.  The directory reads::

        agent.log -> agent.log.4
        agent.log.1
        agent.log.2
        agent.log.3
        agent.log.4

    The number of a file therefore says how recent it is.
    """

    #: The log file is private.  It carries the prompts, the tool output
    #: and the model answers, so it must not be world-readable — and the
    #: umask of the shell that started the agent is not ours to trust.
    FILE_MODE = 0o600

    def __init__(
        self,
        filename: str,
        max_bytes: int = 10 * 1024 * 1024,
        backup_count: int = 5,
        symlink_path: str | None = None,
        encoding: str = "utf-8",
    ) -> None:
        #: The base of the family — the generations are ``<base>.1`` …
        #: ``<base>.N``, and the file with the highest number is the one
        #: that is written.  The base is the **pointer**: a symlink to
        #: that file.
        self._base = os.path.abspath(filename)
        #: A **second** name for the pointer, when the operator asked for
        #: one of their own.
        self._pointer = os.path.abspath(symlink_path) if symlink_path else None
        #: The number of the file that is written now.
        self._generation = 0
        self._symlink_reported = False
        #: Whether the log directory can hold a symlink.  When it cannot,
        #: the base path holds the log itself and the generations are
        #: numbered the way the previous version numbered them — the
        #: operator's path keeps working, which is the whole point of
        #: the degradation.
        self._degraded = not self._symlinks_supported()
        super().__init__(
            filename,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding=encoding,
            # The file is opened by this class, after the pointer is in
            # place — the standard handler would create a plain file at
            # the path of the pointer.
            delay=True,
        )
        #: The path of the pointer, for the callers that read it.
        self.symlink_path = str(self._base)
        self._adopt()
        self.stream = self._open()
        self.delay = False

    # -- the pointer, or the lack of it --------------------------------------

    def _symlinks_supported(self) -> bool:
        """Whether the log directory can hold a symlink.

        The pointer is a symlink, and a filesystem that cannot hold one
        (Windows without the symlink privilege, some network mounts) must
        not take the agent down.  The question is asked **once**, with a
        link at a temporary name that is removed right away.
        """
        directory = os.path.dirname(self._base) or "."
        probe = os.path.join(
            directory,
            f".{os.path.basename(self._base)}.probe.{os.getpid()}",
        )
        try:
            os.symlink("probe", probe)
        except (OSError, NotImplementedError):
            return False
        try:
            os.remove(probe)
        except OSError:
            pass
        return True

    # -- the generations ----------------------------------------------------

    def _generation_path(self, number: int) -> str:
        """The path of the generation with that number."""
        return f"{self._base}.{number}"

    def _live_path(self) -> str:
        """The path of the file that is written now."""
        return self._generation_path(self._generation)

    @property
    def live_path(self) -> str:
        """The path of the file that is written now — for the callers that read it."""
        if self._degraded:
            return self._base
        return self._live_path()

    def _generation_numbers(self) -> list[int]:
        """The numbers of the generations that are in the directory."""
        directory = os.path.dirname(self._base) or "."
        prefix = os.path.basename(self._base) + "."
        numbers = []
        try:
            entries = os.listdir(directory)
        except OSError:
            return []
        for entry in entries:
            if not entry.startswith(prefix):
                continue
            suffix = entry[len(prefix):]
            if suffix.isdigit():
                numbers.append(int(suffix))
        return sorted(numbers)

    def _create_generation(self, number: int) -> None:
        """Create an empty generation file and make it private."""
        path = self._generation_path(number)
        try:
            # The mode is given to the open, so the file is never readable
            # by another account — not even for the moment between the
            # creation and the chmod.
            handle = os.open(
                path,
                os.O_WRONLY | os.O_CREAT | os.O_APPEND,
                self.FILE_MODE,
            )
            os.close(handle)
            os.chmod(path, self.FILE_MODE)
        except OSError:
            # A file that cannot be created is reported by the open that
            # follows — the logging degrades, it does not stop.
            pass

    def _prune(self) -> None:
        """Keep the number of generations the operator asked for.

        The file with the highest number is the one that is written, so
        the oldest generations are the ones that go.  The count is the
        number of **numbered** files: the live one is a generation too,
        so ``backupCount`` files are kept and the highest of them is the
        one that is written.
        """
        numbers = self._generation_numbers()
        excess = len(numbers) - self.backupCount
        if excess <= 0:
            return
        for number in numbers[:excess]:
            try:
                os.remove(self._generation_path(number))
            except OSError:
                pass

    # -- taking over the directory ------------------------------------------

    def _adopt(self) -> None:
        """Take over the directory: find the newest generation and point at it."""
        self._check_base()
        if self._degraded:
            # The pointer cannot be created: the base path holds the log
            # itself, and the layout is the one of the previous version.
            # The directory is **not** migrated — it is already the layout
            # the degraded mode uses.
            self._report_degradation(
                f"the log directory {os.path.dirname(self._base)} cannot hold "
                f"a symlink — the log stays at {self._base} and the "
                f"generations are numbered the way the previous version "
                f"numbered them"
            )
            return
        self._migrate()
        numbers = self._generation_numbers()
        self._generation = numbers[-1] if numbers else 0
        if self._generation == 0:
            self._generation = 1
            self._create_generation(1)
        self.refresh_symlink()
        self._prune()

    def _check_base(self) -> None:
        """Refuse a base path that cannot hold the family.

        The base is the pointer, so it is either absent, a symlink or a
        plain file — the plain file being the layout of the previous
        version, which the migration takes over.  Anything else (a
        directory, say) is a broken setup, and the file logging degrades
        rather than writing the log somewhere else.
        """
        if os.path.islink(self._base):
            return
        if os.path.exists(self._base) and not os.path.isfile(self._base):
            raise OSError(
                f"{self._base} is not a file — the log cannot be written there"
            )

    def _migrate(self) -> None:
        """Move a directory of the old layout into the new one.

        The old layout wrote the live file to the base path and numbered
        the generations the other way round: ``agent.log.1`` was the
        newest of the rotated files and ``agent.log.4`` the oldest.  The
        new layout numbers them the other way, so the files are renamed
        once — the content is not touched.

        The rename goes through a **staging directory** whose name
        carries the number of the generations.  A run that dies halfway
        leaves the directory behind, and the next run finishes the job
        from it: the count is in the name, so the mapping is known
        without guessing.
        """
        staging = self._staging_dir()
        if staging is not None:
            # A previous run was interrupted — finish its work.
            self._place_migrated(staging)
            return

        if not (os.path.isfile(self._base) and not os.path.islink(self._base)):
            return

        numbers = self._generation_numbers()
        count = len(numbers)
        staging = f"{self._base}.migrating.{count}"
        try:
            os.mkdir(staging)
        except OSError:
            # The directory cannot be created — the migration is skipped
            # and the logging continues on the old layout.
            return

        # Move every file of the old layout into the staging directory,
        # so the names of the new layout are free.
        self._stage(self._base, os.path.join(staging, "live"))
        for number in numbers:
            self._stage(
                self._generation_path(number),
                os.path.join(staging, f"generation.{number}"),
            )
        self._place_migrated(staging)

    def _staging_dir(self) -> Optional[str]:
        """The staging directory of an interrupted migration, if there is one."""
        directory = os.path.dirname(self._base) or "."
        prefix = os.path.basename(self._base) + ".migrating."
        try:
            entries = os.listdir(directory)
        except OSError:
            return None
        for entry in sorted(entries):
            if entry.startswith(prefix) and entry[len(prefix):].isdigit():
                return os.path.join(directory, entry)
        return None

    def _stage(self, source: str, destination: str) -> None:
        """Move one file into the staging directory — once."""
        try:
            if os.path.exists(destination):
                # Already staged by an interrupted run.
                return
            os.replace(source, destination)
        except OSError:
            pass

    def _place_migrated(self, staging: str) -> None:
        """Give the staged files the names of the new layout."""
        count = int(staging.rsplit(".", 1)[-1])
        try:
            entries = os.listdir(staging)
        except OSError:
            return
        for entry in entries:
            if entry == "live":
                # The old live file held the newest records: it becomes
                # the highest number.
                target = self._generation_path(count + 1)
            elif entry.startswith("generation."):
                suffix = entry[len("generation."):]
                if not suffix.isdigit():
                    continue
                # The old generations were numbered the other way round:
                # the smallest old number was the newest of them.
                target = self._generation_path(count + 1 - int(suffix))
            else:
                continue
            self._stage(os.path.join(staging, entry), target)
        try:
            os.rmdir(staging)
        except OSError:
            pass

    # -- the file ----------------------------------------------------------

    def _write_target(self) -> str:
        """The path the agent writes through.

        It is the pointer when the pointer is in place, and the live file
        itself when it is not — the pointer is a convenience, the log is
        not.
        """
        if self._degraded:
            # There is no pointer at all: the base path holds the log.
            return self._base
        for link in self._pointer_paths():
            if os.path.islink(link):
                return link
        return self._live_path()

    def _open(self):
        """Open the log file and make it private.

        ``RotatingFileHandler`` creates the file with the default
        ``0666 & ~umask`` — on this machine ``0664``, so a log with the
        prompts in it is readable by every account on the box.  The mode
        is corrected here, on the first open and after every rollover.

        The file is opened **through the pointer**, so the agent always
        writes to the file the pointer names.
        """
        target = self._write_target()
        stream = open(
            target,
            self.mode,
            encoding=self.encoding,
            errors=self.errors,
        )
        try:
            os.chmod(target, self.FILE_MODE)
        except OSError:
            # A filesystem that does not support the mode is not a reason
            # to stop logging.
            pass
        return stream

    # -- the pointer -------------------------------------------------------

    def _pointer_paths(self) -> list[str]:
        """The paths that carry the pointer.

        The base of the family is the pointer itself — it is the path the
        operator named, and it always names the file with the highest
        number.  A pointer that was given a name of its own is a second
        name for the same file.
        """
        paths = [self._base]
        if self._pointer is not None and self._pointer != self._base:
            paths.append(self._pointer)
        return paths

    def refresh_symlink(self) -> bool:
        """(Re)create the pointer so it points at the file with the highest number.

        Returns ``True`` when the pointer is in place afterwards.  A
        failure is **reported, never raised**: a filesystem that cannot
        hold a symlink must not take the agent down.
        """
        if self._degraded:
            # There is no pointer to maintain.
            return False
        target = os.path.abspath(self._live_path())
        in_place = True
        for link in self._pointer_paths():
            in_place = self._point_link(link, target) and in_place
        return in_place

    def _point_link(self, link: str, target: str) -> bool:
        """Point one link at the target, and say whether it worked."""
        try:
            if os.path.islink(link):
                # Already points where it should — nothing to do.
                if os.readlink(link) == target:
                    return True
            elif os.path.exists(link):
                # A real file sits where the symlink should be.  It is not
                # ours to destroy.
                self._report_symlink_problem(
                    f"{link} exists and is not a symlink — the pointer was left alone"
                )
                return False

            # Build the new link beside the old one and move it into place:
            # os.replace() swaps the link atomically, so a reader never sees
            # a half-written link.
            tmp = f"{link}.tmp.{os.getpid()}"
            if os.path.lexists(tmp):
                os.remove(tmp)
            os.symlink(target, tmp)
            os.replace(tmp, link)
            return True
        except (OSError, NotImplementedError) as exc:
            self._report_symlink_problem(
                f"the symlink {link} could not be created ({exc})"
            )
            return False

    def _report_symlink_problem(self, message: str) -> None:
        """Warn about a pointer that cannot be maintained — once.

        The warning is written to the log itself, so it is reported once
        per handler: a rollover that happens every ten megabytes must
        not fill the log with the same line.
        """
        self._report_once(
            f"{message} — the file logging continues without it."
        )

    def _report_degradation(self, message: str) -> None:
        """Warn about the layout that had to be chosen — once.

        The warning is written to the log itself, so it is reported once
        per handler.
        """
        self._report_once(message)

    def _report_once(self, message: str) -> None:
        """Write one warning — the first one only."""
        if self._symlink_reported:
            return
        self._symlink_reported = True
        logger.warning("%s", message)

    def doRollover(self) -> None:
        """Rotate upwards: create the file with the next number and point at it."""
        if self._degraded:
            # The pointer could not be created: the base path holds the
            # log, and the generations are numbered the way the previous
            # version numbered them.
            super().doRollover()
            return
        if self.stream:
            self.stream.close()
            self.stream = None
        self._generation += 1
        self._create_generation(self._generation)
        self.refresh_symlink()
        self.stream = self._open()
        self._prune()

    # -- the record --------------------------------------------------------

    def emit(self, record: logging.LogRecord) -> None:
        """Write the record.

        Split out from the base class so the drift harness has one place
        to break when it proves that the invariant catches a record that
        is swallowed.
        """
        super().emit(record)


# ---------------------------------------------------------------------------
# The configuration
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LogFileConfig:
    """The resolved configuration of the file logging.

    It is resolved **once**, after the command line is parsed, and handed
    to the logging configuration as one object — the configuration is
    called twice in each orchestrator (once at module level, once after
    the arguments are parsed) and the second call replaces the handlers
    of the first, so the file handler must be built by the call that
    knows the flags.
    """

    #: The base of the family — the generations are ``<log_file>.1`` …
    #: ``<log_file>.N``, and the file with the highest number is the one
    #: that is written.  It is the pointer as well: a symlink to that
    #: file.
    log_file: Path

    #: The size at which the file is rotated.
    max_bytes: int

    #: How many generations are kept next to the live file.
    backup_count: int

    #: A **second** name for the pointer, when the operator asked for one
    #: of their own.  The log file path is the pointer as well, and it
    #: always names the file with the highest number.  ``None`` when the
    #: operator asked for no second name.
    symlink: Optional[Path] = None


def default_symlink_path(log_file: Path) -> Path:
    """The default name of the pointer: the log file path itself.

    The pointer names the file with the highest number, and the log file
    path is the name the operator already knows — so the pointer sits
    there and the generations are numbered next to it::

        agent.log -> agent.log.4
        agent.log.1
        agent.log.2
        agent.log.3
        agent.log.4

    A pointer that was given a name of its own is a **second** name for
    the same file; the log file path stays a pointer either way.
    """
    return log_file


def resolve_config(
    log_file: str | None = None,
    log_dir: str | None = None,
    max_size: str | int | None = None,
    max_files: str | int | None = None,
    symlink: str | None = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Optional[LogFileConfig]:
    """Resolve the file-logging configuration from the flags and the environment.

    The **flag wins over the environment**, and the environment wins over
    the default — the same order ``components/ollama_config.py`` uses
    for ``TORVALDS_OLLAMA_HOST``.

    Args:
        log_file: The log file.  A bare name goes into the log directory.
        log_dir: The directory that holds the log, the symlink and the
            rotated files.
        max_size: The size at which the log is rotated (``10MB``).
        max_files: How many generations are kept.
        symlink: The name of a **second** pointer.  A bare name goes
            next to the log file.  The default is the log file path
            itself, and the word ``none`` asks for no second name.
        environ: The environment to read.  Defaults to ``os.environ``.

    Returns:
        The resolved configuration, or ``None`` when the file logging is
        **off** — which is the default.

    Raises:
        ValueError: The size or the number of files is not usable.  These
            are **not** degradations: they are typos, and a typo is
            reported rather than ignored.
    """
    env = os.environ if environ is None else environ

    # -- the file: the flag wins over the environment --------------------
    raw_file = log_file if log_file is not None else env.get(ENV_LOG_FILE)
    if raw_file is None or not str(raw_file).strip():
        # Off.  The agent logs to stderr exactly as it does today.
        return None

    # -- the directory ----------------------------------------------------
    raw_dir = log_dir if log_dir is not None else env.get(ENV_LOG_DIR)
    directory = (
        Path(str(raw_dir)).expanduser()
        if raw_dir and str(raw_dir).strip()
        else Path(DEFAULT_LOG_DIR).expanduser()
    )

    # -- the file itself --------------------------------------------------
    file_path = Path(str(raw_file)).expanduser()
    if not file_path.parent.parts:
        # A bare name goes into the log directory.
        file_path = directory / file_path
    elif not file_path.is_absolute():
        # A relative path with a directory in it is relative to the
        # working directory of the agent.
        file_path = Path(os.getcwd()) / file_path

    # -- the size ---------------------------------------------------------
    if max_size is None:
        raw_size = env.get(ENV_LOG_MAX_SIZE, DEFAULT_MAX_SIZE)
        max_bytes = parse_size(raw_size)
    elif isinstance(max_size, int) and not isinstance(max_size, bool):
        max_bytes = parse_size(max_size)
    else:
        max_bytes = parse_size(max_size)

    # -- the number of generations ----------------------------------------
    if max_files is None:
        raw_files = env.get(ENV_LOG_MAX_FILES, str(DEFAULT_MAX_FILES))
        backup_count = positive_int(raw_files)
    elif isinstance(max_files, int) and not isinstance(max_files, bool):
        backup_count = positive_int(max_files)
    else:
        backup_count = positive_int(max_files)

    # -- the symlink ------------------------------------------------------
    raw_symlink = symlink if symlink is not None else env.get(ENV_LOG_SYMLINK)
    if raw_symlink is None or not str(raw_symlink).strip():
        # The default: the log file path itself.  It is the pointer, and
        # the generations are numbered next to it.
        symlink_path: Optional[Path] = default_symlink_path(file_path)
    elif str(raw_symlink).strip().lower() == "none":
        # The operator asked for no second name.  It has to be said
        # explicitly: an empty variable is an unset variable, and it must
        # not silently take the name away.
        symlink_path = None
    else:
        candidate = Path(str(raw_symlink)).expanduser()
        if not candidate.parent.parts:
            candidate = file_path.parent / candidate
        symlink_path = candidate

    return LogFileConfig(
        log_file=file_path,
        max_bytes=max_bytes,
        backup_count=backup_count,
        symlink=symlink_path,
    )


def add_logging_arguments(
    parser: argparse.ArgumentParser,
    defaults: Optional[Mapping[str, str]] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> None:
    """Add the five file-logging flags to an argument parser.

    The flags follow the pattern the project already uses: the
    **environment variable** first, the **flag** second, the flag wins.
    The environment variable is read as the *default* of the argument, so
    ``argparse`` validates it with the same type as the flag — a typo in
    ``TORVALDS_LOG_MAX_SIZE`` stops the agent with the same message as a
    typo in ``--log-max-size``.

    Args:
        parser: The parser the flags are added to.
        defaults: The values the **configuration file** resolved, used as
            the default of the flags.  They are already resolved — the
            environment variable won over the file — so the parser only
            has to validate them, exactly as it validates the environment
            variable today.
        environ: The environment to read the defaults from.  Defaults to
            ``os.environ``.  An **empty** mapping means *no environment*:
            the defaults of the code stand, whatever the shell of the
            operator carries.  It is what lets a test check the default
            of the code instead of the default of the machine.
    """
    env = os.environ if environ is None else environ
    values = dict(defaults or {})

    parser.add_argument(
        "--log-file",
        type=str,
        default=None,
        help="Write the log into this file. A bare name goes into the log "
             f"directory ({DEFAULT_LOG_DIR}). The file logging is off when "
             "the flag is absent.",
    )
    parser.add_argument(
        "--log-dir",
        type=str,
        default=None,
        help=f"The directory that holds the log, the symlink and the rotated "
             f"files (default: {DEFAULT_LOG_DIR}).",
    )
    parser.add_argument(
        "--log-max-size",
        type=size_argument,
        default=values.get(
            "max_size", env.get(ENV_LOG_MAX_SIZE, DEFAULT_MAX_SIZE)
        ),
        help="The size at which the log is rotated (default: %(default)s). "
             "Units: B, KB, MB, GB.",
    )
    parser.add_argument(
        "--log-max-files",
        type=positive_int_argument,
        default=values.get(
            "max_files", env.get(ENV_LOG_MAX_FILES, str(DEFAULT_MAX_FILES))
        ),
        help="How many rotated generations are kept next to the live log "
             "file (default: %(default)s).",
    )
    parser.add_argument(
        "--log-symlink",
        type=str,
        default=None,
        help="A second name for the pointer to the file with the highest "
             "number (default: the log file path itself; 'none' asks for "
             "no second name).",
    )
    parser.add_argument(
        "--log-timestamp",
        type=timestamp_argument,
        default=resolve_timestamp(values.get("timestamp"), env),
        help="How the date and the time are written in the log (default: "
             "%(default)s). Options: local, utc, epoch, none.",
    )


# ---------------------------------------------------------------------------
# The wiring
# ---------------------------------------------------------------------------

def build_file_handler(
    config: Optional[LogFileConfig],
    level: int = logging.INFO,
    timestamp: str = DEFAULT_TIMESTAMP,
) -> Optional[SymlinkedRotatingFileHandler]:
    """Build the rotating file handler for a resolved configuration.

    The handler is **not** attached to the root logger here: the
    orchestrators manage the root logger themselves, and the second
    ``configure_logging()`` call replaces the handlers of the first.

    The handler carries the **formatter of the log line**.  Without it
    the standard library writes the message and nothing else — no date,
    no time, no level, no name of the logger — and the file of the TUI
    cannot be read at all.

    Returns ``None`` — with a warning — when the file logging cannot be
    set up.  The caller keeps the stderr handler, and the agent boots.
    """
    if config is None:
        return None

    try:
        config.log_file.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning(
            "The log directory %s could not be created (%s) — the logging "
            "stays on stderr.",
            config.log_file.parent,
            exc,
        )
        return None

    try:
        handler = SymlinkedRotatingFileHandler(
            str(config.log_file),
            max_bytes=config.max_bytes,
            backup_count=config.backup_count,
            symlink_path=str(config.symlink) if config.symlink else None,
        )
    except OSError as exc:
        logger.warning(
            "The log file %s could not be opened (%s) — the logging stays "
            "on stderr.",
            config.log_file,
            exc,
        )
        return None

    handler.setLevel(level)
    handler.setFormatter(build_formatter(timestamp))
    return handler


def install_file_logging(
    log_file: str,
    max_bytes: int = 10 * 1024 * 1024,
    backup_count: int = DEFAULT_MAX_FILES,
    symlink_path: str | None = None,
    level: int = logging.INFO,
    timestamp: str = DEFAULT_TIMESTAMP,
) -> Optional[SymlinkedRotatingFileHandler]:
    """Attach a rotating file handler to the root logger.

    The stderr handler is left alone: the file is a **tee**, not a
    replacement, so the operator still sees the output in the terminal.

    This is the convenience API — the orchestrators use
    :func:`build_file_handler` instead, because they hand the handler to
    ``logging.basicConfig()`` themselves.

    ``symlink_path`` is a **second** name for the pointer; the log file
    path is the pointer as well.
    """
    path = Path(str(log_file)).expanduser()
    config = LogFileConfig(
        log_file=path,
        max_bytes=max_bytes,
        backup_count=backup_count,
        symlink=(
            Path(str(symlink_path)).expanduser()
            if symlink_path
            else default_symlink_path(path)
        ),
    )
    handler = build_file_handler(config, level, timestamp)
    if handler is None:
        return None

    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(handler)
    return handler
