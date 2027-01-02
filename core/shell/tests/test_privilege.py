"""
The tests of the privilege route of the shell - a ``sudo`` line, through polkit.

The tests read lines and look at the plan: what the shell elevates, who runs
it, and what it refuses.  They start no privileged process and they ask polkit
nothing -- a test that typed the operator's password would not be a test.

What is proved here:

* ``sudo`` is the **first word** of a line and of the line only: a line that
  merely carries it is a plain line of the shell;
* the elevated line is one program and its arguments -- a pipe, a redirection,
  an expansion or a glob is refused, with a reason, and not run broader;
* the characters of a shell **inside the quotes** are data, and the line is
  elevated;
* the flags of ``sudo`` that name the user are read, and every other one is
  refused rather than dropped;
* what ``pkexec`` is given is the two flags that keep the console's screen and
  the operator's directory, and the program of the line.
"""

import pytest

from ..privilege import (
    DEFAULT_TARGET,
    EXIT_NO_PROGRAM,
    EXIT_NOT_AUTHORIZED,
    PKEXEC_FLAGS,
    PrivilegePlan,
    find_pkexec,
    plan_command,
    probe_pkexec,
)


@pytest.fixture
def a_pkexec(tmp_path):
    """A ``pkexec`` of the machine's shape, and one that runs nothing.

    It answers ``--version`` and ``--help`` the way the real one does, and it
    is never asked to run a program -- the plan stops before a process.
    """
    path = tmp_path / "pkexec"
    path.write_text(
        "#!/bin/sh\n"
        "echo 'pkexec version 127'\n"
        "echo 'pkexec --disable-internal-agent [--keep-cwd] "
        "[--user username] [PROGRAM] [ARGUMENTS...]'\n"
    )
    path.chmod(0o755)
    return str(path)


def plan(line: str, a_pkexec: str) -> PrivilegePlan:
    """The plan of a line, read with a ``pkexec`` that starts nothing."""
    return plan_command(line, pkexec=a_pkexec)


# ---------------------------------------------------------------------------
# The word
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "ls -la",
        "echo sudo",
        "sudoers is a file of the machine",
        "ls | sudo tee out",
        "echo 'sudo id'",
        "",
        "   ",
    ],
)
def test_a_line_that_does_not_begin_with_sudo_is_a_plain_line(line):
    """``sudo`` in the middle of a line is a word of the line, not the word."""
    planned = plan_command(line, pkexec="/nowhere/pkexec")

    assert not planned.escalated
    assert not planned.refused
    assert planned.argv == ()


def test_the_word_opens_the_line_and_may_be_indented(a_pkexec):
    planned = plan("   sudo id -u", a_pkexec)

    assert planned.escalated
    assert not planned.refused
    assert planned.target == DEFAULT_TARGET


# ---------------------------------------------------------------------------
# The program, and nothing else
# ---------------------------------------------------------------------------


def test_the_elevated_line_is_the_program_and_its_arguments(a_pkexec):
    planned = plan("sudo apt install -y foo", a_pkexec)

    assert planned.argv == (
        a_pkexec,
        *PKEXEC_FLAGS,
        "--user",
        "root",
        "apt",
        "install",
        "-y",
        "foo",
    )
    assert planned.command == "apt install -y foo"
    assert planned.summary == "polkit · root · apt install -y foo"


def test_the_two_flags_of_pkexec_come_before_the_program(a_pkexec):
    """``pkexec`` reads its flags before the program; after it, they are the program's."""
    argv = plan("sudo id", a_pkexec).argv

    assert "--disable-internal-agent" in argv
    assert "--keep-cwd" in argv
    assert argv.index("--user") < argv.index("id")


def test_no_shell_is_put_between_the_line_and_the_process(a_pkexec):
    argv = plan("sudo id -u", a_pkexec).argv

    assert "/bin/bash" not in argv
    assert "/bin/sh" not in argv


def test_the_quotes_of_the_line_are_settled_by_the_plan(a_pkexec):
    """What reaches the program is one argument, and the shell never saw it."""
    planned = plan("sudo echo 'a  b'", a_pkexec)

    assert planned.argv[-2:] == ("echo", "a  b")


@pytest.mark.parametrize(
    "line, reason",
    [
        ("sudo dmesg | tail", "a pipeline"),
        ("sudo ls > /tmp/out", "a redirection"),
        ("sudo a && b", "a second command"),
        ("sudo a; b", "a second command"),
        ("sudo echo $HOME", "an expansion"),
        ("sudo echo `id -u`", "a command substitution"),
        ("sudo rm *.log", "a glob"),
        ("sudo cat ~/.bashrc", "``~``"),
        ("sudo echo {a,b}", "a brace expansion"),
        ("sudo (id)", "a subshell"),
    ],
)
def test_a_line_a_shell_must_read_is_refused_and_says_why(line, reason, a_pkexec):
    """A privilege route that guessed would grant more than the line says."""
    planned = plan(line, a_pkexec)

    assert planned.refused, f"the line was elevated: {line}"
    assert not planned.escalated
    assert planned.argv == ()
    assert reason in planned.reason


