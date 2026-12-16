"""The two tools of the RAG, and the boundary that keeps the agent alive.

This module is the **library half** of the toolkit: it imports :mod:`RAG` and
nothing of the framework the agent is built on, so it is testable, scriptable
and usable by any caller.

The whole point of it is the boundary of section 9.3 of
``docs/proposals/rag-module.md``: the engine **raises**, and the caller decides
whether a failure matters.  Here the caller is the agent, and an agent that
dies because an optional knowledge layer is missing is an agent that turned a
knowledge layer into a dependency.  Every failure of the engine therefore
leaves this module as a **sentence** the model can read and act on — the
message, what happened, and what to run about it — and never as an exception.

Two shapes are decisions and not accidents:

* ``search_project`` returns **locations and text**, never a synthesized
  answer.  A retriever that writes prose is a retriever whose mistakes cannot
  be checked against the source, so each chunk is headed by ``path:first-last``
  and the model reads the file when the chunk is not enough.
* a stale index still answers, and says that it is stale.  Refusing is the
  right default for a caller that insists on freshness (``search(strict=True)``
  of the engine); for a conversation the useful default is the answer plus the
  number of files that have moved since.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Sequence

from RAG import Chunk, IndexStale, ProjectIndex, ProjectRagError

from .settings import ProjectRagSettings

logger = logging.getLogger(__name__)

#: The line above the chunks: what the model is looking at, in one sentence.
HITS_HEADER = (
    "the {count} chunk(s) of the project nearest to the question, best first; "
    "each is path:first-last, and the text below it"
)


def _sentence(error: ProjectRagError) -> str:
    """Return what the model reads when the engine refuses to answer.

    Args:
        error: The typed failure of the engine.

    Returns:
        One line of what happened and one of what to do about it.  The hint is
        carried **verbatim**, so a command in it stays copyable.
    """
    text = error.message.rstrip(".")
    if error.hint:
        return f"{text}. What to do: {error.hint}"
    return f"{text}."


def render_chunks(query: str, chunks: Sequence[Chunk], *, note: str = "") -> str:
    """Return the answer of a search as the text of a tool.

    Args:
        query: The question, as the caller asked it.
        chunks: The chunks that came back, best first.
        note: A sentence to append — the staleness of the index, when it is
            behind the project.

    Returns:
        The text of the answer: a header, one block per chunk, and the note.
        A search that found nothing says so in the words of the question
        instead of returning an empty string, which a model reads as a
        failure of the tool.
    """
    if not chunks:
        text = (
            f'no chunk of the project is near "{query}". Try the words a file would carry, '
            "or a name you expect to find in it."
        )
        return f"{text}\n\n{note}" if note else text

    blocks = [
        f"{chunk.location}{'' if chunk.score is None else f'  ({chunk.score:.2f})'}\n"
        f"{chunk.text.rstrip()}"
        for chunk in chunks
    ]
    text = HITS_HEADER.format(count=len(chunks)) + "\n\n" + "\n\n".join(blocks)
    return f"{text}\n\n{note}" if note else text


@dataclass(frozen=True)
class ProjectRag:
    """The RAG of one project, as the agent sees it: text in, text out.

    Attributes:
        settings: The settings of the agent for this project.
    """

    settings: ProjectRagSettings

    @classmethod
    def from_env(cls, *, root=None, env=None) -> ProjectRag:
        """Build the tool surface from the environment.

        Args:
            root: The project, when the caller has one.  ``None`` means the
                working directory of the agent.
            env: The mapping to read instead of ``os.environ``.

        Returns:
            The tool surface.
        """
        return cls(ProjectRagSettings.from_env(root=root, env=env))

    def index(self) -> ProjectIndex:
        """Return the engine, over this project and these settings."""
        return ProjectIndex(settings=self.settings.engine)

    def search(self, query: str, k: int | None = None) -> str:
        """Return the chunks of the project nearest to *query*.

        Args:
            query: The question, in the words of the model.
            k: How many chunks, or ``None`` for ``settings.tool_top_k``.

        Returns:
            The answer of the tool.  Every failure of the engine is a sentence
            in it; nothing is raised.
        """
        count = self.settings.tool_top_k if k is None or k < 1 else k

        try:
            index = self.index()
            try:
                chunks = index.search(query, k=count)
                note = ""
            except IndexStale as stale:
                # The engine refuses a stale index to a caller that insists on
                # a fresh one.  A conversation is a caller that does not: the
                # answer is worth having, and it says what it is worth.
                chunks = index.search(query, k=count, strict=False)
                note = (
                    f"(the index is behind the project: {len(stale.files)} file(s) have "
                    "changed since it was built, so this may be out of date. "
                    "`python -m RAG build` brings it up to date.)"
                )
        except ProjectRagError as error:
            logger.info("the project index did not answer: %s", error)
            return _sentence(error)
        except ValueError as error:
            # An empty query, or a k the engine cannot use: a mistake of the
            # call and not a state of the index.
            logger.info("the project index was called wrongly: %s", error)
            return f"{error}. Ask again with a query of one or more words."

        return render_chunks(query, chunks, note=note)

    def status(self) -> str:
        """Return what the index holds, and how far it is from the project.

        Returns:
            One or two sentences: whether there is an index, what it holds, and
            which files have changed since it was built.  Nothing is raised.
        """
        try:
            state = self.index().status()
        except ProjectRagError as error:
            logger.info("the project index could not be read: %s", error)
            return _sentence(error)

        if not state.exists:
            return (
                "there is no index for this project yet, so there is nothing to search. "
                "Build it with `python -m RAG build`; it lives in "
                f"{self.settings.index_dir} and the first build embeds the whole corpus."
            )

        if state.incompatible:
            return (
                f"the index cannot be used with these settings: {state.incompatible}. "
                "`python -m RAG build` rebuilds it from nothing."
            )

        head = (
            f"the index holds {state.chunks} chunk(s) of {state.files} file(s), built "
            f"{state.built_at}, with the embedder {state.embedder} and chunks of "
            f"{state.chunk_chars} characters."
        )
        if not state.stale_files:
            return head + " It matches the project as it is now."

        shown = ", ".join(state.stale_files[:5])
        if len(state.stale_files) > 5:
            shown += f" and {len(state.stale_files) - 5} more"
        return (
            head + f" {len(state.stale_files)} file(s) have changed since: {shown}. "
            "A search still answers, and says that the index is behind."
        )

    def warm(self) -> str | None:
        """Rebuild an index that already exists, and never build the first one.

        This is the decision of phase E about the start of a session.  A build
        of a project that has not changed embeds nothing and takes a quarter of
        a second, so keeping an existing index current at start-up is cheap and
        makes the tool honest.  The **first** build is not done here: it is
        thousands of embedding calls, and a first run that spends them without
        being asked is a first run that looks broken.  Neither is a rebuild
        after a change of the chunk size, which is a build from nothing for the
        same reason.

        Returns:
            What was done, for the log — or ``None`` when there was nothing to
            do, or when the agent was told not to warm the index.
        """
        if not self.settings.enabled or not self.settings.warm:
            return None

        try:
            index = self.index()
            state = index.status()
            if not state.exists:
                return (
                    "there is no index for this project yet: the agent will not build the "
                    "first one by itself. `python -m RAG build` does."
                )
            if state.incompatible:
                return (
                    f"the index was built with other settings ({state.incompatible}); it is "
                    "not rebuilt at start-up, because that is a build from nothing."
                )
            if not state.stale_files:
                return None

            report = index.build()
        except ProjectRagError as error:
            logger.warning("the project index was not warmed: %s", error)
            return _sentence(error)
        except ValueError as error:
            logger.warning("the project index was not warmed: %s", error)
            return str(error)

        return (
            f"the index was brought up to date at start-up: {report.embedded} chunk(s) "
            f"embedded, {report.reused} reused, {report.files} file(s), {report.elapsed:.2f}s"
        )


def search_project(
    query: str,
    k: int | None = None,
    *,
    settings: ProjectRagSettings | None = None,
) -> str:
    """Return the chunks of the project nearest to *query*, as text.

    The caller that has no settings gets the settings of the environment, which
    is what a script and the command line want.

    Args:
        query: The question.
        k: How many chunks, or ``None`` for the configured number.
        settings: The settings, when the caller has them already.

    Returns:
        The text of the answer; every failure of the engine is a sentence in it.
    """
    return ProjectRag(settings or ProjectRagSettings.from_env()).search(query, k)


def project_index_status(*, settings: ProjectRagSettings | None = None) -> str:
    """Return what the index holds and how far it is from the project.

    Args:
        settings: The settings, when the caller has them already.

    Returns:
        The text of the answer; every failure of the engine is a sentence in it.
    """
    return ProjectRag(settings or ProjectRagSettings.from_env()).status()


def warm_index(*, settings: ProjectRagSettings | None = None) -> str | None:
    """Bring an existing index up to date, and never build the first one.

    Args:
        settings: The settings, when the caller has them already.

    Returns:
        What was done, for the log — or ``None`` when there was nothing to do.
    """
    return ProjectRag(settings or ProjectRagSettings.from_env()).warm()
