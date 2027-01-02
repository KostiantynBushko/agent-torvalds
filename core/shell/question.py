"""
The question a command asks, and nobody answers (#177).

A command of the shell is started with its input **closed** -- the terminal
belongs to the console, and a command that read from it would eat the keys
the operator meant for the console (:mod:`core.shell.runner`).  So a command
that asks something reads the end of the file at once, and stops:

    Do you want to continue? [Y/n] Abort.

The three lines the operator is left with -- the prompt, somebody else's
``Abort.``, and an exit code -- do not say the one thing that happened:
*the shell never gives a command any input, so the question was never
answered*.  The line looks like a refusal of the operator's own, and the
answer the tools want is not in it.

This module reads the last lines a command wrote and says whether one of
them is that question, so that the transcript can say what happened
(:meth:`core.shell.state.ShellState.end`).

**A window, and not the output.**  A question is asked at the end of what a
command says -- a tool asks, then waits -- so the last few lines are read,
and the transcript is not kept back for the reading.

**The markers of a question, and not every ``?``.**  A question mark is a
character of prose as well as of a prompt: ``ls`` writes ``cannot access``
and not a question, but a command that ends a paragraph with a question is
not waiting for an answer either.  What is read here is the shape of the
markers the tools of a shell actually use -- ``[Y/n]``, ``(yes/no)``,
``[y/N]`` -- and, for a line that ends with ``?``, the verb of a prompt
that waits (``continue``, ``remove``, ``are you sure``).  A question written
in a shape this does not know is a question the transcript stays silent
about, which is where it started; a false one would put a line of the shell
under the output of a command that failed for another reason.

Category: Core / Shell
Retriever Keywords: shell, question, prompt, input, stdin, transcript, library
"""

from __future__ import annotations

import re
from typing import Iterable

#: How many of the last lines of a command are read back for a question.
#: A tool asks its question and waits for the answer, so the question is at
#: the end of the output; the lines behind it are the error a tool writes
#: after the answer it did not get (``Abort.``), and it is one or two of them.
LINES_READ_BACK = 3

#: The markers of a yes or no question, as the tools write them: ``[Y/n]``,
#: ``[y/N]``, ``(yes/no)``, ``(Y/n)``.  The case is the case of the answer
#: that is taken when the line is empty, and it does not matter here.
YES_NO = re.compile(
    r"\[\s*(?:y(?:es)?\s*/\s*n(?:o)?|n(?:o)?\s*/\s*y(?:es)?)\s*\]"
    r"|\(\s*(?:y(?:es)?\s*/\s*n(?:o)?|n(?:o)?\s*/\s*y(?:es)?)\s*\)",
    re.IGNORECASE,
)

#: The words of a line that ends with ``?`` and waits for an answer: the
#: verbs and the phrases of the prompts the shell meets (``rm -i`` writes
#: ``remove ...?``, ``ssh`` writes ``Are you sure you want to continue
#: connecting?``, an installer writes ``Do you want to continue?``).
WAITING = re.compile(
    r"\b(?:continue|proceed|confirm|sure|overwrite|replace|remove|delete|"
    r"really|yes|no|y/n)\b",
    re.IGNORECASE,
)


def is_question(text: str) -> bool:
    """Whether a line is a question a command asked on its input.

    Args:
        text: One line of the output of a command, without its line break.

    Returns:
        True when the line carries a marker of a yes or no question, or
        ends with ``?`` and is a prompt that waits for an answer.
    """
    stripped = text.strip()
    if not stripped:
        return False
    if YES_NO.search(stripped):
        return True
    return stripped.endswith("?") and bool(WAITING.search(stripped))


def asked_in(lines: Iterable[str]) -> str:
    """The question among the last lines of a command, and "" when none is.

    The lines are read from the end: a tool writes its question after
    everything else, and what follows it is the answer it did not get.

    Args:
        lines: The last lines of the output of a command, in the order the
            command wrote them.  At most
            :data:`core.shell.question.LINES_READ_BACK` of them are looked
            at.

    Returns:
        The question as the command wrote it, trimmed, and an empty string
        when the last lines carry no question.
    """
    for line in reversed(list(lines)[-LINES_READ_BACK:]):
        if is_question(line):
            return line.strip()
    return ""


__all__ = ["LINES_READ_BACK", "WAITING", "YES_NO", "asked_in", "is_question"]
