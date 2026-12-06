"""
Unit tests for the file logging — the rotating log file and the symlink.

The operator asked for it on 2026-10-27: the logging must be redirectable
into a file, the file must be rotated when it reaches a predefined size,
and the directory must hold a symlink to the current log file.

What is pinned here:

- the size parser — ``10MB`` works, ``10MBB`` is reported;
- the resolution — the flags win over the environment, and the file
  logging is **off** until it is asked for;
- the handler — the records reach the file, the file is private (0600),
  the rotation is real and bounded, and the pointer names the file with
  the **highest** number;
- the degradation — a directory that cannot be created, a file that
  cannot be opened and a symlink that cannot be created degrade the
  feature, they never take the agent down;
- the tee — the stderr handler stays.

Run with:
    pytest tests/test_file_logging.py -v
"""
import logging
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Ensure the repository root is on the path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from components.file_logging import (  # noqa: E402
    DEFAULT_LOG_DIR,
    DEFAULT_MAX_FILES,
    DEFAULT_MAX_SIZE,
    DEFAULT_TIMESTAMP,
    ENV_LOG_DIR,
    ENV_LOG_FILE,
    ENV_LOG_MAX_FILES,
    ENV_LOG_MAX_SIZE,
    ENV_LOG_SYMLINK,
    ENV_LOG_TIMESTAMP,
    LOG_DATE_FORMAT,
    TIMESTAMP_CHOICES,
    TIMESTAMP_EPOCH,
    TIMESTAMP_LOCAL,
    TIMESTAMP_NONE,
    TIMESTAMP_UTC,
    LogFileConfig,
    SymlinkedRotatingFileHandler,
    add_logging_arguments,
    build_file_handler,
    build_formatter,
    parse_size,
    positive_int,
    resolve_config,
    resolve_timestamp,
    size_argument,
    timestamp_argument,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _isolated_logger(name: str) -> logging.Logger:
    """A logger that writes nowhere but into the handler under test."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    return logger


def _write(logger: logging.Logger, count: int, text: str = "x" * 100) -> None:
    for i in range(count):
        logger.info("record %04d %s", i, text)


class TempDirCase(unittest.TestCase):
    """A test case with a temporary directory that is cleaned up."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="torvalds-file-logging-")
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)


# ---------------------------------------------------------------------------
# The size parser
# ---------------------------------------------------------------------------

class TestParseSize(unittest.TestCase):
    """L7 — the size limit is written the way an operator writes it."""

    def test_the_units(self):
        cases = {
            "10MB": 10 * 1024 * 1024,
            "512K": 512 * 1024,
            "1G": 1024 ** 3,
            "2048": 2048,
            "10MB ": 10 * 1024 * 1024,
            "10 MB": 10 * 1024 * 1024,
            "1.5MB": int(1.5 * 1024 * 1024),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_size(text), expected)

    def test_the_units_are_case_insensitive(self):
        self.assertEqual(parse_size("10mb"), 10 * 1024 * 1024)
        self.assertEqual(parse_size("10Mb"), 10 * 1024 * 1024)

    def test_an_unknown_unit_is_reported(self):
        with self.assertRaises(ValueError) as ctx:
            parse_size("10MBB")
        self.assertIn("MBB", str(ctx.exception))

    def test_an_empty_size_is_reported(self):
        with self.assertRaises(ValueError):
            parse_size("")

    def test_a_size_without_a_number_is_reported(self):
        with self.assertRaises(ValueError):
            parse_size("MB")

    def test_a_zero_size_is_reported(self):
        with self.assertRaises(ValueError):
            parse_size("0")
        with self.assertRaises(ValueError):
            parse_size(0)

    def test_a_negative_size_is_reported(self):
        with self.assertRaises(ValueError):
            parse_size(-1)

    def test_the_argparse_type_turns_the_error_into_a_usage_error(self):
        import argparse

        with self.assertRaises(argparse.ArgumentTypeError):
            size_argument("10MBB")

    def test_the_argparse_type_accepts_a_good_size(self):
        self.assertEqual(size_argument("10MB"), 10 * 1024 * 1024)