@pytest.mark.parametrize(
    "line",
    [
        "sudo grep 'a|b' file",
        "sudo echo 'it is $HOME'",
        "sudo echo 'a; b'",
        'sudo sh -c "rm -f /tmp/x"',
        "sudo echo 'a  b'",
    ],
)
def test_a_character_of_a_shell_inside_the_quotes_is_data(line, a_pkexec):
    """An argument is not read twice: what is quoted is one word, shell or not."""
    planned = plan(line, a_pkexec)

    assert planned.escalated, planned.reason


def test_a_quote_opened_and_never_closed_is_refused(a_pkexec):
    planned = plan("sudo echo 'abc", a_pkexec)

    assert planned.refused
    assert "quote" in planned.reason


# ---------------------------------------------------------------------------
# The user
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line, target, program",
    [
        ("sudo -u alice id -u", "alice", ["id", "-u"]),
        ("sudo -ualice id", "alice", ["id"]),
        ("sudo --user alice id", "alice", ["id"]),
        ("sudo --user=alice id", "alice", ["id"]),
    ],
)
def test_the_four_ways_of_naming_the_user(line, target, program, a_pkexec):
    planned = plan(line, a_pkexec)

    assert planned.target == target
    assert list(planned.argv[-len(program):]) == program
    assert planned.argv[planned.argv.index("--user") + 1] == target


def test_a_user_that_is_not_a_name_is_refused(a_pkexec):
    planned = plan("sudo -u 'a b' id", a_pkexec)

    assert planned.refused
    assert "not a user name" in planned.reason


def test_a_user_flag_without_a_user_is_refused(a_pkexec):
    planned = plan("sudo -u", a_pkexec)

    assert planned.refused
    assert "names no user" in planned.reason


def test_a_line_without_a_program_is_refused(a_pkexec):
    planned = plan("sudo", a_pkexec)

    assert planned.refused
    assert "no program" in planned.reason


# ---------------------------------------------------------------------------
# The flags that are not the user
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line, named",
    [
        ("sudo -E make install", "-E"),
        ("sudo --preserve-env make", "--preserve-env"),
        ("sudo -i", "-i"),
        ("sudo -s", "-s"),
        ("sudo -n ls", "-n"),
        ("sudo -b make", "-b"),
        ("sudo -g wheel id", "-g"),
        ("sudo -p 'pass?' id", "-p"),
        ("sudo -- id", "--"),
    ],
)
def test_a_flag_pkexec_cannot_mean_is_refused_rather_than_dropped(
    line, named, a_pkexec
):
    """Dropping ``-E`` would run a command the operator did not write."""
    planned = plan(line, a_pkexec)

    assert planned.refused, f"the flag was dropped: {line}"
    assert named in planned.reason


def test_a_flag_after_the_program_belongs_to_the_program(a_pkexec):
    """``-u`` of ``id`` is ``id``'s, and the elevation reads no further."""
    planned = plan("sudo id -u", a_pkexec)

    assert planned.escalated
    assert planned.argv[-2:] == ("id", "-u")


# ---------------------------------------------------------------------------
# The machine
# ---------------------------------------------------------------------------


def test_a_machine_without_pkexec_is_refused_with_the_reason(monkeypatch):
    monkeypatch.setattr("core.shell.privilege.find_pkexec", lambda: None)

    planned = plan_command("sudo id -u")

    assert planned.refused
    assert "pkexec" in planned.reason
    assert "not installed" in planned.reason


def test_a_pkexec_without_the_two_flags_is_refused(tmp_path):
    """A ``pkexec`` that would ask on the terminal, or start in ``/root``."""
    old = tmp_path / "pkexec"
    old.write_text("#!/bin/sh\necho 'pkexec --user username PROGRAM'\n")
    old.chmod(0o755)

    planned = plan_command("sudo id", pkexec=str(old))

    assert planned.refused
    assert "--disable-internal-agent" in planned.reason


def test_the_pkexec_of_this_machine_has_the_flags():
    """What the module needs of the machine, said as a test of the machine."""
    path = find_pkexec()
    if path is None:
        pytest.skip("polkit has no pkexec on this machine")

    assert probe_pkexec(path) is None


# ---------------------------------------------------------------------------
# The exit codes
# ---------------------------------------------------------------------------


def test_the_two_codes_of_pkexec_are_the_ones_of_polkit():
    """Man pkexec: 126 is a refusal, 127 a program that is not there."""
    assert EXIT_NOT_AUTHORIZED == 126
    assert EXIT_NO_PROGRAM == 127
