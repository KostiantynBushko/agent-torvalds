"""
The artifacts of a run -- the answer, kept on the disk.

The document pane carries **one** document, and the next command
replaces it: ``\\stats``, ``\\help``, the next answer.  An artifact is
the answer of the last run written to a file, so that it outlives the
pane.  This module is the whole of that rule that is not the TUI: it
takes a document, a header and a directory, and it returns a path.

**It knows nothing about the TUI.**  No pane, no focus, no hot-key, no
notification -- the application decides *whether* a document may be
written, and this module decides *where* and *how*.  The tests of the
one do not need the other.

The place
---------

An artifact belongs to the run that produced it, and a run may be a run
of the agent **in a project** or **on its own**.  The place follows the
work:

    the agent works in a project   <the root of the project>/.torvalds/artifacts/
    the agent works on its own     ~/.torvalds/artifacts/

The first is the convention the project already keeps for what it
produces inside a project -- ``.torvalds/`` holds the RAG index, the
skills and the project state -- and it keeps an artifact beside the
code it is about.  The second is the convention of the machine, the one
``~/.torvalds/chat_manager.db`` and ``~/.torvalds/logs/`` already
follow.

The directory is **created on the first press**, with the notification
that names it.  The operator pressed a key, not a path: the rule that
protects a typed path -- ``write_export`` does not create a directory
-- does not apply to a default one.

The name
--------

``<date>-<time>-<slug of the prompt>.md``, in the local time of the
machine::

    2026-12-23-094112-how-does-the-tui-scroll-a-pane.md

Two presses are two files.  A name that already exists gains ``-2``,
``-3`` and so on, so that a second press in the same second does not
write over the first: an artifact the operator asked for is never the
one he lost.

The content
-----------

The header says which run the file is of, and then the document follows
**exactly as the pane showed it** -- the report of the request
included.  The prompt is the one thing that is in the history and not
in the document, and the run has it in hand; it goes into the header,
as the question the answer answers.
"""

from __future__ import annotations

import os
import re
import time
import unicodedata
from pathlib import Path
from typing import Any, Optional

#: The directory a project keeps its own state in, at its root.
STATE_DIRECTORY = ".torvalds"

#: The directory of the artifacts, inside the state directory.
ARTIFACT_DIRECTORY = "artifacts"

#: How many characters of the prompt may name the file.  Long enough
#: to recognise the answer, short enough for the name to be read.
SLUG_LIMIT = 48

#: The name a file gets when the prompt holds no word to name it.
SLUG_FALLBACK = "artifact"

#: What the header says about a number the run did not measure.  A
#: header that says ``0`` is a header that lies about a measurement
#: nobody took.
NOT_MEASURED = "not measured"


# ---------------------------------------------------------------------------
# Where
# ---------------------------------------------------------------------------

def artifacts_directory(
    project_path: str = "",
    home: Optional[Path] = None,
) -> Path:
    """The directory the artifacts of the run are written to.

    A run **in a project** writes beside the project: the artifact is
    about that code, and it stays with it.  A run **on its own** writes
    to the directory of the machine that the agent already uses for what
    it produces.

    Args:
        project_path: The root of the active project, or empty when the
            agent is not working in a project.
        home: The home directory to build the default on.  It is a seam
            for the tests, which must not write into the home of the
            machine that runs them; in the application it is ``None``,
            and the home of the operator is used.

    Returns:
        The directory -- which may not exist yet.
    """
    if project_path:
        return (
            Path(project_path).expanduser()
            / STATE_DIRECTORY
            / ARTIFACT_DIRECTORY
        )

    base = Path(home).expanduser() if home is not None else Path.home()
    return base / STATE_DIRECTORY / ARTIFACT_DIRECTORY


# ---------------------------------------------------------------------------
# The name
# ---------------------------------------------------------------------------