class TestPositiveInt(unittest.TestCase):
    """The number of generations must be at least one."""

    def test_zero_is_refused(self):
        with self.assertRaises(ValueError):
            positive_int(0)
        with self.assertRaises(ValueError):
            positive_int("0")

    def test_a_negative_number_is_refused(self):
        with self.assertRaises(ValueError):
            positive_int(-3)

    def test_a_number_is_accepted(self):
        self.assertEqual(positive_int("5"), 5)
        self.assertEqual(positive_int(1), 1)

    def test_a_non_number_is_refused(self):
        with self.assertRaises(ValueError):
            positive_int("five")


# ---------------------------------------------------------------------------
# The resolution
# ---------------------------------------------------------------------------

class TestResolveConfig(TempDirCase):
    """The flags win over the environment; the environment wins over the default."""

    def test_the_file_logging_is_off_by_default(self):
        self.assertIsNone(resolve_config(environ={}))

    def test_the_environment_turns_it_on(self):
        config = resolve_config(environ={ENV_LOG_FILE: "agent.log"})
        self.assertIsNotNone(config)
        self.assertEqual(config.log_file.name, "agent.log")

    def test_the_flag_turns_it_on(self):
        config = resolve_config(log_file="agent.log", environ={})
        self.assertIsNotNone(config)

    def test_the_flag_wins_over_the_environment(self):
        config = resolve_config(
            log_file="from-flag.log",
            environ={ENV_LOG_FILE: "from-env.log"},
        )
        self.assertEqual(config.log_file.name, "from-flag.log")

    def test_a_bare_name_goes_into_the_log_directory(self):
        config = resolve_config(
            log_file="agent.log", log_dir=str(self.tmp), environ={}
        )
        self.assertEqual(config.log_file, self.tmp / "agent.log")

    def test_the_log_directory_comes_from_the_environment(self):
        config = resolve_config(
            log_file="agent.log",
            environ={ENV_LOG_DIR: str(self.tmp)},
        )
        self.assertEqual(config.log_file, self.tmp / "agent.log")

    def test_the_flag_wins_over_the_environment_for_the_directory(self):
        config = resolve_config(
            log_file="agent.log",
            log_dir=str(self.tmp),
            environ={ENV_LOG_DIR: "/somewhere/else"},
        )
        self.assertEqual(config.log_file, self.tmp / "agent.log")

    def test_a_path_with_a_directory_is_used_as_given(self):
        target = self.tmp / "elsewhere" / "agent.log"
        config = resolve_config(log_file=str(target), environ={})
        self.assertEqual(config.log_file, target)

    def test_the_default_pointer_is_the_log_file_itself(self):
        """The pointer is the log file path — the name the operator knows."""
        config = resolve_config(
            log_file="agent.log", log_dir=str(self.tmp), environ={}
        )
        self.assertEqual(config.symlink, self.tmp / "agent.log")

    def test_a_named_symlink_sits_next_to_the_log_file(self):
        config = resolve_config(
            log_file="agent.log",
            log_dir=str(self.tmp),
            symlink="current.log",
            environ={},
        )
        self.assertEqual(config.symlink, self.tmp / "current.log")

    def test_the_symlink_comes_from_the_environment(self):
        config = resolve_config(
            log_file="agent.log",
            log_dir=str(self.tmp),
            environ={ENV_LOG_SYMLINK: "pointer.log"},
        )
        self.assertEqual(config.symlink, self.tmp / "pointer.log")

    def test_the_flag_wins_over_the_environment_for_the_symlink(self):
        config = resolve_config(
            log_file="agent.log",
            log_dir=str(self.tmp),
            symlink="from-flag.log",
            environ={ENV_LOG_SYMLINK: "from-env.log"},
        )
        self.assertEqual(config.symlink, self.tmp / "from-flag.log")

    def test_the_default_size_and_the_default_number_of_generations(self):
        config = resolve_config(log_file="agent.log", environ={})
        self.assertEqual(config.max_bytes, parse_size(DEFAULT_MAX_SIZE))
        self.assertEqual(config.backup_count, DEFAULT_MAX_FILES)

    def test_the_environment_sets_the_size(self):
        config = resolve_config(
            log_file="agent.log", environ={ENV_LOG_MAX_SIZE: "2MB"}
        )
        self.assertEqual(config.max_bytes, 2 * 1024 * 1024)

    def test_the_environment_sets_the_number_of_generations(self):
        config = resolve_config(
            log_file="agent.log", environ={ENV_LOG_MAX_FILES: "3"}
        )
        self.assertEqual(config.backup_count, 3)

    def test_a_bad_size_in_the_environment_is_reported(self):
        with self.assertRaises(ValueError):
            resolve_config(
                log_file="agent.log", environ={ENV_LOG_MAX_SIZE: "10MBB"}
            )

    def test_zero_generations_are_refused(self):
        with self.assertRaises(ValueError):
            resolve_config(
                log_file="agent.log", environ={ENV_LOG_MAX_FILES: "0"}
            )

    def test_the_second_pointer_can_be_turned_off(self):
        """The word "none" is the explicit way to ask for no second name."""
        config = resolve_config(
            log_file="agent.log",
            log_dir=str(self.tmp),
            symlink="none",
            environ={},
        )
        self.assertIsNone(config.symlink)

    def test_an_empty_symlink_is_not_an_untouched_one(self):
        """An empty variable is an unset variable — the default stands."""
        config = resolve_config(
            log_file="agent.log",
            log_dir=str(self.tmp),
            environ={ENV_LOG_SYMLINK: ""},
        )
        self.assertEqual(config.symlink, self.tmp / "agent.log")

    def test_the_default_log_directory_is_the_convention_of_the_project(self):
        self.assertEqual(DEFAULT_LOG_DIR, "~/.torvalds/logs")


