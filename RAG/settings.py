"""One frozen dataclass, read from the environment in one place.

The settings are the only thing in this package that reads ``os.environ``
(rule R3 of ``docs/proposals/rag-module.md``), and the only place
that knows the names of the variables.  ``root`` is an argument and never a
variable of the environment: a module that indexes whatever directory it was
started in is a module that indexes the wrong project silently.

| field | env | default |
|---|---|---|
| ``root`` | — | ``.`` |
| ``chunk_chars`` | ``TORVALDS_RAG_CHUNK_CHARS`` | ``1000`` |
| ``overlap_chars`` | ``TORVALDS_RAG_OVERLAP_CHARS`` | ``100`` |
| ``top_k`` | ``TORVALDS_RAG_TOP_K`` | ``5`` |
| ``exclude`` | ``TORVALDS_RAG_EXCLUDE`` | ``tests/,investigate/`` |
| ``index_dir`` | ``TORVALDS_RAG_INDEX_DIR`` | ``.torvalds/project/index`` |
| ``max_file_bytes`` | ``TORVALDS_RAG_MAX_FILE_BYTES`` | ``1000000`` |
| ``max_chunks`` | ``TORVALDS_RAG_MAX_CHUNKS`` | ``20000`` |
| ``embedder`` | ``TORVALDS_RAG_EMBEDDER`` | ``ollama`` |
| ``embed_model`` | ``TORVALDS_RAG_EMBED_MODEL`` | ``nomic-embed-text`` |
| ``ollama_base_url`` | ``TORVALDS_OLLAMA_HOST``, then ``OLLAMA_HOST`` | ``http://localhost:11434`` |

The last two rows are the deliberate, one-directional overlap with the
agent: the module reads the variable names the agent already documents in
``components/ollama_config.py``, and computes them itself, so that the
package can be imported without the agent.  When the agent is wired in (a
later change), it passes its own resolved value in and the environment is
read in one place.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


def _integer(name: str, value: object, minimum: int) -> int:
    """Return *value* as an integer, or raise naming the variable that carried it.

    Args:
        name: The name of the setting, for the message.
        value: What the environment (or the caller) said.
        minimum: The smallest value that makes sense.

    Returns:
        The integer.

    Raises:
        ValueError: The value is not an integer, or is below *minimum*.
    """
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an integer, not {value!r}") from None
    if number < minimum:
        raise ValueError(f"{name} must be at least {minimum}, not {number}")
    return number


@dataclass(frozen=True)
class Settings:
    """Everything the module is allowed to be told, in one immutable object.

    Frozen, because a settings object a caller can change mid-build is a
    build that cannot be reproduced.

    Attributes:
        root: The directory of the project.  Never read from the environment.
        chunk_chars: The size of one chunk, in characters.
        overlap_chars: How much of a chunk is repeated in the next one.
        top_k: How many chunks a question retrieves when it does not say.
        exclude: Prefixes of the relative paths that are not indexed.
        index_dir: Where the index lives, relative to the root and inside it.
        max_file_bytes: Larger files are counted as ``too_large`` and skipped.
        max_chunks: The cap that stops a runaway build; ``0`` is no cap.
        embedder: ``ollama`` for the model, ``hash`` for the fixture.
        embed_model: The model of the embedding server.
        ollama_base_url: The address of the embedding server.
    """

    root: Path = Path(".")
    chunk_chars: int = 1000
    overlap_chars: int = 100
    top_k: int = 5
    exclude: tuple[str, ...] = ("tests/", "investigate/")
    index_dir: str = ".torvalds/project/index"
    max_file_bytes: int = 1_000_000
    max_chunks: int = 20_000
    embedder: str = "ollama"
    embed_model: str = "nomic-embed-text"
    ollama_base_url: str = "http://localhost:11434"

    def __post_init__(self) -> None:
        """Check the settings before anything is built with them.

        Raises:
            ValueError: A number is out of range, the index would be written
                outside the project, or the embedder is not one this module
                knows.  A failure of configuration is not a typed failure of
                the module: nothing has been read yet.
        """
        if not isinstance(self.root, Path):
            raise ValueError(f"root must be a Path, not {type(self.root).__name__}")
        if self.chunk_chars < 1:
            raise ValueError(f"chunk_chars must be at least 1, not {self.chunk_chars}")
        if self.overlap_chars < 0:
            raise ValueError(f"overlap_chars must not be negative, not {self.overlap_chars}")
        if self.overlap_chars >= self.chunk_chars:
            raise ValueError(
                f"overlap_chars ({self.overlap_chars}) must be smaller than "
                f"chunk_chars ({self.chunk_chars})"
            )
        if self.top_k < 1:
            raise ValueError(f"top_k must be at least 1, not {self.top_k}")
        if self.max_file_bytes < 0:
            raise ValueError(f"max_file_bytes must not be negative, not {self.max_file_bytes}")
        if self.max_chunks < 0:
            raise ValueError(f"max_chunks must not be negative, not {self.max_chunks}")
        if not self.exclude or any(not prefix for prefix in self.exclude):
            raise ValueError(
                "exclude must not contain an empty prefix: it would exclude everything"
            )

        index_dir = Path(self.index_dir)
        if index_dir.is_absolute():
            raise ValueError(
                f"index_dir must be relative to the project, not an absolute path: "
                f"{self.index_dir}"
            )
        if ".." in index_dir.parts:
            raise ValueError(
                f"index_dir must stay inside the project, not climb out of it: {self.index_dir}"
            )

        if self.embedder not in {"ollama", "hash"}:
            raise ValueError(f"embedder must be 'ollama' or 'hash', not {self.embedder!r}")

    @classmethod
    def from_env(
        cls,
        *,
        root: Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Settings:
        """Read the settings of the environment, and only the settings.

        Args:
            root: The directory of the project, when the caller has one.
            env: The mapping to read instead of ``os.environ`` — the seam the
                tests use, so that no other file has to know the names.

        Returns:
            The settings.

        Raises:
            ValueError: A variable carries something the module cannot use.
        """
        source = os.environ if env is None else env

        exclude_text = source.get("TORVALDS_RAG_EXCLUDE", "tests/,investigate/")
        exclude = tuple(part.strip() for part in exclude_text.split(",") if part.strip())

        base_url = (
            source.get("TORVALDS_OLLAMA_HOST")
            or source.get("OLLAMA_HOST")
            or "http://localhost:11434"
        )

        return cls(
            root=Path(".") if root is None else Path(root),
            chunk_chars=_integer(
                "TORVALDS_RAG_CHUNK_CHARS", source.get("TORVALDS_RAG_CHUNK_CHARS", 1000), 1
            ),
            overlap_chars=_integer(
                "TORVALDS_RAG_OVERLAP_CHARS", source.get("TORVALDS_RAG_OVERLAP_CHARS", 100), 0
            ),
            top_k=_integer("TORVALDS_RAG_TOP_K", source.get("TORVALDS_RAG_TOP_K", 5), 1),
            exclude=exclude,
            index_dir=source.get("TORVALDS_RAG_INDEX_DIR", ".torvalds/project/index"),
            max_file_bytes=_integer(
                "TORVALDS_RAG_MAX_FILE_BYTES",
                source.get("TORVALDS_RAG_MAX_FILE_BYTES", 1_000_000),
                0,
            ),
            max_chunks=_integer(
                "TORVALDS_RAG_MAX_CHUNKS", source.get("TORVALDS_RAG_MAX_CHUNKS", 20_000), 0
            ),
            embedder=source.get("TORVALDS_RAG_EMBEDDER", "ollama").strip().lower(),
            embed_model=source.get("TORVALDS_RAG_EMBED_MODEL", "nomic-embed-text").strip(),
            ollama_base_url=base_url.strip().rstrip("/"),
        )

    @property
    def index_path(self) -> Path:
        """Return the directory of the index, resolved against the root."""
        return Path(self.root) / Path(self.index_dir)

    @property
    def embedder_name(self) -> str:
        """Return the name of the embedder this run would use.

        The name is what the index records and what the store compares on
        open, so it is computed here once and read by everything.  The
        embedders of phase B carry the same name in their ``name`` attribute,
        and ``test_rag_settings.py`` holds the two together.
        """
        if self.embedder == "hash":
            return "hash-256"
        return f"ollama:{self.embed_model}"
