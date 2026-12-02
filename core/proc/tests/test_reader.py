"""
The tests of the reader - the reading of the files under ``/proc``.

The tests run against a **synthetic** ``/proc``: a directory of files
that hold the text the kernel writes.  Not a single process is started
to build it.

What is proved here:

* the state file is read the way the kernel writes it - the name of
  the command may hold spaces and brackets, and the fields behind it
  are still the fields of the kernel;
* the memory of the status file is read in bytes, and the share of the
  rollup file is not mistaken for another number;
* a file that is not there and a file that is refused leave the field
  empty and **say so** - the reader never invents a zero;
* the children of a process are the union of the children files of its
  threads;
* the tree is walked through the children files, depth first.
"""

import os

import pytest

from ..reader import (
    ProcfsReader,
    parse_io,
    parse_smaps_rollup,
    parse_stat,
    parse_status,
)
from .fixtures import ProcBuilder

# ---------------------------------------------------------------------------
# The parsers
# ---------------------------------------------------------------------------


def test_the_state_file_is_read_after_the_last_bracket():
    """The name of the command may hold spaces and brackets."""
    line = (
        "1234 (my (weird) cmd) S 1200 1200 1200 0 -1 4194304 1234 1234 1234 1234 "
        "50 25 0 0 20 0 1 0 987654 4096000 512 18446744073709551615\n"
    )
    stat = parse_stat(line)

    assert stat is not None
    assert stat.pid == 1234
    assert stat.comm == "my (weird) cmd"
    assert stat.state == "S"
    assert stat.ppid == 1200
    assert stat.utime_ticks == 50
    assert stat.stime_ticks == 25
    assert stat.num_threads == 1
    assert stat.start_time_ticks == 987654
    assert stat.vsize_bytes == 4096000
    assert stat.rss_pages == 512


def test_a_name_with_a_closing_bracket_is_read_whole():
    """The fields are read relative to the last closing bracket."""
    line = "77 (a)b) S 1 1 1 0 -1 0 0 0 0 0 7 3 0 0 20 0 2 0 55 88 1 1\n"
    stat = parse_stat(line)

    assert stat is not None
    assert stat.comm == "a)b"
    assert stat.utime_ticks == 7
    assert stat.stime_ticks == 3


def test_a_malformed_state_file_is_rejected():
    """A line the kernel never writes is not a process."""
    assert parse_stat("") is None
    assert parse_stat("no brackets here\n") is None
    assert parse_stat("1234 (short) S 1\n") is None


def test_the_status_file_is_read():
    """The values of the status file are separated by a tab."""
    text = "Name:\tproc\nUid:\t1000\t1000\t1000\t1000\nVmRSS:\t  1024 kB\nThreads:\t3\n"
    values = parse_status(text)

    assert values["Name"] == "proc"
    assert values["Uid"] == "1000\t1000\t1000\t1000"
    assert values["VmRSS"] == "1024 kB"
    assert values["Threads"] == "3"


def test_the_io_file_is_read():
    """The counters of the I/O file are numbers."""
    values = parse_io("rchar: 1000\nwchar: 2000\nread_bytes: 3000\n")

    assert values["rchar"] == 1000
    assert values["wchar"] == 2000
    assert values["read_bytes"] == 3000


def test_the_rollup_file_is_read():
    """The share of the process is not one of the other shares."""
    text = (
        "00400000-00452000 r-xp 00000000 08:02 173429 /bin/cat\n"
        "Rss:                1024 kB\n"
        "Pss:                 768 kB\n"
        "Pss_Anon:            256 kB\n"
    )
    values = parse_smaps_rollup(text)

    assert values["Pss"] == 768 * 1024
    assert values["Pss_Anon"] == 256 * 1024
    assert values["Rss"] == 1024 * 1024


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------