# ---------------------------------------------------------------------------
# The handler
# ---------------------------------------------------------------------------

class TestTheHandler(TempDirCase):
    """The invariants of the design, against the public behaviour."""

    def _handler(self, name: str = "agent.log", **kwargs) -> SymlinkedRotatingFileHandler:
        config = LogFileConfig(
            log_file=self.tmp / name,
            max_bytes=kwargs.pop("max_bytes", 10 * 1024 * 1024),
            backup_count=kwargs.pop("backup_count", 5),
            symlink=self.tmp / kwargs.pop("symlink", "agent.log"),
        )
        handler = build_file_handler(config, logging.INFO)
        self.assertIsNotNone(handler)
        return handler

    def _numbers(self) -> list[int]:
        """The numbers of the generations that are in the directory."""
        found = []
        for path in self.tmp.glob("agent.log.*"):
            suffix = path.name.rsplit(".", 1)[-1]
            if suffix.isdigit():
                found.append(int(suffix))
        return sorted(found)

    def test_the_file_is_created_and_receives_the_records(self):
        handler = self._handler()
        logger = _isolated_logger("t1")
        logger.addHandler(handler)

        _write(logger, 25)
        handler.flush()

        content = (self.tmp / "agent.log").read_text(encoding="utf-8")
        missing = [i for i in range(25) if f"record {i:04d}" not in content]
        self.assertEqual(missing, [])

    def test_the_file_is_private(self):
        handler = self._handler()
        handler.close()
        mode = stat.S_IMODE((self.tmp / "agent.log").stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_the_rotation_happens_at_the_size_limit(self):
        handler = self._handler(max_bytes=4096, backup_count=3)
        logger = _isolated_logger("t2")
        logger.addHandler(handler)

        _write(logger, 200)
        handler.flush()

        rotated = list(self.tmp.glob("agent.log.*"))
        self.assertTrue(rotated, "the file was not rotated")
        live = (self.tmp / "agent.log").stat().st_size
        # The limit is soft: the file may exceed it by the record that
        # crossed it, but not by a whole file's worth.
        self.assertLessEqual(live, 4096 * 2)

    def test_the_pointer_names_the_file_with_the_highest_number(self):
        """The invariant of the issue — the pointer names the newest file."""
        handler = self._handler(max_bytes=4096, backup_count=3)
        logger = _isolated_logger("t2b")
        logger.addHandler(handler)

        _write(logger, 200)
        handler.flush()

        numbers = self._numbers()
        self.assertTrue(numbers, "the file was not rotated")
        target = os.readlink(self.tmp / "agent.log")
        self.assertEqual(
            os.path.basename(target),
            f"agent.log.{max(numbers)}",
            "the pointer does not name the file with the highest number",
        )

    def test_the_file_being_written_is_the_one_with_the_highest_number(self):
        """The logging goes into the file with the higher number."""
        handler = self._handler(max_bytes=4096, backup_count=3)
        logger = _isolated_logger("t2c")
        logger.addHandler(handler)

        _write(logger, 200)
        handler.flush()

        numbers = self._numbers()
        live = self.tmp / f"agent.log.{max(numbers)}"
        self.assertTrue(live.exists(), "the newest generation is not there")
        self.assertGreater(live.stat().st_size, 0, "nothing was written to it")

    def test_the_numbers_count_upwards(self):
        """A rollover creates the file with the *next* number."""
        handler = self._handler(max_bytes=4096, backup_count=3)
        logger = _isolated_logger("t2d")
        logger.addHandler(handler)

        _write(logger, 200)
        handler.flush()

        numbers = self._numbers()
        # The numbers are consecutive: the newest is the highest, and the
        # oldest is the lowest.
        self.assertEqual(numbers, list(range(numbers[0], numbers[0] + len(numbers))))

    def test_no_more_than_the_limit_of_generations_are_kept(self):
        handler = self._handler(max_bytes=2048, backup_count=3)
        logger = _isolated_logger("t3")
        logger.addHandler(handler)

        _write(logger, 500)
        handler.flush()

        self.assertLessEqual(len(list(self.tmp.glob("agent.log.*"))), 3)

    def test_the_pointer_exists_and_resolves_to_the_live_file(self):
        handler = self._handler()
        link = self.tmp / "agent.log"
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.path.realpath(link), os.path.realpath(self.tmp / "agent.log"))

    def test_the_pointer_survives_a_rotation(self):
        handler = self._handler(max_bytes=4096, backup_count=3)
        logger = _isolated_logger("t4")
        logger.addHandler(handler)
        link = self.tmp / "agent.log"

        inode_before = os.stat(self.tmp / "agent.log").st_ino
        _write(logger, 200)
        handler.flush()
        inode_after = os.stat(self.tmp / "agent.log").st_ino

        self.assertNotEqual(inode_before, inode_after, "the file was not rotated")
        self.assertEqual(os.path.realpath(link), os.path.realpath(self.tmp / "agent.log"))

    def test_the_pointer_comes_back_after_it_was_deleted(self):
        handler = self._handler(max_bytes=4096, backup_count=3)
        logger = _isolated_logger("t5")
        logger.addHandler(handler)
        link = self.tmp / "agent.log"

        os.remove(link)
        _write(logger, 200)
        handler.flush()

        self.assertTrue(link.is_symlink())
        self.assertEqual(os.path.realpath(link), os.path.realpath(self.tmp / "agent.log"))

    def test_a_pointer_that_cannot_be_created_does_not_stop_the_logging(self):
        config = LogFileConfig(
            log_file=self.tmp / "agent.log",
            max_bytes=4096,
            backup_count=3,
            symlink=self.tmp / "no-such-dir" / "current.log",
        )
        handler = build_file_handler(config, logging.INFO)
        self.assertIsNotNone(handler, "the handler must still be installed")

        logger = _isolated_logger("t6")
        logger.addHandler(handler)
        _write(logger, 10)
        handler.flush()

        content = (self.tmp / "agent.log").read_text(encoding="utf-8")
        self.assertIn("record 0000", content)

    def test_a_log_file_that_cannot_be_opened_degrades(self):
        # A directory where the log file should be: opening it fails.
        blocker = self.tmp / "blocked.log"
        blocker.mkdir()
        config = LogFileConfig(
            log_file=blocker,
            max_bytes=4096,
            backup_count=3,
            symlink=self.tmp / "blocked-current.log",
        )
        self.assertIsNone(build_file_handler(config, logging.INFO))

    def test_the_file_is_appended_to_when_the_logging_is_reconfigured(self):
        handler = self._handler()
        logger = _isolated_logger("t7")
        logger.addHandler(handler)

        _write(logger, 5)
        handler.flush()
        size_after_first = (self.tmp / "agent.log").stat().st_size

        # A second handler on the same file — the reconfiguration must
        # not truncate what the first run wrote.
        handler2 = self._handler()
        logger.removeHandler(handler)
        logger.addHandler(handler2)
        _write(logger, 5)
        handler2.flush()

        size_after_second = (self.tmp / "agent.log").stat().st_size
        self.assertGreater(size_after_second, size_after_first)
        content = (self.tmp / "agent.log").read_text(encoding="utf-8")
        self.assertIn("record 0000", content)