def slug(text: str, limit: int = SLUG_LIMIT) -> str:
    """A word for the prompt that may be a name of a file.

    The prompt is the operator's, in whatever language and with
    whatever punctuation he writes in.  A file name is not: it is read
    on a terminal, it is typed again to open the file, and it must not
    carry a slash, a space or a newline.  The text is folded to ASCII,
    and everything that is not a letter or a digit becomes a dash.

    Args:
        text: The prompt, or any text of it.
        limit: The longest word the name may carry.

    Returns:
        The word -- never empty, never longer than the limit.
    """
    folded = unicodedata.normalize("NFKD", text or "")
    folded = folded.encode("ascii", "ignore").decode("ascii")
    words = re.findall(r"[a-z0-9]+", folded.lower())
    if not words:
        return SLUG_FALLBACK

    joined = "-".join(words)
    if len(joined) <= limit:
        return joined

    # The cut falls on the dash and not in the middle of a word: a
    # fragment of a word reads as a typo, and the name is the only
    # thing that says what the file holds.
    cut = joined[:limit]
    if "-" in cut:
        cut = cut.rsplit("-", 1)[0]
    return cut.rstrip("-") or SLUG_FALLBACK


def artifact_filename(prompt: str = "", when: Optional[float] = None) -> str:
    """The name of the artifact of a run.

    The date comes first so that a directory of artifacts sorts in the
    order the runs happened, and the time reaches the second so that
    two runs of the same minute are told apart before the collision
    rule is needed.

    Args:
        prompt: The prompt that produced the answer.
        when: The moment of the run, as ``time.time()`` gives it.  The
            current moment by default.

    Returns:
        The name of the file, extension included.
    """
    moment = time.localtime(when) if when is not None else time.localtime()
    date = time.strftime("%Y-%m-%d", moment)
    clock = time.strftime("%H%M%S", moment)
    return f"{date}-{clock}-{slug(prompt)}.md"


def unique_path(directory: Path, filename: str) -> Path:
    """A path in ``directory`` that nothing is written on yet.

    Two presses are two files.  The second press of the same second
    finds the name of the first taken, and it takes the next one --
    ``-2``, ``-3`` -- rather than overwriting an artifact the operator
    already asked for.

    Args:
        directory: The directory the file goes into.
        filename: The name the file would like to have.

    Returns:
        The path to write to -- which does not exist yet.

    Raises:
        OSError: Every name tried is taken.
    """
    candidate = Path(directory) / filename
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    for number in range(2, 1000):
        candidate = Path(directory) / f"{stem}-{number}{suffix}"
        if not candidate.exists():
            return candidate

    raise OSError(
        f"cannot find a free name for {filename!r} in {directory}"
    )


# ---------------------------------------------------------------------------
# What the file carries
# ---------------------------------------------------------------------------

def _value_of(stats: Any, name: str) -> Any:
    """A number of the stats, whether they are an object or a mapping."""
    if stats is None:
        return None
    if isinstance(stats, dict):
        return stats.get(name)
    return getattr(stats, name, None)


def tokens_of(stats: Any) -> str:
    """The tokens of the run, as the header of an artifact says them.

    The run measures the tokens of every call it makes to the model,
    and the sum of them is what the artifact reports.  A run that
    measured nothing -- a command, an error before the first call --
    says so, rather than reporting a zero nobody counted.

    Args:
        stats: The stats of the run, or None.

    Returns:
        The line of the header -- the total, and its two halves.
    """
    total = _value_of(stats, "total_tokens")
    if not total:
        return NOT_MEASURED

    prompt_tokens = _value_of(stats, "total_prompt_tokens") or 0
    completion = _value_of(stats, "total_completion_tokens") or 0
    return (
        f"{int(total):,} "
        f"(prompt {int(prompt_tokens):,}, completion {int(completion):,})"
    )


def _quote(text: str) -> str:
    """The prompt, as a blockquote of the markdown.

    Every line is quoted, because a second line of a prompt that is not
    quoted ends the quote and reads as the beginning of the answer.
    """
    lines = (text or "").splitlines() or [""]
    return "\n".join(f"> {line}".rstrip() for line in lines)


