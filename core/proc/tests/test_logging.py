"""
The tests of the logging of the module.

The module is a **library**: it writes to the log under the **DEBUG**
level, and it never writes a record above it.  The tests prove that:

* a sample of the tree writes records under the DEBUG level;
* the reader and the machine are covered as well;
* nothing is written above the DEBUG level - the module never raises
  the voice of the agent;
* nothing is written at all when the level is INFO;
* the module never configures the logging and never adds a handler;
* the warnings of the snapshot - the things the module could not do -
  are in the log.
"""

import logging

from ..monitor import ProcessMonitor
from ..reader import ProcfsReader
from ..system import SystemMonitor
from .fixtures import ProcBuilder


def records_of(caplog):
    """The records of the module, and of nothing else.

    Args:
        caplog: The records pytest captured.

    Returns:
        The records that come from ``core.proc``.
    """
    return [
        record for record in caplog.records if record.name.startswith("core.proc")
    ]


def messages_of(caplog):
    """The text of the records of the module.

    Args:
        caplog: The records pytest captured.

    Returns:
        The text of the records that come from ``core.proc``.
    """
    return [record.getMessage() for record in records_of(caplog)]


def a_monitor(tmp_path, root_pid=100):
    """A monitor of a synthetic ``/proc``.

    Args:
        tmp_path: The directory of the test.
        root_pid: The root of the tree.

    Returns:
        The monitor.
    """
    return ProcessMonitor(
        root_pid=root_pid, reader=ProcfsReader(tmp_path / "proc")
    )


# ---------------------------------------------------------------------------
# The records
# ---------------------------------------------------------------------------


def test_a_sample_of_the_tree_is_written_to_the_log(tmp_path, caplog):
    """The monitor writes what it read."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    monitor = a_monitor(tmp_path)

    with caplog.at_level(logging.DEBUG):
        monitor.sample()

    messages = messages_of(caplog)
    assert messages, "the sample of the tree wrote nothing to the log"
    assert any("100" in message for message in messages)
    assert any("processes=2" in message for message in messages)


def test_the_reader_is_written_to_the_log(tmp_path, caplog):
    """The reader says what it read."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    reader = ProcfsReader(tmp_path / "proc")

    with caplog.at_level(logging.DEBUG):
        reader.read_tree(100)

    names = {record.name for record in records_of(caplog)}
    assert "core.proc.reader" in names


def test_the_machine_is_written_to_the_log(tmp_path, caplog):
    """The machine says what it read."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.machine()
    monitor = SystemMonitor(tmp_path / "proc")

    with caplog.at_level(logging.DEBUG):
        monitor.sample()

    messages = messages_of(caplog)
    assert messages, "the sample of the machine wrote nothing to the log"
    assert any("The machine" in message for message in messages)


def test_the_warnings_of_the_snapshot_are_written_to_the_log(tmp_path, caplog):
    """What the module could not do is in the log."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    monitor = a_monitor(tmp_path)
    monitor.sample()

    # The child of the root ends.
    builder.remove(200)
    with caplog.at_level(logging.DEBUG):
        monitor.sample()

    messages = messages_of(caplog)
    assert any("200" in message and "exited" in message for message in messages)


# ---------------------------------------------------------------------------
# The level
# ---------------------------------------------------------------------------


def test_nothing_is_written_above_the_debug_level(tmp_path, caplog):
    """The module never raises the voice of the agent."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    monitor = a_monitor(tmp_path)

    with caplog.at_level(logging.DEBUG):
        monitor.sample()

    records = records_of(caplog)
    assert records, "the sample of the tree wrote nothing to the log"
    assert all(record.levelno == logging.DEBUG for record in records)


def test_nothing_is_written_when_the_level_is_info(tmp_path, caplog):
    """The records of the module are found under the DEBUG level."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    monitor = a_monitor(tmp_path)

    with caplog.at_level(logging.INFO):
        monitor.sample()

    assert records_of(caplog) == []


# ---------------------------------------------------------------------------
# The library
# ---------------------------------------------------------------------------


def test_the_module_never_configures_the_logging(tmp_path):
    """The module is a library: it does not touch the logging of the application."""
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level

    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100)
    monitor = a_monitor(tmp_path)
    monitor.sample()

    assert list(root.handlers) == handlers
    assert root.level == level
    assert logging.getLogger("core.proc.monitor").handlers == []
    assert logging.getLogger("core.proc.reader").handlers == []
    assert logging.getLogger("core.proc.system").handlers == []