class TestTheMigration(TempDirCase):
    """A directory of the old layout is taken over, not thrown away."""

    def _old_layout(self) -> None:
        """The layout of the previous version: the live file at the base."""
        (self.tmp / "agent.log").write_text("live\n", encoding="utf-8")
        for number in (1, 2, 3, 4):
            (self.tmp / f"agent.log.{number}").write_text(
                f"generation {number}\n", encoding="utf-8"
            )

    def _handler(self) -> SymlinkedRotatingFileHandler:
        config = LogFileConfig(
            log_file=self.tmp / "agent.log",
            max_bytes=4096,
            backup_count=4,
            symlink=self.tmp / "agent.log",
        )
        handler = build_file_handler(config, logging.INFO)
        self.assertIsNotNone(handler)
        return handler

    def test_the_old_layout_is_renumbered(self):
        """The numbers count upwards, so the old ones are reversed."""
        self._old_layout()
        handler = self._handler()
        handler.close()

        # The old live file held the newest records: it is the highest
        # number now.
        numbers = sorted(
            int(p.name.rsplit(".", 1)[-1])
            for p in self.tmp.glob("agent.log.*")
            if p.name.rsplit(".", 1)[-1].isdigit()
        )
        self.assertTrue(numbers)
        newest = self.tmp / f"agent.log.{max(numbers)}"
        self.assertEqual(newest.read_text(encoding="utf-8"), "live\n")

    def test_the_content_is_not_touched(self):
        """The migration renames the files — it does not rewrite them."""
        self._old_layout()
        handler = self._handler()
        handler.close()

        content = sorted(
            p.read_text(encoding="utf-8")
            for p in self.tmp.glob("agent.log.*")
            if p.name.rsplit(".", 1)[-1].isdigit()
        )
        self.assertEqual(
            content,
            ["generation 1\n", "generation 2\n", "generation 3\n", "live\n"],
        )

    def test_the_pointer_names_the_newest_file_after_the_migration(self):
        self._old_layout()
        handler = self._handler()
        handler.close()

        numbers = [
            int(p.name.rsplit(".", 1)[-1])
            for p in self.tmp.glob("agent.log.*")
            if p.name.rsplit(".", 1)[-1].isdigit()
        ]
        target = os.readlink(self.tmp / "agent.log")
        self.assertEqual(os.path.basename(target), f"agent.log.{max(numbers)}")

    def test_an_interrupted_migration_is_finished(self):
        """A run that died halfway leaves a staging directory behind."""
        self._old_layout()
        staging = self.tmp / "agent.log.migrating.4"
        staging.mkdir()
        os.replace(self.tmp / "agent.log", staging / "live")
        for number in (1, 2, 3, 4):
            os.replace(
                self.tmp / f"agent.log.{number}",
                staging / f"generation.{number}",
            )

        handler = self._handler()
        handler.close()

        self.assertFalse(staging.exists(), "the staging directory is still there")
        content = sorted(
            p.read_text(encoding="utf-8")
            for p in self.tmp.glob("agent.log.*")
            if p.name.rsplit(".", 1)[-1].isdigit()
        )
        self.assertIn("live\n", content)


