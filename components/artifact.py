"""
The artifacts of a run -- the answer, kept on the disk.

The document pane carries **one** document, and the next command
replaces it: ``\\stats``, ``\\help``, the next answer.  An artifact is
the answer of the last run written to a file, so that it outlives the
pane.  This module is the whole of that rule that is not the TUI: it
takes a document, the record of the run and a directory, and it returns
a path.

**It knows nothing about the TUI but the record of the run.**  No pane,
no focus, no hot-key, no notification -- the application decides
*whether* a document may be written, and this module decides *where*
and *how*.  The one thing it shares with the pane is
:class:`components.tui.turns.RunTranscript`: pure data, no asyncio, no
layout, and the single source of the request and of the exchange the
sections are rendered from -- so the file and the screen cannot say
different things about the same run.  The tests of the one do not need
the other.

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

The file is the run in two sections under one header::

    # The answer of the run -- the stamp of the run

    | Session | the-session |
    | Project | the-project |
    | Model   | the-model   |
    | Tokens  | 1,500 (prompt 1,000, completion 500) |

    ---

    ## Operator Request

    > How does the document pane scroll?

    ## Agent Response

    **Agent question** · yes/no · default: yes

    Should I install it first?

    **Your answer**

    yes

    ---

    The pane follows the end of the answer while it is written.

**The two sections are unnumbered.**  An artifact is a part of a
transcript, not a document of its own: the join is
``cat artifact1 artifact2 > chat.md``, and a number in a heading would
make somebody -- the operator, typing it again -- own the join.
Unnumbered, two files read as one conversation, in order, with the
request of the second run after the answer of the first.

**The request is not in the header.**  It used to be, because until the
run grew a transcript the header was the one place the run had the
words of the operator.  The run has them now as a turn of
:class:`components.tui.turns.RunTranscript`, and that record is the
single source: the sections are rendered from it and not from a second
copy of the words, so the pane and the file cannot drift apart.

**The exchange sits inside ``## Agent Response``**, in the order it
happened, above the answer -- the pane draws it in the same place, for
the same reason: the question and the answer are what the answer
answers, and the answer is the last thing the run produced.  This
module prints the beats as the record keeps them, and it does not look
behind the mask of a ``password`` answer.

The body is the document **exactly as the pane showed it** -- the
report of the request included -- and never a re-rendering of it.
"""

from __future__ import annotations

import os
import re
import time
import unicodedata
from pathlib import Path
from typing import Any, Optional

from components.tui.turns import TURN_REQUEST, RunTranscript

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

#: The heading of the section that carries the words of the operator.
#: Unnumbered on purpose: an artifact is a part of a transcript, and the
#: join of two of them is ``cat``.
REQUEST_SECTION = "## Operator Request"

