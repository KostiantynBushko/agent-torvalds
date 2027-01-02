"""
What a line of the shell returns, and what a command gets on its input.

Read-only: the probe starts a real ``bash`` four times and prints the exit
code and the transcript of each line.  It writes nothing, changes nothing and
touches no file outside the temporary directory the lines run in.

    python investigate/shell-question/probe_unanswered_question.py
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import threading

#: The root of the repository, from the file of this probe: the probe is run
#: as a script, and the package it measures is the repository's.
REPO = str(pathlib.Path(__file__).resolve().parents[2])
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from core.shell.question import LINES_READ_BACK
from core.shell.runner import DEFAULT_SHELL, STATUS, ShellRunner, build_argv
from core.shell.state import ShellState

#: The line that asks a question and reads the end of the file at once --
#: the shape of ``apt``, and of every tool that asks before it acts.
ASKING = "printf 'Continue? [Y/n] '; read answer"

#: The line that fails with no question at all.
FAILING = "false"

#: The seconds the probe waits for one line to be over.
PATIENCE = 15.0

#: The directory the lines run in -- a temporary one, and not a path of the
#: machine the probe runs on.
RUNNING_IN = "/tmp"


def report_of_a_line(command: str) -> int:
    """Run a line the way the shell runs it, and print the code that came back.

    Args:
        command: The line, in the shape the runner builds it.

    Returns:
        The exit code the shell returned.
    """
    finished = subprocess.run(
        [DEFAULT_SHELL, "-c", command],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=PATIENCE,
    )
    return finished.returncode


def run(runner: ShellRunner, state: ShellState, line: str, argv=None) -> int:
    """Run one line through the runner, and put its end into the state.

    Args:
        runner: The runner of the shell.
        state: The state the transcript is written into.
        line: The line the operator would have typed.
        argv: The program, when the line is one polkit runs.

    Returns:
        The exit code the runner handed back.
    """
    done = threading.Event()
    answered = {}

    def on_done(code: int, cwd: str, duration_ms: float, interrupted: bool) -> None:
        state.end(code, duration_ms, cwd, interrupted)
        answered["code"] = code
        done.set()

    state.begin(line)
    runner.run(line, state.cwd, state.output, on_done, argv=argv)
    if not done.wait(PATIENCE):
        raise SystemExit(f"the line never ended: {line}")
    return answered["code"]


def show(state: ShellState) -> None:
    """Print the transcript the way the pane lists it."""
    for line in state.lines:
        print(f"   {line.kind:8} | {line.text}")


def main() -> None:
    print(f"what the shell gives a command on its input: closed (DEVNULL)")
    print(f"the code of a line is carried across the report in: ${STATUS}")
    print(f"the lines read back for a question:                 {LINES_READ_BACK}")
    print()

    print("the argument vector of a plain line, now:")
    #: The number is the channel the report would go to; the probe only prints
    #: the vector, so no pipe is opened for it (#180).
    for line in build_argv(ASKING, report=3)[2].splitlines():
        print(f"   {line}")
    print()

    #: The report as it was when #177 measured it: the code of the line is put
    #: aside before the report is written, and given back after it.
    plain_report = 'printf \'%s\' "$PWD" >&1'
    old = report_of_a_line(f"{FAILING}\n{plain_report}")
    new = report_of_a_line(f"{FAILING}\n{STATUS}=$?\n{plain_report}\nexit ${STATUS}")
    print("0. the code of a line that failed -- `false`, no question at all:")
    print(f"   before the change (the report answers for the shell): {old}")
    print(f"   now (the code of the line is put aside):               {new}")
    print()

    runner = ShellRunner()

    print("1. an elevated line -- argv, no shell of ours -- that asks:")
    state = ShellState(cwd=RUNNING_IN)
    elevated = ["/bin/sh", "-c", f"printf 'Do you want to continue? [Y/n] ';"
                                 f" echo Abort.; exit 1"]
    code = run(runner, state, "sudo apt remove jq", argv=elevated)
    show(state)
    print(f"   -> the runner handed back exit {code}")
    print()

    print("2. a plain line that asks -- bash, its input closed -- the same:")
    state.clear()
    code = run(runner, state, ASKING)
    show(state)
    print(f"   -> the runner handed back exit {code}")
    print()

    print("3. what the transcript would say of the question without the reading:")
    state.clear()
    run(runner, state, ASKING)
    notes = [line.text for line in state.lines if "no answer" in line.text]
    print(f"   {notes[0] if notes else '(nothing: the prompt and the Abort. say nothing of the input)'}")


if __name__ == "__main__":
    main()
