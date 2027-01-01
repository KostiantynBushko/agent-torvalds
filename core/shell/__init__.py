"""
``core.shell`` - the operator's own route to the shell.

The module runs a line the operator typed **directly**: no request to the
model, no tool call, no timeout of a toolkit, no permission prompt and no
tokens.  It streams what the command writes while the command runs, it
carries the working directory from one line to the next, and ``Ctrl+C``
stops the command and everything it started.

It is a **plain Python library**: no ``rich``, no TUI, no LlamaIndex, no
agent framework, and no third-party dependency.  Any application can use
it -- the multi-window console of this project draws it with two views of
its own (:mod:`components.tui.shell_transcript` and
:mod:`components.tui.shell_input`), and the classic CLI can give it a line
and print what it says.

The interface:

.. code-block:: python

    from core.shell import ShellMode

    shell = ShellMode(start_dir=".")       # the directory of the first line

    shell.enter()                          # the operator typed "\\$"
    shell.submit("git status")             # a line of his own
    ...
    shell.submit("\\exit")                  # the operator typed "\\exit"
    print(shell.active)                    # False - the console is back

    shell.interrupt()                      # Ctrl+C, from wherever it is read
    shell.close()                          # let go of what still runs

The rules the module keeps are the ones of a shell the operator owns:

* **The output arrives while the command runs.**  A library that answered
  when the command was over would be ``execute_shell_command`` again, and
  the operator would watch a frozen screen.
* **One command at a time.**  A second line given while the first one runs
  is refused, and the transcript says why -- except the answer of a command
  that asked a question and stopped: the command reads a pipe, and the line
  typed while it waits is written into it.
* **The directory is kept, the environment is not.**  A ``cd`` on one line
  is in force on the next one; an ``export`` is not.
* **The word is the whole line.**  ``\\exit`` alone leaves the shell;
  ``echo '\\exit'`` is a line the shell runs.
* **Nothing is drawn.**  The transcript is a list of lines, and the window
  over it belongs to whatever shows it: the lines are wrapped to a width
  only the drawing side knows.
* **A ``sudo`` line goes through polkit.**  A line that begins with ``sudo``
  is authorised by the polkit authority and run by ``pkexec`` as its target
  user, in the directory the shell stands in, with no question ever written
  onto the drawn screen.  It is one program and its arguments: a line that
  carries a pipe, an expansion or a glob is refused, with the reason, rather
  than run broader than it was written -- see :mod:`core.shell.privilege`.

See ``README.md`` in this folder, and ``docs/shell-mode.md`` for the
documentation of the feature.

Category: Core
Retriever Keywords: shell, command, line, operator, streaming, runner,
    transcript, library
"""

from .mode import ShellMode
from .privilege import (
    EXIT_NO_PROGRAM,
    EXIT_NOT_AUTHORIZED,
    NO_PROGRAM,
    NOT_AUTHORIZED,
    PKEXEC,
    SUDO_WORD,
    PrivilegePlan,
    find_pkexec,
    plan_command,
    probe_pkexec,
)
from .runner import (
    DEFAULT_SHELL,
    READ_SIZE,
    SENTINEL,
    STATUS,
    ShellRunner,
    build_argv,
)
from .state import (
    ENTER_WORD,
    EXIT_WORD,
    LINE_ANSWER,
    LINE_COMMAND,
    LINE_NOTE,
    LINE_OUTPUT,
    MAX_OUTPUT_LINES,
    ShellLine,
    ShellState,
)

__all__ = [
    "DEFAULT_SHELL",
    "ENTER_WORD",
    "EXIT_NO_PROGRAM",
    "EXIT_NOT_AUTHORIZED",
    "NO_PROGRAM",
    "NOT_AUTHORIZED",
    "PKEXEC",
    "PrivilegePlan",
    "SUDO_WORD",
    "EXIT_WORD",
    "LINE_ANSWER",
    "LINE_COMMAND",
    "LINE_NOTE",
    "LINE_OUTPUT",
    "MAX_OUTPUT_LINES",
    "READ_SIZE",
    "SENTINEL",
    "STATUS",
    "ShellLine",
    "ShellMode",
    "ShellRunner",
    "ShellState",
    "build_argv",
    "find_pkexec",
    "plan_command",
    "probe_pkexec",
]