def render_header(
    session: str = "",
    project: str = "",
    model: str = "",
    tokens: str = "",
    prompt: str = "",
    when: Optional[float] = None,
) -> str:
    """The header of an artifact -- which run the file is of.

    The header answers the question a file found in a directory asks:
    *what is this, and where did it come from?*  It names the session,
    the project, the model and the cost, and it carries the prompt --
    the one part of the run that the document of the pane does not
    show, because the document is the answer.

    Args:
        session: The name of the session of the run.
        project: The name of the active project, or empty.
        model: The model of the run, or empty.
        tokens: The tokens of the run, as :func:`tokens_of` renders
            them.
        prompt: The prompt that produced the answer.
        when: The moment of the run.  The current moment by default.

    Returns:
        The header, ending with the rule that separates it from the
        answer.
    """
    moment = time.localtime(when) if when is not None else time.localtime()
    stamp = time.strftime("%Y-%m-%d %H:%M", moment)

    rows = [
        ("Session", session or "none"),
        ("Project", project or "none"),
        ("Model", model or NOT_MEASURED),
        ("Tokens", tokens or NOT_MEASURED),
    ]

    lines = [
        f"# The answer of the run — {stamp}",
        "",
        "| | |",
        "| :--- | :--- |",
    ]
    lines.extend(f"| {name} | {value} |" for name, value in rows)

    if prompt:
        lines.extend(["", _quote(prompt)])

    lines.extend(["", "---"])
    return "\n".join(lines)


def render_artifact(
    document: str,
    prompt: str = "",
    session: str = "",
    project: str = "",
    model: str = "",
    tokens: str = "",
    when: Optional[float] = None,
) -> str:
    """The whole file -- the header, and the document the pane showed.

    The body is the document **as it was on the screen**, and not a
    re-rendering of the messages: it is what the operator saw and what
    he asked to keep.  The report of the request is part of it, because
    it was part of what he read.

    Args:
        document: The document of the pane.
        prompt: The prompt that produced it.
        session: The name of the session of the run.
        project: The name of the active project, or empty.
        model: The model of the run.
        tokens: The tokens of the run.
        when: The moment of the run.

    Returns:
        The content of the artifact, UTF-8, ending with a newline.
    """
    header = render_header(
        session=session,
        project=project,
        model=model,
        tokens=tokens,
        prompt=prompt,
        when=when,
    )
    body = (document or "").rstrip("\n")
    return f"{header}\n\n{body}\n"


# ---------------------------------------------------------------------------
# The file
# ---------------------------------------------------------------------------

def write_atomically(path: Path, text: str) -> int:
    """Write the text to the path, whole or not at all.

    The file is written under a second name and moved into place: a
    reader of the directory -- the operator with ``ls``, a program that
    watches it -- never sees a half-written artifact under the name of
    a whole one.

    Args:
        path: The file to write.
        text: The content of the artifact.

    Returns:
        The number of bytes written.

    Raises:
        OSError: The file could not be written.
    """
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except OSError:
        # A failed write does not leave its half behind.
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return len(text.encode("utf-8"))


def save_artifact(
    document: str,
    prompt: str = "",
    session: str = "",
    project: str = "",
    project_path: str = "",
    model: str = "",
    tokens: str = "",
    when: Optional[float] = None,
    home: Optional[Path] = None,
) -> Path:
    """Write the answer of a run to an artifact, and return its path.

    The directory is created when it is not there: the operator pressed
    a key, and a key has no path to get wrong.

    Args:
        document: The document of the pane.
        prompt: The prompt that produced the answer.
        session: The name of the session of the run.
        project: The name of the active project, or empty.
        project_path: The root of the active project, or empty.  It
            decides **where** the artifact is written.
        model: The model of the run.
        tokens: The tokens of the run.
        when: The moment of the run.
        home: The home directory the default place is built on -- a
            seam for the tests.

    Returns:
        The path of the file that was written.

    Raises:
        OSError: The directory or the file could not be written.
    """
    # One moment for the name and for the header: a press that fell on
    # the second the clock turned would otherwise say two different
    # times about the same run.
    moment = time.time() if when is None else when

    directory = artifacts_directory(project_path, home=home)
    text = render_artifact(
        document,
        prompt=prompt,
        session=session,
        project=project,
        model=model,
        tokens=tokens,
        when=moment,
    )

    directory.mkdir(parents=True, exist_ok=True)
    path = unique_path(directory, artifact_filename(prompt, moment))
    write_atomically(path, text)
    return path
