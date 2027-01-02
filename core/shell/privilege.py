"""
The privilege of the shell (#177): a ``sudo`` line, run through polkit.

A shell of the operator's own that cannot run ``sudo`` is half a shell.  The
first version of the mode was honest about the half it did not have -- a
``sudo`` typed there was a ``sudo`` that failed -- and this module is the other
half: the line is authorised by **polkit** and run as its target user.

**Polkit decides; ``pkexec`` runs.**  Polkit answers one question -- *may this
process do this?* -- and it does not execute anything.  On a Linux machine the
program that turns a polkit *yes* into a process of another user is
``pkexec``: a root-owned helper that asks the authority
(``org.freedesktop.policykit.exec``), reads the answer and execs the program.
There is no way around it that is not a setuid helper of our own, and a setuid
helper of our own is the last thing a shell should have.  So the route is
polkit's, and ``pkexec`` is the part of polkit that runs things.

This is **not** the route of the model
(:mod:`toolkits.linux-toolkit.privilege`, which serves
``execute_shell_command``), and it imports nothing of it.  That route was
written for a tool call: it scans a command line for every ``sudo`` and
rewrites it in place, because the line goes on to a shell it does not own.
This route owns the line, and it owes the operator the truth about it.

**The line is one program and its arguments -- never a shell.**  ``sudo`` may
hand a command line to a shell of its own; an elevated line here does not.  A
line that carries a pipe, a redirection, a ``;``, an expansion or a glob is
**refused, with the reason**, and the command does not run:

    ``sudo dmesg | tail``      a pipeline: ``pkexec`` runs a program, not a shell
    ``sudo echo $HOME``        an expansion: the elevated line is not read by a shell

The refusal is deliberate.  The alternative -- wrapping everything after
``sudo`` in ``sh -c`` and running the whole of it as root -- would make
``sudo cat /etc/shadow | grep root`` run ``grep`` as root, and a privilege
route that quietly grants **more** than the operator wrote is worse than one
that says no.  What is refused is refused visibly: the reason goes into the
transcript, where the operator reads it.

**The two flags that make this safe in a console.**

``--disable-internal-agent``
    Without it, ``pkexec`` falls back to its own text agent when polkit finds
    no authentication agent registered -- the agent that turns the echo off
    on ``/dev/tty`` and writes its question straight onto the screen.  On a
    terminal that a console is drawing, that question lands **inside the
    frame**, and the console's picture and the agent's picture end up on top of
    each other.  With the flag, an absent agent is an error, and an error is a
    line of the transcript: nothing is written to the screen that the console
    did not draw.

``--keep-cwd``
    Without it, ``pkexec`` starts the program in the home directory of the
    target user -- ``/root`` -- so ``sudo make install`` would install from the
    wrong tree, and every relative path the operator typed would mean another
    file.  With the flag, the program runs where the shell stands.

Both flags are read off the ``pkexec`` of this machine, and the version that
has neither is refused rather than run with the wrong meaning
(:func:`probe_pkexec`).

Category: Core / Shell
Retriever Keywords: shell, sudo, privilege, polkit, pkexec, root, escalation,
    library
"""

from __future__ import annotations

import logging
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

#: The word that elevates a line.  It is caught as the **first word** of the
#: line and of the line only: a ``sudo`` inside a pipeline, or after another
#: command, is left to the shell, which runs it without a terminal to ask on.
SUDO_WORD = "sudo"

#: The user an elevated line runs as, when the operator named no other.
DEFAULT_TARGET = "root"

#: The program of polkit that turns an authorisation into a process.
PKEXEC = "pkexec"

#: The action polkit is asked about for a ``pkexec`` line.
POLKIT_ACTION = "org.freedesktop.policykit.exec"

#: The flags ``pkexec`` is given, and what each one protects.  ``pkexec``
#: reads its flags before the program: everything after the program is the
#: program's.
PKEXEC_FLAGS = ("--disable-internal-agent", "--keep-cwd")

#: What ``pkexec`` returns when polkit did not authorise the command: the
#: question was dismissed, or no agent was there to ask it.
EXIT_NOT_AUTHORIZED = 126

#: What ``pkexec`` returns when the program it was given could not be run.
EXIT_NO_PROGRAM = 127

