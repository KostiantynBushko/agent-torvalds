"""The typed failures of the module, and the boundary they define.

Every error carries ``message`` — one line of what happened — and ``hint`` —
one line of what to run.  The module **raises** and never decides that a
failure is unimportant: the caller decides, because the caller may as well
be a test or a shell as a service (section 9.3 of
``docs/proposals/rag-module.md``).

``IndexMissing``, ``IndexStale``, ``IndexCorrupt``, ``IndexIncompatible``,
``EmbedderUnavailable`` and ``EmbedderMismatch`` are defined here, in the
phase that builds the corpus, and are raised by the store and the index of
phase B.  A caller that catches ``ProjectRagError`` today keeps catching it
then.
"""

from __future__ import annotations

from typing import Sequence


class ProjectRagError(Exception):
    """The base of every failure of this module.

    Args:
        message: One line of what happened.
        hint: One line of what to run about it.
    """

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        """Return the message, and the hint on a line of its own."""
        return f"{self.message}\n{self.hint}" if self.hint else self.message

    def __repr__(self) -> str:
        """Return a representation that shows the hint as well."""
        return f"{type(self).__name__}({self.message!r}, hint={self.hint!r})"


class CorpusError(ProjectRagError):
    """The project cannot be read: the root is not a directory, or is empty.

    Not a file that was skipped — a skip is counted and reported, not
    raised.  This is the case where there is no corpus at all.
    """


class IndexMissing(ProjectRagError):
    """No index exists where the caller looked."""

    def __init__(self, index_dir: str, hint: str = "python -m RAG build") -> None:
        super().__init__(f"there is no index at {index_dir}", hint)
        self.index_dir = index_dir


class IndexStale(ProjectRagError):
    """The index exists, and files have changed since it was built.

    The files are carried, not only counted: they are what the operator
    needs to decide whether to rebuild.

    Args:
        files: The relative paths that changed.
        hint: One line of what to run; the rebuild by default.
    """

    def __init__(
        self,
        files: Sequence[str],
        hint: str = "python -m RAG build",
    ) -> None:
        self.files = tuple(files)
        shown = ", ".join(self.files[:5])
        if len(self.files) > 5:
            shown += f" and {len(self.files) - 5} more"
        super().__init__(
            f"{len(self.files)} file(s) changed since the index was built: {shown}",
            hint,
        )


class IndexCorrupt(ProjectRagError):
    """A file of the index cannot be read, or is not what it claims to be.

    Args:
        path: The file of the index, as the settings name it.
        reason: What is wrong with it.
        hint: One line of what to run about it.
    """

    def __init__(
        self,
        path: str,
        reason: str,
        hint: str = "python -m RAG build",
    ) -> None:
        super().__init__(f"the index is corrupt: {path}: {reason}", hint)
        self.path = path
        self.reason = reason


class IndexIncompatible(ProjectRagError):
    """The index was built with settings that are not the settings of this run.

    Chunks of a different size are not the same units, and reusing them is
    not reuse (section 9.2).

    Args:
        reason: What disagrees, in one clause.
        hint: One line of what to run about it.
    """

    def __init__(
        self,
        reason: str,
        hint: str = "remove the index directory to build it again with these settings",
    ) -> None:
        super().__init__(f"the index is incompatible with these settings: {reason}", hint)
        self.reason = reason


class EmbedderUnavailable(ProjectRagError):
    """The embedding model cannot be reached.

    Args:
        model: The model that was asked for.
        base_url: The address that was tried — never a path of the machine.
        reason: What the server said, when it said anything.
    """

    def __init__(self, model: str, base_url: str, reason: str = "") -> None:
        detail = f" ({reason})" if reason else ""
        super().__init__(
            f"the embedding model {model} is not reachable at {base_url}{detail}",
            "start the server, or build with TORVALDS_RAG_EMBEDDER=hash for a test index",
        )
        self.model = model
        self.base_url = base_url


class EmbedderMismatch(ProjectRagError):
    """The embedder of the caller is not the embedder the index was built with.

    Vectors of two different spaces are silently comparable and confidently
    wrong — the failure a retrieval system hides best (section 9.2).

    Args:
        expected: The name the index recorded.
        actual: The name the caller brought.
    """

    def __init__(self, expected: str, actual: str) -> None:
        super().__init__(
            f"the index was built with {expected}, this call uses {actual}",
            "open the index with the embedder it was built with, or remove the "
            "index directory to build it again",
        )
        self.expected = expected
        self.actual = actual