class TestTheDegradation(TempDirCase):
    """A missing feature degrades — it never takes the agent down."""

    def test_a_log_directory_that_cannot_be_created_degrades(self):
        # A regular file where the directory should be.
        blocker = self.tmp / "blocker"
        blocker.write_text("not a directory", encoding="utf-8")
        config = LogFileConfig(
            log_file=blocker / "logs" / "agent.log",
            max_bytes=4096,
            backup_count=3,
            symlink=blocker / "logs" / "agent-current.log",
        )
        self.assertIsNone(build_file_handler(config, logging.INFO))

    def test_no_configuration_means_no_handler(self):
        self.assertIsNone(build_file_handler(None, logging.INFO))

    def test_a_directory_that_cannot_hold_a_symlink_keeps_the_log_in_place(self):
        """The operator's path holds the log even without a pointer.

        A filesystem that cannot hold a symlink (Windows without the
        symlink privilege) must not take the path the operator named
        away: the base path holds the log itself, and the generations
        are numbered the way the previous version numbered them.
        """
        log_file = self.tmp / "agent.log"
        config = LogFileConfig(
            log_file=log_file,
            max_bytes=4096,
            backup_count=3,
            symlink=log_file,
        )

        with mock.patch("os.symlink", side_effect=OSError("no symlinks here")):
            handler = build_file_handler(config, logging.INFO)
            self.assertIsNotNone(handler, "the handler must still be installed")

            logger = _isolated_logger("t8")
            logger.addHandler(handler)
            _write(logger, 10)
            handler.flush()

            self.assertTrue(log_file.exists(), "the log file is not there")
            content = log_file.read_text(encoding="utf-8")
            self.assertIn("record 0000", content)
            self.assertFalse(log_file.is_symlink(), "the base is a plain file")

    def test_the_rotation_still_happens_without_a_symlink(self):
        """The degraded layout rotates — the generations are numbered the old way."""
        log_file = self.tmp / "agent.log"
        config = LogFileConfig(
            log_file=log_file,
            max_bytes=4096,
            backup_count=3,
            symlink=log_file,
        )

        with mock.patch("os.symlink", side_effect=OSError("no symlinks here")):
            handler = build_file_handler(config, logging.INFO)
            logger = _isolated_logger("t9")
            logger.addHandler(handler)
            _write(logger, 200)
            handler.flush()

            rotated = sorted(p.name for p in self.tmp.glob("agent.log.*"))
            self.assertTrue(rotated, "the file was not rotated")
            self.assertTrue(log_file.exists(), "the log file is not there")