#: Why ``EXIT_NOT_AUTHORIZED`` happened, in the words of the transcript.
NOT_AUTHORIZED = (
    "polkit did not authorise it - the question was dismissed, or no "
    "authentication agent runs in this session"
)

#: Why ``EXIT_NO_PROGRAM`` happened, in the words of the transcript.
NO_PROGRAM = "the program was not found - pkexec could not access it"

#: The characters that only a shell can read: an operator between commands, a
#: redirection, a substitution, an expansion, a glob, a brace, a tilde.  A line
#: that carries one of them outside its quotes is not elevated, and
#: :data:`REFUSAL_OF` says why.
SHELL_SYNTAX = "|&;<>()\n`$*?[~{}"

#: Why a line that carries a character of :data:`SHELL_SYNTAX` is not elevated.
REFUSAL_OF = {
    "|": "a pipeline is not a line the shell elevates - polkit runs a "
    "program, not a shell",
    "&": "a second command is not a line the shell elevates - polkit runs a "
    "program, not a shell",
    ";": "a second command is not a line the shell elevates - one program at "
    "a time",
    "<": "a redirection needs a shell to read the line - polkit runs a "
    "program, not a shell",
    ">": "a redirection needs a shell to read the line - polkit runs a "
    "program, not a shell",
    "(": "a subshell is not a line the shell elevates - polkit runs a "
    "program, not a shell",
    ")": "a subshell is not a line the shell elevates - polkit runs a "
    "program, not a shell",
    "\n": "a line of two lines is not elevated - one line, one program",
    "`": "a command substitution needs a shell - polkit runs a program, not "
    "a shell",
    "$": "an expansion needs a shell - the elevated line is a program and "
    "its arguments",
    "*": "a glob needs a shell to expand it - give the names it stands for, "
    "or a quoted program",
    "?": "a glob needs a shell to expand it - give the names it stands for, "
    "or a quoted program",
    "[": "a glob needs a shell to expand it - give the names it stands for, "
    "or a quoted program",
    "~": "``~`` needs a shell to expand it - give the path",
    "{": "a brace expansion needs a shell - give the words it stands for",
    "}": "a brace expansion needs a shell - give the words it stands for",
}

#: The flags of ``sudo`` that name the user of the command.  Everything the
#: line says about the target user is these two, and nothing else.
TARGET_FLAGS = ("-u", "--user")

#: The flags of ``sudo`` that are refused, and the reason.  ``pkexec`` is not
#: ``sudo``: it has no background mode, no cached credential, no login shell
#: and no group switch, and an escalated line that pretended otherwise would
#: do something the operator did not ask for.
REFUSAL_OF_FLAG = {
    "-E": "pkexec gives the command the environment of the target user, and "
    "cannot be asked to keep the caller's",
    "--preserve-env": "pkexec gives the command the environment of the target "
    "user, and cannot be asked to keep the caller's",
    "-i": "pkexec runs a program, not a login shell",
    "-s": "pkexec runs a program, not a shell",
    "-b": "pkexec has no background mode",
    "-g": "pkexec cannot switch the group",
    "--group": "pkexec cannot switch the group",
    "-n": "pkexec cannot be told not to ask - polkit decides whether to ask",
    "-k": "pkexec keeps no cached credential to drop",
    "-K": "pkexec keeps no cached credential to drop",
    "-A": "pkexec always lets polkit ask",
    "-p": "pkexec writes no prompt of its own",
    "--prompt": "pkexec writes no prompt of its own",
    "-H": "pkexec sets the home of the target user by itself",
    "-h": "pkexec sets the home of the target user by itself",
    "--": "pkexec has no end-of-options marker - give the program straight "
    "after the flags",
}

#: A target user as a user name may be written.  What is not this is not a
#: name ``pkexec`` is given: the value goes to it as an argument, and an
#: argument is not a place for a word nobody checked.
_USER_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


