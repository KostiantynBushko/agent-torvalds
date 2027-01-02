"""
The live test of the privilege route - a real ``pkexec``, a real polkit.

It is **not** part of the suite by default.  A test that runs a program as root
is a test that can change the machine, and a test that may put a question on
the operator's screen is a test that may type his password.  It runs only when
the operator asks for it:

.. code-block:: bash

    TORVALDS_LIVE_PRIVILEGE=1 python -m pytest \
        core/shell/tests/test_privilege_live.py -v

What it proves, and what no test without root can:

* the plan of ``sudo id -u`` is the ``pkexec`` of this machine;
* the command really runs as the target user;
* it runs **in the directory the shell stands in** -- ``--keep-cwd`` -- and
  not in ``/root``;
* the two streams and the exit code come back the way the mode reads them.
"""

import os
import threading

import pytest

from ..privilege import DEFAULT_TARGET, find_pkexec, plan_command
from ..runner import ShellRunner

#: What the operator sets to let the machine be asked for a privilege.
LIVE = "TORVALDS_LIVE_PRIVILEGE"

#: The seconds a live command waits for the machine.
PATIENCE = 60.0

pytestmark = pytest.mark.skipif(
    os.environ.get(LIVE) != "1",
    reason=f"a live privilege test runs only with {LIVE}=1",
)


class Collected:
    """What the privileged command said, and how it ended."""

    def __init__(self) -> None:
        self.lines = []
        self.done = threading.Event()
        self.exit_code = None
        self.cwd = ""

    def on_line(self, text: str) -> None:
        self.lines.append(text)

    def on_done(self, exit_code, cwd, duration_ms, interrupted) -> None:
        self.exit_code = exit_code
        self.cwd = cwd
        self.done.set()


def test_the_plan_of_sudo_is_the_pkexec_of_this_machine():
    if find_pkexec() is None:
        pytest.skip("polkit has no pkexec on this machine")

    planned = plan_command("sudo id -u")

    assert planned.escalated, planned.reason
    assert planned.target == DEFAULT_TARGET


def test_a_privileged_command_runs_as_the_target_user():
    planned = plan_command("sudo id -u")
    if planned.refused:
        pytest.skip(f"the privilege route is not available: {planned.reason}")

    collected = Collected()
    started = ShellRunner().run(
        "id -u", ".", collected.on_line, collected.on_done, argv=planned.argv
    )
    assert started
    assert collected.done.wait(PATIENCE), "the privileged command never ended"

    if collected.exit_code == 126:
        pytest.skip("polkit asked a question, and no agent was there to ask it")

    assert collected.exit_code == 0, collected.lines
    assert "0" in collected.lines


def test_a_privileged_command_runs_where_the_shell_stands(tmp_path):
    planned = plan_command("sudo pwd")
    if planned.refused:
        pytest.skip(f"the privilege route is not available: {planned.reason}")

    collected = Collected()
    started = ShellRunner().run(
        "pwd",
        str(tmp_path),
        collected.on_line,
        collected.on_done,
        argv=planned.argv,
    )
    assert started
    assert collected.done.wait(PATIENCE)

    if collected.exit_code == 126:
        pytest.skip("polkit asked a question, and no agent was there to ask it")

    assert collected.exit_code == 0, collected.lines
    assert collected.lines == [str(tmp_path)], (
        "the privileged command ran in the home of the target user"
    )