def test_a_process_is_read_from_the_synthetic_proc(tmp_path):
    """Every field the reader knows comes from the file it names."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(
        100,
        comm="python3",
        state="R",
        ppid=1,
        utime=50,
        stime=25,
        threads=4,
        starttime=987654,
        vsize=4096000,
        rss_pages=512,
        cmdline=["python3", "--flag", "value"],
    )
    reader = ProcfsReader(tmp_path / "proc")

    raw = reader.read_process(100)

    assert raw is not None
    assert raw.pid == 100
    assert raw.ppid == 1
    assert raw.name == "python3"
    assert raw.state == "R"
    assert raw.cmdline == "python3 --flag value"
    assert raw.uid == 1000
    assert raw.gid == 1000
    assert raw.threads == 4
    assert raw.utime_ticks == 50
    assert raw.stime_ticks == 25
    assert raw.start_time_ticks == 987654
    assert raw.vsz_bytes == 4096000
    assert raw.rss_bytes == 1024 * 1024
    assert raw.pss_bytes == 768 * 1024
    assert raw.hwm_bytes == 1024 * 1024
    assert raw.anon_bytes == 512 * 1024
    assert raw.file_bytes == 512 * 1024
    assert raw.voluntary_switches == 5
    assert raw.involuntary_switches == 2
    assert raw.read_bytes == 3000
    assert raw.write_bytes == 4000
    assert raw.read_chars == 1000
    assert raw.write_chars == 2000
    assert raw.unreadable == frozenset()


def test_a_process_that_is_not_there_is_not_a_process(tmp_path):
    """A pid the kernel does not know has no file."""
    reader = ProcfsReader(tmp_path / "proc")

    assert reader.read_process(404) is None
    assert reader.read_process(0) is None
    assert reader.read_process(-1) is None


def test_a_file_that_is_not_there_leaves_the_field_empty(tmp_path):
    """A field that could not be read is empty, and it says so."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100)
    (tmp_path / "proc" / "100" / "status").unlink()
    reader = ProcfsReader(tmp_path / "proc")

    raw = reader.read_process(100)

    assert raw is not None
    assert raw.hwm_bytes is None
    assert raw.anon_bytes is None
    assert "hwm_bytes" in raw.unreadable
    assert "anon_bytes" in raw.unreadable
    # The resident set is still known - the state file holds it in
    # pages, and the reader falls back to it.
    assert raw.rss_bytes == os.sysconf("SC_PAGESIZE")


@pytest.mark.skipif(
    os.geteuid() == 0, reason="the root may read a file whatever its mode is"
)
def test_a_file_that_is_refused_leaves_the_field_empty(tmp_path):
    """The kernel refuses the file of a process of another user."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, refuse=("io", "smaps_rollup"))
    reader = ProcfsReader(tmp_path / "proc")

    raw = reader.read_process(100)

    assert raw is not None
    assert raw.pss_bytes is None
    assert raw.read_bytes is None
    assert raw.write_bytes is None
    assert "pss_bytes" in raw.unreadable
    assert "read_bytes" in raw.unreadable
    # The memory the kernel gives for free is still there.
    assert raw.rss_bytes == 1024 * 1024


def test_the_switches_off_files_are_not_read(tmp_path):
    """A file that was not asked for is not read, and is not a warning."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, cmdline=["proc"])
    reader = ProcfsReader(tmp_path / "proc", include_io=False, include_pss=False)

    raw = reader.read_process(100)

    assert raw is not None
    assert raw.pss_bytes is None
    assert raw.read_bytes is None
    assert raw.unreadable == frozenset()


def test_the_children_of_a_process_are_the_union_of_its_threads(tmp_path):
    """A child that a worker thread started is a child."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.add_thread(100, 101, [300])
    reader = ProcfsReader(tmp_path / "proc")

    children = reader.read_children(100)

    assert sorted(children) == [200, 300]


def test_a_kernel_without_children_files_says_so(tmp_path):
    """A tree that is silently empty would be a lie."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100)
    for path in (tmp_path / "proc" / "100" / "task").rglob("children"):
        path.unlink()
    reader = ProcfsReader(tmp_path / "proc")

    raw = reader.read_process(100)

    assert raw is not None
    assert raw.children == ()
    assert "children" in raw.unreadable


def test_the_tree_is_walked_depth_first(tmp_path):
    """The root is first, and every child is below its parent."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, ppid=1, children=[200, 300])
    builder.process(200, ppid=100, children=[400])
    builder.process(300, ppid=100)
    builder.process(400, ppid=200)
    reader = ProcfsReader(tmp_path / "proc")

    tree = reader.read_tree(100)

    assert [raw.pid for raw in tree] == [100, 200, 400, 300]


def test_a_process_that_ends_is_left_out_of_the_tree(tmp_path):
    """A process that ended is not an error."""
    builder = ProcBuilder(tmp_path / "proc")
    builder.process(100, children=[200])
    builder.process(200, ppid=100)
    builder.remove(200)
    reader = ProcfsReader(tmp_path / "proc")

    tree = reader.read_tree(100)

    assert [raw.pid for raw in tree] == [100]


def test_the_root_of_the_proc_is_a_parameter(tmp_path):
    """The reader reads the root it is given, and no other."""
    first = ProcBuilder(tmp_path / "one")
    first.process(100, comm="first")
    second = ProcBuilder(tmp_path / "two")
    second.process(100, comm="second")

    reader = ProcfsReader(tmp_path / "two")

    raw = reader.read_process(100)

    assert raw is not None
    assert raw.name == "second"


def test_the_machine_facts_are_answered(tmp_path):
    """The backend tells what the machine is, for the share of the CPU."""
    reader = ProcfsReader(tmp_path / "proc")

    assert reader.clock_ticks() > 0
    assert reader.cpu_count() >= 1