@dataclass(frozen=True)
class PrivilegePlan:
    """What a line turned out to be: plain, elevated, or refused.

    Attributes:
        escalated: Whether the line is one ``polkit`` runs as another user.
        argv: The program and its arguments, as ``pkexec`` is given them --
            the flags of ``pkexec`` first, then the program of the operator.
        target: The user the program runs as.
        command: The command as the operator wrote it, with its quotes
            settled -- what the transcript shows the shell is about to run.
        reason: Why the line is **not** elevated, when it is not.  A line
            that is refused is not run at all, and not run plain either: a
            ``sudo`` the shell could not elevate is not a ``sudo`` it should
            fake.
    """

    escalated: bool = False
    argv: Tuple[str, ...] = ()
    target: str = ""
    command: str = ""
    reason: str = ""

    @property
    def refused(self) -> bool:
        """Whether the line was refused, rather than run either way."""
        return bool(self.reason)

    @property
    def summary(self) -> str:
        """The line of the transcript that says what will run, and as whom."""
        if not self.escalated:
            return ""
        return f"polkit · {self.target} · {self.command}"


def find_pkexec() -> Optional[str]:
    """Where ``pkexec`` is, or None when polkit's runner is not installed.

    Returns:
        The path of ``pkexec``, and None when the machine has none.
    """
    return shutil.which(PKEXEC)


@lru_cache(maxsize=None)
def probe_pkexec(pkexec: str) -> Optional[str]:
    """Whether the ``pkexec`` of this machine has the two flags the mode needs.

    A ``pkexec`` without ``--disable-internal-agent`` would ask its question on
    the terminal the console is drawing, and one without ``--keep-cwd`` would
    run the program in the home of the target user.  Neither is run: the
    version is reported instead.

    Args:
        pkexec: The path of ``pkexec``.

    Returns:
        None when both flags are there, and the reason when they are not.
    """
    try:
        answered = _run_version(pkexec)
    except OSError as error:  # pragma: no cover - it was found a moment ago
        return f"``{PKEXEC}`` could not be run - {error}"

    missing = [flag for flag in PKEXEC_FLAGS if flag not in answered]
    if missing:
        return (
            f"the ``{PKEXEC}`` of this machine does not know "
            f"{' or '.join(missing)} - a line cannot be elevated without it"
        )
    return None


def plan_command(line: str, pkexec: Optional[str] = None) -> PrivilegePlan:
    """Read a line and say whether the shell elevates it, and how.

    The word that elevates is ``sudo``, and it is the **first word** of the
    line: a line that merely carries it (``echo sudo``), or that reaches it
    after an operator (``ls | sudo tee``), is a plain line of the shell, and
    it is run as it always was.

    Args:
        line: The line the operator gave.
        pkexec: The path of ``pkexec``.  None looks it up, which is what the
            shell does; the tests give one, so that they do not need the
            machine's polkit to read a line.

    Returns:
        The plan: a plain line, an elevated one, or a refusal with its
        reason.
    """
    words = line.split()
    if not words or words[0] != SUDO_WORD:
        return PrivilegePlan()

    character, unclosed_quote = _shell_syntax_of(line)
    if unclosed_quote:
        return _refused("a quote was opened and never closed - the line cannot "
                        "be read")
    if character:
        return _refused(REFUSAL_OF[character])

    try:
        tokens = shlex.split(line, comments=False, posix=True)
    except ValueError:  # pragma: no cover - the scanner above caught it
        return _refused("the line cannot be read - its quotes do not close")

    target, program, reason = _read_flags(tokens[1:])
    if reason:
        return _refused(reason)
    if not program:
        return _refused(
            "the line gives no program - the shell elevates a program and "
            "its arguments"
        )

    if pkexec is None:
        pkexec = find_pkexec()
        if pkexec is None:
            return _refused(
                f"polkit has no ``{PKEXEC}`` on this machine - the privilege "
                f"route is not installed"
            )

    reason = probe_pkexec(pkexec)
    if reason:
        return _refused(reason)

    return PrivilegePlan(
        escalated=True,
        argv=(pkexec, *PKEXEC_FLAGS, "--user", target, *program),
        target=target,
        command=shlex.join(program),
    )


def _refused(reason: str) -> PrivilegePlan:
    """A line of ``sudo`` that the shell will not run.

    Args:
        reason: Why, in the words of the transcript.

    Returns:
        The plan of a refused line.
    """
    return PrivilegePlan(reason=reason)