#: The heading of the section that carries the exchange of the run and
#: the answer it produced.
RESPONSE_SECTION = "## Agent Response"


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
    when: Optional[float] = None,
) -> str:
    """The header of an artifact -- which run the file is of.

    The header answers the question a file found in a directory asks:
    *what is this, and where did it come from?*  It names the session,
    the project, the model and the cost, and nothing else.

    The prompt is **not** in it.  It was, until the run grew a
    transcript: the header was the one place the run had the words of
    the operator, and keeping them there was the only way to keep them.
    The run has them now as a turn of the record, and the request is a
    section of its own (:func:`render_request`) -- one place, and the
    record is its source.

    Args:
        session: The name of the session of the run.
        project: The name of the active project, or empty.
        model: The model of the run, or empty.
        tokens: The tokens of the run, as :func:`tokens_of` renders
            them.
        when: The moment of the run.  The current moment by default.

    Returns:
        The header, ending with the rule that separates it from the
        sections of the run.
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
        f"# The answer of the run \u2014 {stamp}",
        "",
        "| | |",
        "| :--- | :--- |",
    ]
    lines.extend(f"| {name} | {value} |" for name, value in rows)
    lines.extend(["", "---"])
    return "\n".join(lines)


def request_of(transcript: Optional[RunTranscript]) -> str:
    """The request of the run, as the record carries it.

    Args:
        transcript: The record of the run, or None.

    Returns:
        The words of the operator, or empty when the run asked nothing.
    """
    if transcript is None:
        return ""
    return transcript.request


def render_request(transcript: Optional[RunTranscript]) -> str:
    """The section of the operator's words -- ``## Operator Request``.

    The words are **quoted**, line by line.  A request of several lines
    that is not quoted reads as the beginning of the answer, and a
    request may carry any text at all: a line of it that starts with
    ``#`` is a line of the operator's request, not a heading of the file.

    A run that asked nothing -- an empty line was sent -- has no
    section: a heading with nothing under it is a section of silence,
    and the file says what happened by not having it.

    Args:
        transcript: The record of the run, or None.

    Returns:
        The section, or empty when the run asked nothing.
    """
    request = request_of(transcript)
    if not request:
        return ""
    return f"{REQUEST_SECTION}\n\n{_quote(request)}"


def render_exchange(transcript: Optional[RunTranscript]) -> str:
    """The questions of the agent and the answers of the operator.

    The beats are the beats of the record, in the order they happened,
    and they are printed as the record keeps them: the name of a beat
    carries the kind of answer and the default, an answer that was not
    typed says so, and a ``password`` is already masked by the seam that
    records it (:meth:`components.tui.turns.RunTranscript.answered`).
    This module does not look behind the mask.

    Args:
        transcript: The record of the run, or None.

    Returns:
        The blocks of the exchange, separated by an empty line, or empty
        when the agent asked nothing.
    """
    if transcript is None:
        return ""

    blocks = []
    for turn in transcript:
        if turn.kind == TURN_REQUEST:
            # The request has a section of its own, and this is not it.
            continue
        spoken = (turn.text or "").strip() or "\u2014"
        blocks.append(f"**{turn.label}**\n\n{spoken}")
    return "\n\n".join(blocks)


def render_sections(
    document: str,
    transcript: Optional[RunTranscript] = None,
) -> str:
    """The two sections of the file, unnumbered, in the order of the run.

    ``## Operator Request`` says what was asked; ``## Agent Response``
    says what happened and what came of it -- the exchange of the run, a
    rule, and then the answer the pane showed.

    The headings carry **no number**.  An artifact is a part of a
    transcript and not a document of its own: the join is
    ``cat artifact1 artifact2 > chat.md``, and a number in a heading
    would make somebody -- the operator, typing it again -- own the
    join.

    Args:
        document: The document of the pane -- the answer.
        transcript: The record of the run, or None.

    Returns:
        The sections, ending with a newline.
    """
    request = render_request(transcript)
    exchange = render_exchange(transcript)
    answer = (document or "").strip("\n")

    response = [RESPONSE_SECTION]
    if exchange:
        response.append(exchange)
    if answer:
        if exchange:
            # The same rule the pane draws: what is above it is the
            # words of the run, and what is below it is the answer.
            response.append("---")
        response.append(answer)

    sections = [request] if request else []
    sections.append("\n\n".join(response))
    return "\n\n".join(sections) + "\n"


def render_artifact(
    document: str,
    transcript: Optional[RunTranscript] = None,
    session: str = "",
    project: str = "",
    model: str = "",
    tokens: str = "",
    when: Optional[float] = None,
) -> str:
    """The whole file -- the header, and the sections of the run.

    The header names the run, and the sections say it: the request in
    its own, and the answer with the exchange that produced it.  The
    body is the document **as it was on the screen**, and not a
    re-rendering of the messages: it is what the operator saw and what
    he asked to keep.  The report of the request is part of it, because
    it was part of what he read.

    Args:
        document: The document of the pane.
        transcript: The record of the run -- the request and the
            exchange.  It is the single source of both, so that the file
            and the pane cannot drift apart.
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
        when=when,
    )
    return f"{header}\n\n{render_sections(document, transcript)}"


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
    transcript: Optional[RunTranscript] = None,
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
        transcript: The record of the run.  It carries the request --
            the words that name the file and the section that says them.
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
        transcript=transcript,
        session=session,
        project=project,
        model=model,
        tokens=tokens,
        when=moment,
    )

    directory.mkdir(parents=True, exist_ok=True)
    path = unique_path(
        directory,
        artifact_filename(request_of(transcript), moment),
    )
    write_atomically(path, text)
    return path