# ---------------------------------------------------------------------------
# The wiring
# ---------------------------------------------------------------------------

class TestTheTee(TempDirCase):
    """The file joins the terminal — it does not replace it."""

    def setUp(self):
        super().setUp()
        root = logging.getLogger()
        self._handlers = list(root.handlers)
        self._level = root.level
        root.handlers.clear()
        self.addCleanup(self._restore)

    def _restore(self):
        root = logging.getLogger()
        root.handlers.clear()
        root.handlers.extend(self._handlers)
        root.setLevel(self._level)

    def _configure(self, config):
        """The shape of configure_logging() in the two orchestrators."""
        level = logging.INFO
        handlers = [logging.StreamHandler(sys.stderr)]
        if config is not None:
            handler = build_file_handler(config, level)
            if handler is not None:
                handlers.append(handler)
        logging.basicConfig(
            level=level,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            handlers=handlers,
            force=True,
        )

    def test_the_stderr_handler_is_still_there(self):
        config = LogFileConfig(
            log_file=self.tmp / "agent.log",
            max_bytes=4096,
            backup_count=3,
            symlink=self.tmp / "agent.log",
        )
        self._configure(config)
        root = logging.getLogger()
        self.assertEqual(len(root.handlers), 2)
        self.assertTrue(
            any(
                isinstance(h, logging.StreamHandler) and h.stream is sys.stderr
                for h in root.handlers
            )
        )
        self.assertTrue(
            any(isinstance(h, SymlinkedRotatingFileHandler) for h in root.handlers)
        )

    def test_the_file_logging_is_off_by_default(self):
        self._configure(None)
        root = logging.getLogger()
        self.assertEqual(len(root.handlers), 1)
        self.assertFalse(
            any(isinstance(h, SymlinkedRotatingFileHandler) for h in root.handlers)
        )

    def test_the_records_reach_both_the_terminal_and_the_file(self):
        config = LogFileConfig(
            log_file=self.tmp / "agent.log",
            max_bytes=4096,
            backup_count=3,
            symlink=self.tmp / "agent.log",
        )
        self._configure(config)
        logging.getLogger("tee").info("the record that has to be in both places")
        for handler in logging.getLogger().handlers:
            handler.flush()

        content = (self.tmp / "agent.log").read_text(encoding="utf-8")
        self.assertIn("the record that has to be in both places", content)


# ---------------------------------------------------------------------------
# The command line
# ---------------------------------------------------------------------------