def _shell_syntax_of(line: str) -> Tuple[str, bool]:
    """The first character of a line that only a shell can read.

    The characters **inside** the quotes of the line are data: the elevated
    line is a program and its arguments, and nothing reads a quote off an
    argument once it is one.  ``sudo grep 'a|b' file`` is therefore a line the
    shell elevates, and ``sudo grep a|b file`` is not.

    Args:
        line: The line the operator gave.

    Returns:
        The character, and an empty string when there is none; and whether a
        quote was opened and never closed.
    """
    quote = ""
    escaped = False
    for character in line:
        if escaped:
            escaped = False
            continue
        if character == "\\" and quote != "'":
            escaped = True
            continue
        if quote:
            if character == quote:
                quote = ""
            continue
        if character in "\"'":
            quote = character
            continue
        if character in SHELL_SYNTAX:
            return character, False
    return "", bool(quote)


def _read_flags(tokens: Sequence[str]) -> Tuple[str, List[str], str]:
    """The target user, the program, and why there is none of them.

    The flags of ``sudo`` come before the program, and the ones the shell
    knows are the ones that name the user.  Everything else -- a flag
    ``pkexec`` has no meaning for, or one it would silently change -- is a
    refusal: a privilege route that dropped it would run a command the
    operator did not write.

    Args:
        tokens: The words of the line after ``sudo``.

    Returns:
        The target user, the program and its arguments, and the reason the
        two are not there.
    """
    target = DEFAULT_TARGET
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if not token.startswith("-"):
            break

        name, value = _flag_and_value(token)
        if name not in TARGET_FLAGS:
            return "", [], _flag_refusal(name)

        if value is None:
            index += 1
            if index >= len(tokens):
                return "", [], (
                    f"``{SUDO_WORD} {name}`` names no user - give the user, "
                    f"and then the command"
                )
            value = tokens[index]

        if not _USER_NAME.match(value):
            return "", [], (
                f"``{value}`` is not a user name this shell elevates to"
            )
        target = value
        index += 1

    return target, list(tokens[index:]), ""


def _flag_refusal(name: str) -> str:
    """Why a flag of ``sudo`` is not elevated.

    Args:
        name: The flag as the operator wrote it, without its value.

    Returns:
        The reason, in the words of the transcript.
    """
    known = REFUSAL_OF_FLAG.get(name)
    if known:
        return f"``{SUDO_WORD} {name}`` is not elevated - {known}"
    return (
        f"``{SUDO_WORD} {name}`` is not a flag this shell knows - the shell "
        f"elevates ``{SUDO_WORD} [-u USER] PROGRAM`` and nothing else"
    )


def _flag_and_value(token: str) -> Tuple[str, Optional[str]]:
    """A flag of ``sudo``, and the value it carries on its own word.

    ``-uNAME``, ``-u NAME``, ``--user=NAME`` and ``--user NAME`` are the four
    ways the operator may name the user of the command, and ``pkexec`` takes
    the name as the next word.

    Args:
        token: The word of the line.

    Returns:
        The flag, and the value when the word carries one.
    """
    if token.startswith("--"):
        name, separator, value = token.partition("=")
        return name, value if separator else None
    if len(token) > 2:
        return token[:2], token[2:]
    return token, None


def _run_version(pkexec: str) -> str:
    """What a ``pkexec`` says about itself.

    Args:
        pkexec: The path of ``pkexec``.

    Returns:
        The lines of its ``--help`` and of its ``--version``, joined.
    """
    said = []
    for flag in ("--version", "--help"):
        try:
            finished = subprocess.run(
                [pkexec, flag],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError) as error:  # pragma: no cover
            logger.debug("``%s %s`` said nothing: %s", pkexec, flag, error)
            continue
        said.append(finished.stdout or "")
        said.append(finished.stderr or "")
    return "".join(said)


__all__ = [
    "DEFAULT_TARGET",
    "EXIT_NOT_AUTHORIZED",
    "EXIT_NO_PROGRAM",
    "NOT_AUTHORIZED",
    "NO_PROGRAM",
    "PKEXEC",
    "PKEXEC_FLAGS",
    "POLKIT_ACTION",
    "SUDO_WORD",
    "PrivilegePlan",
    "find_pkexec",
    "plan_command",
    "probe_pkexec",
]