class TestTheCommandLine(unittest.TestCase):
    """The surface: the flags, the defaults, the environment variables."""

    def _parser(self, environ=None):
        import argparse

        parser = argparse.ArgumentParser()
        add_logging_arguments(parser, environ=environ)
        return parser

    def test_the_defaults(self):
        """The defaults of the code — not the defaults of the machine.

        The environment of the operator is read as the default of the
        flags, and the shell of the operator carries them: a test that
        checks the default of the code must not read the environment of
        the machine it runs on.
        """
        args = self._parser(environ={}).parse_args([])
        self.assertIsNone(args.log_file)
        self.assertIsNone(args.log_dir)
        self.assertIsNone(args.log_symlink)
        self.assertEqual(args.log_max_size, parse_size(DEFAULT_MAX_SIZE))
        self.assertEqual(args.log_max_files, DEFAULT_MAX_FILES)

    def test_the_flags(self):
        args = self._parser().parse_args(
            [
                "--log-file", "agent.log",
                "--log-dir", "/tmp/logs",
                "--log-max-size", "20MB",
                "--log-max-files", "3",
                "--log-symlink", "current.log",
            ]
        )
        self.assertEqual(args.log_file, "agent.log")
        self.assertEqual(args.log_dir, "/tmp/logs")
        self.assertEqual(args.log_max_size, 20 * 1024 * 1024)
        self.assertEqual(args.log_max_files, 3)
        self.assertEqual(args.log_symlink, "current.log")

    def test_a_bad_size_stops_the_agent(self):
        with self.assertRaises(SystemExit):
            self._parser().parse_args(["--log-max-size", "10MBB"])

    def test_zero_generations_stop_the_agent(self):
        with self.assertRaises(SystemExit):
            self._parser().parse_args(["--log-max-files", "0"])

    def test_the_environment_is_the_default_of_the_flags(self):
        import os

        saved = dict(os.environ)
        os.environ[ENV_LOG_MAX_SIZE] = "5MB"
        os.environ[ENV_LOG_MAX_FILES] = "2"
        try:
            args = self._parser().parse_args([])
            self.assertEqual(args.log_max_size, 5 * 1024 * 1024)
            self.assertEqual(args.log_max_files, 2)
        finally:
            os.environ.clear()
            os.environ.update(saved)

    def test_a_bad_size_in_the_environment_stops_the_agent(self):
        import os

        saved = dict(os.environ)
        os.environ[ENV_LOG_MAX_SIZE] = "10MBB"
        try:
            with self.assertRaises(SystemExit):
                self._parser().parse_args([])
        finally:
            os.environ.clear()
            os.environ.update(saved)


class TestTheTimestamp(unittest.TestCase):
    """The date and the time of the log.

    The measurement behind this is in ``investigate/log-timestamp/``:
    the log of the stderr already carried a date and a time, and the
    question was what it should say.  The answer is ISO 8601, in the
    local time of the machine, **with the offset** — the offset is what
    makes the timestamp unambiguous.

    The log of the TUI carried **no** timestamp at all: the handler of
    that file had no formatter, so the standard library wrote the
    message and nothing else.
    """

    def _record(self, created: float = 1764844496.0):
        """A record with a fixed moment, so the output is stable."""
        record = logging.LogRecord(
            name="components.file_logging",
            level=logging.INFO,
            pathname="/opt/torvalds/components/file_logging.py",
            lineno=42,
            msg="the log file was rotated",
            args=None,
            exc_info=None,
        )
        record.created = created
        record.msecs = (created - int(created)) * 1000
        return record

    def _line(self, timestamp: str, created: float = 1764844496.0) -> str:
        return build_formatter(timestamp).format(self._record(created))

    # -- the four ways ----------------------------------------------------

    def test_the_default_is_the_local_time_with_the_offset(self):
        self.assertEqual(DEFAULT_TIMESTAMP, TIMESTAMP_LOCAL)
        line = self._line(TIMESTAMP_LOCAL)
        self.assertRegex(line, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{4} ")
        self.assertIn("[INFO] components.file_logging: the log file was rotated", line)

    def test_the_utc_carries_the_z(self):
        line = self._line(TIMESTAMP_UTC)
        self.assertRegex(line, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z ")

    def test_the_epoch_is_the_seconds(self):
        line = self._line(TIMESTAMP_EPOCH)
        self.assertRegex(line, r"^\d+\.\d+ ")

    def test_none_carries_no_timestamp(self):
        line = self._line(TIMESTAMP_NONE)
        self.assertTrue(line.startswith("[INFO] "))
        self.assertNotIn("T", line.split(" ")[0])

    def test_the_four_choices_are_the_ones_that_are_offered(self):
        self.assertEqual(
            set(TIMESTAMP_CHOICES),
            {TIMESTAMP_LOCAL, TIMESTAMP_UTC, TIMESTAMP_EPOCH, TIMESTAMP_NONE},
        )

    # -- the moment -------------------------------------------------------

    def test_the_timestamp_is_the_creation_of_the_record(self):
        """The moment of the record, not the moment of the write."""
        created = 1764844496.0
        line = self._line(TIMESTAMP_UTC, created)
        self.assertTrue(line.startswith("2025-12-04T10:34:56Z "))

    def test_the_offset_is_written(self):
        """The same instant, seen from two zones, is two different lines."""
        if not hasattr(__import__("time"), "tzset"):
            self.skipTest("this platform has no time.tzset")
        import os
        import time

        saved = os.environ.get("TZ")
        try:
            os.environ["TZ"] = "UTC"
            time.tzset()
            utc = self._line(TIMESTAMP_LOCAL)
            os.environ["TZ"] = "Europe/Kyiv"
            time.tzset()
            kyiv = self._line(TIMESTAMP_LOCAL)
        finally:
            if saved is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = saved
            time.tzset()
        self.assertNotEqual(utc, kyiv)
        self.assertIn("+0000", utc)
        self.assertIn("+0200", kyiv)

    # -- the handler of the file ------------------------------------------

    def test_the_handler_of_the_file_carries_the_formatter(self):
        """Without it the file holds the bare message, and cannot be read."""
        with tempfile.TemporaryDirectory() as directory:
            config = LogFileConfig(
                log_file=Path(directory) / "agent.log",
                max_bytes=1024 * 1024,
                backup_count=2,
                symlink=None,
            )
            handler = build_file_handler(config, logging.INFO, TIMESTAMP_LOCAL)
            self.assertIsNotNone(handler.formatter)
            logger = _isolated_logger("test.timestamp.handler")
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
            logger.info("the log file was rotated")
            handler.flush()
            written = Path(directory, "agent.log").read_text(encoding="utf-8")
        self.assertIn("[INFO] test.timestamp.handler: the log file was rotated", written)
        self.assertRegex(written, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{4} ")

    # -- the resolution ----------------------------------------------------

    def test_the_default_is_the_local_time(self):
        self.assertEqual(resolve_timestamp(None, {}), TIMESTAMP_LOCAL)
        self.assertEqual(resolve_timestamp("", {}), TIMESTAMP_LOCAL)

    def test_the_environment_is_read(self):
        self.assertEqual(
            resolve_timestamp(None, {ENV_LOG_TIMESTAMP: "utc"}), TIMESTAMP_UTC
        )

    def test_the_value_wins_over_the_environment(self):
        self.assertEqual(
            resolve_timestamp("epoch", {ENV_LOG_TIMESTAMP: "utc"}), TIMESTAMP_EPOCH
        )

    def test_a_bad_value_degrades_to_the_default(self):
        """The timestamp is how the log looks — it must not stop the agent."""
        self.assertEqual(resolve_timestamp("yesterday", {}), TIMESTAMP_LOCAL)

    def test_the_case_does_not_matter(self):
        self.assertEqual(resolve_timestamp("UTC", {}), TIMESTAMP_UTC)

    # -- the command line --------------------------------------------------

    def _parser(self, environ=None):
        import argparse

        parser = argparse.ArgumentParser()
        add_logging_arguments(parser, environ=environ)
        return parser

    def test_the_flag_takes_the_four_values(self):
        for value in TIMESTAMP_CHOICES:
            args = self._parser().parse_args(["--log-timestamp", value])
            self.assertEqual(args.log_timestamp, value)

    def test_a_bad_value_stops_the_agent(self):
        with self.assertRaises(SystemExit):
            self._parser().parse_args(["--log-timestamp", "yesterday"])

    def test_the_default_of_the_flag_is_the_local_time(self):
        """The default of the code — not the default of the machine."""
        args = self._parser(environ={}).parse_args([])
        self.assertEqual(args.log_timestamp, TIMESTAMP_LOCAL)

    def test_the_environment_is_the_default_of_the_flag(self):
        import os

        saved = dict(os.environ)
        os.environ[ENV_LOG_TIMESTAMP] = "utc"
        try:
            args = self._parser().parse_args([])
            self.assertEqual(args.log_timestamp, TIMESTAMP_UTC)
        finally:
            os.environ.clear()
            os.environ.update(saved)

    def test_the_configuration_file_is_the_default_of_the_flag(self):
        import argparse

        parser = argparse.ArgumentParser()
        add_logging_arguments(parser, defaults={"timestamp": "epoch"})
        self.assertEqual(parser.parse_args([]).log_timestamp, TIMESTAMP_EPOCH)

    def test_the_type_of_the_flag(self):
        self.assertEqual(timestamp_argument(" UTC "), TIMESTAMP_UTC)
        with self.assertRaises(Exception):
            timestamp_argument("yesterday")


if __name__ == "__main__":
    unittest.main()
